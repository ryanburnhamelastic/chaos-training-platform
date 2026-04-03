"""Continuous background log writer for simulating live write traffic."""

import asyncio
from typing import Optional
from elasticsearch import Elasticsearch, helpers
import structlog

from chaos_platform.core.data_generator import ChaosDataGenerator

logger = structlog.get_logger()


class ContinuousLogWriter:
    """
    Writes ECS log documents continuously to an index to simulate live ingest traffic.

    Runs N parallel worker coroutines, each blasting independent bulk requests so
    the write queue on the single primary shard backs up fast and stays backed up.
    """

    def __init__(
        self,
        es_client: Elasticsearch,
        index: str,
        rate_per_second: int = 5000,
        num_workers: int = 8,
        cluster_id: str = "",
    ):
        self.es = es_client
        self.index = index
        self.rate = rate_per_second
        self.num_workers = num_workers
        self.cluster_id = cluster_id
        self._generator = ChaosDataGenerator(es_client)
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self.docs_written = 0

    def start(self) -> None:
        """Launch all worker coroutines under a single parent task."""
        if self._task and not self._task.done():
            logger.warning("continuous_writer_already_running", cluster_id=self.cluster_id)
            return
        self._running = True
        self._task = asyncio.create_task(self._supervisor())
        logger.info(
            "continuous_writer_started",
            cluster_id=self.cluster_id,
            index=self.index,
            total_rate=self.rate,
            workers=self.num_workers,
        )

    async def stop(self) -> None:
        """Cancel all workers and wait for them to finish."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await asyncio.wait_for(self._task, timeout=10.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
        logger.info(
            "continuous_writer_stopped",
            cluster_id=self.cluster_id,
            docs_written=self.docs_written,
        )

    async def _supervisor(self) -> None:
        """Run all workers concurrently; restart any that die."""
        await asyncio.gather(*[
            self._worker(worker_id=i)
            for i in range(self.num_workers)
        ])

    async def _worker(self, worker_id: int) -> None:
        """Single bulk-indexing worker running at rate/num_workers docs per second."""
        # Each worker owns rate/workers docs per second in batches of 1000.
        per_worker_rate = max(100, self.rate // self.num_workers)
        batch_size = min(per_worker_rate, 1000)
        interval = batch_size / per_worker_rate  # seconds between batches (~1s)

        generator = ChaosDataGenerator(self.es)  # own client reuse, thread-safe reads

        while self._running:
            try:
                actions = [
                    {"_index": self.index, "_source": generator._generate_log_entry()}
                    for _ in range(batch_size)
                ]

                def _bulk(acts=actions):
                    ok, _ = helpers.bulk(
                        self.es, acts, raise_on_error=False, stats_only=True
                    )
                    return ok

                indexed = await asyncio.to_thread(_bulk)
                self.docs_written += indexed

                await asyncio.sleep(interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning(
                    "continuous_writer_worker_error",
                    cluster_id=self.cluster_id,
                    worker=worker_id,
                    error=str(e),
                )
                await asyncio.sleep(10)


# Global registry of active writers keyed by cluster_id.
# A module-level dict works here because FastAPI runs in a single process.
_active_writers: dict[str, ContinuousLogWriter] = {}


def get_writer(cluster_id: str) -> Optional[ContinuousLogWriter]:
    return _active_writers.get(cluster_id)


def register_writer(cluster_id: str, writer: ContinuousLogWriter) -> None:
    _active_writers[cluster_id] = writer


async def stop_and_remove_writer(cluster_id: str) -> None:
    writer = _active_writers.pop(cluster_id, None)
    if writer:
        await writer.stop()

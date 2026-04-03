"""Data generation for exercises using Faker and bulk indexing."""

from elasticsearch import Elasticsearch, helpers
from faker import Faker
from datetime import datetime, timezone
import random
import asyncio
from typing import Optional
import structlog
from tqdm import tqdm

logger = structlog.get_logger()
fake = Faker()


class ChaosDataGenerator:
    """Generate realistic data for chaos engineering exercises."""

    def __init__(self, es_client: Elasticsearch):
        """
        Initialize data generator.

        Args:
            es_client: Elasticsearch client
        """
        self.es = es_client
        self.fake = fake

    async def generate_user_events(
        self,
        index: str,
        count: int,
        rate_per_second: int = 5000,
        show_progress: bool = True,
    ) -> int:
        """
        Generate user activity events.

        Args:
            index: Index name
            count: Number of documents to generate
            rate_per_second: Target indexing rate
            show_progress: Show progress bar

        Returns:
            Number of documents indexed
        """
        logger.info(
            "generating_user_events",
            index=index,
            count=count,
            rate_per_second=rate_per_second,
        )

        batch_size = min(500, rate_per_second)
        total_indexed = 0

        progress = tqdm(total=count, desc="Indexing", unit="docs") if show_progress else None

        def generate_actions():
            """Generator for bulk indexing actions."""
            for _ in range(count):
                yield {
                    "_index": index,
                    "_source": self._generate_user_event(),
                }

        def _do_bulk():
            nonlocal total_indexed
            try:
                for success, info in helpers.streaming_bulk(
                    self.es,
                    generate_actions(),
                    chunk_size=batch_size,
                    raise_on_error=False,
                ):
                    if success:
                        total_indexed += 1
                        if progress:
                            progress.update(1)
                    else:
                        logger.error("indexing_failed", info=info)
            finally:
                if progress:
                    progress.close()

        await asyncio.to_thread(_do_bulk)

        logger.info(
            "user_events_generated",
            index=index,
            total_indexed=total_indexed,
        )

        return total_indexed

    def _generate_user_event(self) -> dict:
        """Generate a single user activity event."""
        return {
            "@timestamp": datetime.now(timezone.utc).isoformat(),
            "user_id": f"user_{random.randint(1, 10000)}",
            "session_id": self.fake.uuid4(),
            "action": random.choice([
                "view_product",
                "add_to_cart",
                "remove_from_cart",
                "checkout",
                "search",
                "login",
                "logout",
                "update_profile",
            ]),
            "product_id": f"prod_{random.randint(1, 1000)}",
            "product_name": self.fake.catch_phrase(),
            "category": random.choice([
                "Electronics",
                "Clothing",
                "Home & Garden",
                "Sports",
                "Books",
                "Toys",
            ]),
            "price": round(random.uniform(10, 500), 2),
            "duration_ms": random.randint(50, 5000),
            "user_agent": self.fake.user_agent(),
            "ip_address": self.fake.ipv4(),
            "country": self.fake.country_code(),
            "city": self.fake.city(),
        }

    async def generate_logs(
        self,
        index: str,
        count: int,
        rate_per_second: int = 1000,
        show_progress: bool = True,
    ) -> int:
        """
        Generate ECS-compliant log entries.

        Args:
            index: Index name
            count: Number of documents to generate
            rate_per_second: Target indexing rate
            show_progress: Show progress bar

        Returns:
            Number of documents indexed
        """
        logger.info(
            "generating_logs",
            index=index,
            count=count,
            rate_per_second=rate_per_second,
        )

        batch_size = min(500, rate_per_second)
        total_indexed = 0

        progress = tqdm(total=count, desc="Indexing", unit="docs") if show_progress else None

        def generate_actions():
            """Generator for bulk indexing actions."""
            for _ in range(count):
                yield {
                    "_index": index,
                    "_source": self._generate_log_entry(),
                }

        def _do_bulk():
            nonlocal total_indexed
            try:
                for success, info in helpers.streaming_bulk(
                    self.es,
                    generate_actions(),
                    chunk_size=batch_size,
                    raise_on_error=False,
                ):
                    if success:
                        total_indexed += 1
                        if progress:
                            progress.update(1)
                    else:
                        logger.error("indexing_failed", info=info)
            finally:
                if progress:
                    progress.close()

        await asyncio.to_thread(_do_bulk)

        logger.info(
            "logs_generated",
            index=index,
            total_indexed=total_indexed,
        )

        return total_indexed

    def _generate_log_entry(self) -> dict:
        """Generate a single ECS-compliant log entry."""
        level = random.choices(
            ["INFO", "WARN", "ERROR", "DEBUG"],
            weights=[0.6, 0.25, 0.1, 0.05],
        )[0]

        messages = {
            "INFO": [
                "User authentication successful",
                "Request processed successfully",
                "Database connection established",
                "Cache hit for user data",
                "Service health check passed",
            ],
            "WARN": [
                "High memory usage detected",
                "Slow database query detected",
                "Rate limit threshold approaching",
                "Cache miss rate increasing",
            ],
            "ERROR": [
                "Database connection failed",
                "Authentication failed for user",
                "Payment processing error",
                "Service timeout occurred",
            ],
            "DEBUG": [
                "Entering method processRequest",
                "Variable state at checkpoint",
                "SQL query execution details",
            ],
        }

        return {
            "@timestamp": datetime.now(timezone.utc).isoformat(),
            "log": {
                "level": level,
                "logger": f"app.{self.fake.word()}",
            },
            "message": random.choice(messages[level]),
            "service": {
                "name": random.choice([
                    "web-server",
                    "api-gateway",
                    "worker",
                    "scheduler",
                    "auth-service",
                ]),
            },
            "host": {
                "name": f"host-{random.randint(1, 10)}",
                "ip": self.fake.ipv4(),
            },
            "trace": {
                "id": self.fake.uuid4(),
            },
            "event": {
                "duration": random.randint(10, 1000) * 1000000,  # nanoseconds
            },
        }

    async def generate_vectors(
        self,
        index: str,
        count: int,
        dims: int = 768,
        rate_per_second: int = 500,
        show_progress: bool = True,
    ) -> int:
        """
        Generate product documents containing random dense-vector embeddings.

        Each document includes a `dims`-dimensional float vector in the
        `embedding` field, suitable for HNSW kNN search benchmarking.

        Args:
            index: Index name (must have a dense_vector mapping for 'embedding')
            count: Number of documents to generate
            dims: Vector dimensionality (default 768 for sentence-transformer size)
            rate_per_second: Target indexing rate (keep low — vectors are large)
            show_progress: Show progress bar

        Returns:
            Number of documents indexed
        """
        logger.info(
            "generating_vectors",
            index=index,
            count=count,
            dims=dims,
            rate_per_second=rate_per_second,
        )

        categories = [
            "Electronics", "Clothing", "Home & Garden",
            "Sports", "Books", "Toys", "Beauty", "Automotive",
        ]
        batch_size = min(100, rate_per_second)  # small batches — each doc is ~12 KB
        total_indexed = 0

        progress = tqdm(total=count, desc="Indexing vectors", unit="docs") if show_progress else None

        def generate_actions():
            for _ in range(count):
                yield {
                    "_index": index,
                    "_source": {
                        "@timestamp": datetime.now(timezone.utc).isoformat(),
                        "product_id": f"prod_{random.randint(1, 1_000_000)}",
                        "name": f"Product {random.randint(1, 100_000)}",
                        "description": "A product description for vector similarity search.",
                        "category": random.choice(categories),
                        "price": round(random.uniform(5.0, 999.99), 2),
                        "embedding": [random.uniform(-1.0, 1.0) for _ in range(dims)],
                    },
                }

        def _do_bulk():
            nonlocal total_indexed
            try:
                for success, info in helpers.streaming_bulk(
                    self.es,
                    generate_actions(),
                    chunk_size=batch_size,
                    raise_on_error=False,
                ):
                    if success:
                        total_indexed += 1
                        if progress:
                            progress.update(1)
                    else:
                        logger.error("vector_indexing_failed", info=info)
            finally:
                if progress:
                    progress.close()

        await asyncio.to_thread(_do_bulk)

        logger.info("vectors_generated", index=index, total_indexed=total_indexed)
        return total_indexed

    def create_index_with_settings(
        self,
        index: str,
        settings: dict,
        mappings: Optional[dict] = None,
    ) -> bool:
        """
        Create an index with specific settings.

        Args:
            index: Index name
            settings: Index settings
            mappings: Index mappings (optional)

        Returns:
            True if created successfully
        """
        logger.info("creating_index", index=index, settings=settings)

        body = {"settings": settings}
        if mappings:
            body["mappings"] = mappings

        try:
            self.es.indices.create(index=index, body=body)
            logger.info("index_created", index=index)
            return True
        except Exception as e:
            logger.error("index_creation_failed", index=index, error=str(e))
            return False

    def get_index_stats(self, index: str) -> dict:
        """
        Get index statistics.

        Args:
            index: Index name

        Returns:
            Index statistics
        """
        try:
            stats = self.es.indices.stats(index=index)
            return {
                "doc_count": stats["_all"]["primaries"]["docs"]["count"],
                "store_size_bytes": stats["_all"]["primaries"]["store"]["size_in_bytes"],
                "indexing_total": stats["_all"]["primaries"]["indexing"]["index_total"],
            }
        except Exception as e:
            logger.error("failed_to_get_stats", index=index, error=str(e))
            return {}

"""Validation framework for checking exercise solutions."""

from elasticsearch import Elasticsearch
from typing import List, Callable, Optional
import structlog
from chaos_platform.models.exercise import ValidationCheck, ValidationResult

logger = structlog.get_logger()


class ExerciseValidator:
    """Base validator for exercises."""

    def __init__(self, es_client: Elasticsearch):
        """
        Initialize validator.

        Args:
            es_client: Elasticsearch client
        """
        self.es = es_client

    async def run_checks(
        self, checks: List[Callable]
    ) -> List[ValidationCheck]:
        """
        Run all validation checks.

        Args:
            checks: List of check functions

        Returns:
            List of validation check results
        """
        results = []
        for check_fn in checks:
            try:
                result = await check_fn()
                results.append(result)
            except Exception as e:
                logger.error(
                    "validation_check_failed",
                    check=check_fn.__name__,
                    error=str(e),
                )
                results.append(
                    ValidationCheck(
                        name=check_fn.__name__,
                        description=f"Check failed: {str(e)}",
                        passed=False,
                        severity="critical",
                    )
                )
        return results

    async def check_cluster_health(
        self, expected_status: str = "green"
    ) -> ValidationCheck:
        """
        Check cluster health status.

        Args:
            expected_status: Expected cluster status (green, yellow, red)

        Returns:
            Validation check result
        """
        try:
            health = self.es.cluster.health()
            status = health["status"]
            passed = status == expected_status

            return ValidationCheck(
                name="Cluster Health",
                description=f"Cluster should be {expected_status}",
                passed=passed,
                actual_value=status,
                expected_value=expected_status,
                severity="critical",
                hint=None if passed else f"Check unassigned shards and node health",
            )
        except Exception as e:
            logger.error("health_check_failed", error=str(e))
            return ValidationCheck(
                name="Cluster Health",
                description="Failed to check cluster health",
                passed=False,
                severity="critical",
                hint="Ensure cluster is accessible",
            )

    async def check_shard_count(
        self, index: str, min_shards: int, max_shards: int
    ) -> ValidationCheck:
        """
        Check if index has proper shard count.

        Args:
            index: Index name
            min_shards: Minimum expected shards
            max_shards: Maximum expected shards

        Returns:
            Validation check result
        """
        try:
            settings = self.es.indices.get_settings(index=index)
            shard_count = int(
                settings[index]["settings"]["index"]["number_of_shards"]
            )

            passed = min_shards <= shard_count <= max_shards

            return ValidationCheck(
                name="Shard Count",
                description=f"Index should have {min_shards}-{max_shards} shards",
                passed=passed,
                actual_value=str(shard_count),
                expected_value=f"{min_shards}-{max_shards}",
                severity="critical",
                hint=None if passed else "Consider reindexing with more shards",
            )
        except Exception as e:
            logger.error("shard_count_check_failed", error=str(e))
            return ValidationCheck(
                name="Shard Count",
                description="Failed to check shard count",
                passed=False,
                severity="critical",
            )

    async def check_shard_distribution(
        self, index: str, max_deviation: float = 0.3
    ) -> ValidationCheck:
        """
        Check if shards are evenly distributed across nodes.

        Args:
            index: Index name
            max_deviation: Maximum allowed deviation from average

        Returns:
            Validation check result
        """
        try:
            shards = self.es.cat.shards(
                index=index, format="json", h="shard,prirep,docs,store,node"
            )

            primary_shards = [s for s in shards if s["prirep"] == "p"]

            if len(primary_shards) == 0:
                return ValidationCheck(
                    name="Shard Distribution",
                    description="No primary shards found",
                    passed=False,
                    severity="critical",
                )

            # Check if shards are on different nodes
            nodes = set(s["node"] for s in primary_shards)
            node_count = len(nodes)

            if node_count == 1 and len(primary_shards) > 1:
                return ValidationCheck(
                    name="Shard Distribution",
                    description="All shards on single node",
                    passed=False,
                    actual_value=f"{len(primary_shards)} shards on 1 node",
                    expected_value="Shards distributed across nodes",
                    severity="critical",
                    hint="Check shard allocation and cluster topology",
                )

            # Check shard size balance
            shard_docs = [int(s.get("docs", 0) or 0) for s in primary_shards]
            if not any(shard_docs):
                # No docs yet, can't check distribution
                return ValidationCheck(
                    name="Shard Distribution",
                    description="Shards distributed across nodes",
                    passed=True,
                    severity="info",
                )

            avg_docs = sum(shard_docs) / len(shard_docs)
            deviation = max(
                abs(docs - avg_docs) / avg_docs for docs in shard_docs if avg_docs > 0
            )

            passed = deviation <= max_deviation

            return ValidationCheck(
                name="Shard Distribution",
                description="Shards should be evenly distributed",
                passed=passed,
                actual_value=f"{deviation:.1%} deviation",
                expected_value=f"<{max_deviation:.0%} deviation",
                severity="warning",
                hint=None if passed else "Shards are unevenly distributed",
            )

        except Exception as e:
            logger.error("shard_distribution_check_failed", error=str(e))
            return ValidationCheck(
                name="Shard Distribution",
                description="Failed to check shard distribution",
                passed=False,
                severity="warning",
            )

    async def check_node_utilization(
        self, max_deviation: float = 0.5
    ) -> ValidationCheck:
        """
        Check if indexing load is balanced across nodes.

        Args:
            max_deviation: Maximum allowed deviation from average

        Returns:
            Validation check result
        """
        try:
            node_stats = self.es.nodes.stats(metric="indices")

            node_loads = []
            for node_id, stats in node_stats["nodes"].items():
                indexing_total = stats["indices"]["indexing"]["index_total"]
                node_loads.append(
                    {"node": stats["name"], "docs_indexed": indexing_total}
                )

            if len(node_loads) < 2:
                return ValidationCheck(
                    name="Node Utilization",
                    description="Need multiple nodes to check distribution",
                    passed=True,
                    severity="info",
                )

            total_docs = sum(n["docs_indexed"] for n in node_loads)
            if total_docs == 0:
                return ValidationCheck(
                    name="Node Utilization",
                    description="No indexing activity yet",
                    passed=True,
                    severity="info",
                )

            expected_per_node = total_docs / len(node_loads)
            deviation = max(
                abs(n["docs_indexed"] - expected_per_node) / expected_per_node
                for n in node_loads
            )

            passed = deviation <= max_deviation

            return ValidationCheck(
                name="Node Utilization",
                description="Indexing load should be balanced",
                passed=passed,
                actual_value=f"{deviation:.1%} deviation",
                expected_value=f"<{max_deviation:.0%} deviation",
                severity="warning",
                hint=None if passed else "Load is imbalanced across nodes",
            )

        except Exception as e:
            logger.error("node_utilization_check_failed", error=str(e))
            return ValidationCheck(
                name="Node Utilization",
                description="Failed to check node utilization",
                passed=False,
                severity="warning",
            )

    async def check_ilm_has_size_condition(
        self, policy_name: str
    ) -> ValidationCheck:
        """
        Check if ILM policy has max_size rollover condition.

        Args:
            policy_name: ILM policy name

        Returns:
            Validation check result
        """
        try:
            policy = self.es.ilm.get_lifecycle(name=policy_name)
            rollover = policy[policy_name]["policy"]["phases"]["hot"]["actions"].get("rollover", {})
            has_max_size = "max_size" in rollover

            return ValidationCheck(
                name="ILM Max Size",
                description="ILM policy should have max_size condition",
                passed=has_max_size,
                actual_value="present" if has_max_size else "missing",
                expected_value="present",
                severity="critical",
                hint=None if has_max_size else "Add max_size (e.g., '50gb') to rollover conditions",
            )
        except Exception as e:
            logger.error("ilm_size_check_failed", error=str(e))
            return ValidationCheck(
                name="ILM Max Size",
                description="Failed to check ILM policy",
                passed=False,
                severity="critical",
            )

    async def check_ilm_has_docs_condition(
        self, policy_name: str
    ) -> ValidationCheck:
        """
        Check if ILM policy has max_docs rollover condition.

        Args:
            policy_name: ILM policy name

        Returns:
            Validation check result
        """
        try:
            policy = self.es.ilm.get_lifecycle(name=policy_name)
            rollover = policy[policy_name]["policy"]["phases"]["hot"]["actions"].get("rollover", {})
            has_max_docs = "max_docs" in rollover

            return ValidationCheck(
                name="ILM Max Docs",
                description="ILM policy should have max_docs condition",
                passed=has_max_docs,
                actual_value="present" if has_max_docs else "missing",
                expected_value="present",
                severity="critical",
                hint=None if has_max_docs else "Add max_docs (e.g., 10000000) to rollover conditions",
            )
        except Exception as e:
            logger.error("ilm_docs_check_failed", error=str(e))
            return ValidationCheck(
                name="ILM Max Docs",
                description="Failed to check ILM policy",
                passed=False,
                severity="critical",
            )

    async def check_ilm_rollover_age(
        self, policy_name: str, min_age_days: int = 1
    ) -> ValidationCheck:
        """
        Check if ILM rollover age is reasonable.

        Args:
            policy_name: ILM policy name
            min_age_days: Minimum age in days

        Returns:
            Validation check result
        """
        try:
            policy = self.es.ilm.get_lifecycle(name=policy_name)
            rollover = policy[policy_name]["policy"]["phases"]["hot"]["actions"].get("rollover", {})
            max_age = rollover.get("max_age", "")

            # Parse age (e.g., "7d", "24h")
            if max_age.endswith("d"):
                age_days = int(max_age[:-1])
            elif max_age.endswith("h"):
                age_days = int(max_age[:-1]) / 24
            else:
                age_days = 0

            passed = age_days >= min_age_days

            return ValidationCheck(
                name="ILM Rollover Age",
                description=f"Rollover age should be >= {min_age_days} day(s)",
                passed=passed,
                actual_value=max_age,
                expected_value=f">= {min_age_days}d",
                severity="warning",
                hint=None if passed else f"Increase max_age to at least {min_age_days}d",
            )
        except Exception as e:
            logger.error("ilm_age_check_failed", error=str(e))
            return ValidationCheck(
                name="ILM Rollover Age",
                description="Failed to check ILM policy",
                passed=False,
                severity="warning",
            )

    async def check_index_count_controlled(
        self, pattern: str, max_count: int = 20, max_indices: int = None
    ) -> ValidationCheck:
        """
        Check if index count is within reasonable limits.

        Args:
            pattern: Index pattern (e.g., "logs-*")
            max_count: Maximum expected indices (preferred parameter name)
            max_indices: Alias for max_count (legacy parameter name)

        Returns:
            Validation check result
        """
        # Support both parameter names for backward compatibility.
        limit = max_count if max_indices is None else max_indices
        try:
            indices = self.es.cat.indices(index=pattern, format="json")
            count = len(indices)
            passed = count <= limit

            return ValidationCheck(
                name="Index Count",
                description=f"Should have <= {limit} indices matching {pattern}",
                passed=passed,
                actual_value=str(count),
                expected_value=f"<= {limit}",
                severity="critical",
                hint=None if passed else (
                    f"Too many indices ({count}) matching '{pattern}'. "
                    "Update the ILM policy to add max_size and max_docs rollover "
                    "conditions, then delete old tiny indices."
                ),
            )
        except Exception as e:
            logger.error("index_count_check_failed", error=str(e))
            return ValidationCheck(
                name="Index Count",
                description="Failed to check index count",
                passed=False,
                severity="critical",
            )

    async def check_shard_count_per_node(
        self, max_shards: int = 200
    ) -> ValidationCheck:
        """
        Check that no node holds more than max_shards active shards.

        Args:
            max_shards: Maximum shards permitted on a single node

        Returns:
            Validation check result
        """
        try:
            nodes = self.es.cat.nodes(format="json", h="name,shards")
            if not nodes:
                return ValidationCheck(
                    name="Shard Count Per Node",
                    description="No nodes found",
                    passed=False,
                    severity="critical",
                )

            max_found = 0
            busiest_node = ""
            for node in nodes:
                count = int(node.get("shards") or 0)
                if count > max_found:
                    max_found = count
                    busiest_node = node.get("name", "unknown")

            passed = max_found <= max_shards

            return ValidationCheck(
                name="Shard Count Per Node",
                description=f"No node should have more than {max_shards} shards",
                passed=passed,
                actual_value=f"{max_found} shards on {busiest_node}",
                expected_value=f"<= {max_shards} per node",
                severity="critical",
                hint=None if passed else (
                    f"Node '{busiest_node}' has {max_found} shards (limit {max_shards}). "
                    "Delete ephemeral or unused indices, add ILM delete phases, or increase "
                    "cluster.max_shards_per_node to make the limit explicit."
                ),
            )
        except Exception as e:
            logger.error("shard_count_per_node_check_failed", error=str(e))
            return ValidationCheck(
                name="Shard Count Per Node",
                description="Failed to check per-node shard counts",
                passed=False,
                severity="critical",
            )

    async def check_tenant_priority_configured(
        self,
        low_priority_index: str,
        high_priority_index: str,
    ) -> ValidationCheck:
        """
        Check that high_priority_index has a higher index.priority than low_priority_index.

        Args:
            low_priority_index: Index that should have the lower priority (e.g. tenant-a)
            high_priority_index: Index that should have the higher priority (e.g. tenant-b)

        Returns:
            Validation check result
        """
        try:
            settings = self.es.indices.get_settings(
                index=f"{low_priority_index},{high_priority_index}"
            )

            def _priority(index_name: str) -> int:
                raw = (
                    settings.get(index_name, {})
                    .get("settings", {})
                    .get("index", {})
                    .get("priority")
                )
                if raw is None:
                    return 0
                return int(raw)

            low_prio = _priority(low_priority_index)
            high_prio = _priority(high_priority_index)
            passed = high_prio > low_prio

            return ValidationCheck(
                name="Tenant Priority",
                description=(
                    f"{high_priority_index} should have higher index.priority "
                    f"than {low_priority_index}"
                ),
                passed=passed,
                actual_value=(
                    f"{high_priority_index}={high_prio}, "
                    f"{low_priority_index}={low_prio}"
                ),
                expected_value=f"{high_priority_index} priority > {low_priority_index} priority",
                severity="critical",
                hint=None if passed else (
                    f"Set a higher index.priority on {high_priority_index} than on "
                    f"{low_priority_index}. Example:\n"
                    f"PUT /{high_priority_index}/_settings {{\"index\":{{\"priority\":100}}}}\n"
                    f"PUT /{low_priority_index}/_settings {{\"index\":{{\"priority\":10}}}}"
                ),
            )
        except Exception as e:
            logger.error("tenant_priority_check_failed", error=str(e))
            return ValidationCheck(
                name="Tenant Priority",
                description="Failed to check tenant index priorities",
                passed=False,
                severity="critical",
            )

    async def check_shard_allocation_per_index(
        self, index_name: str, max_shards_per_node: int = 2
    ) -> ValidationCheck:
        """
        Check that index.routing.allocation.total_shards_per_node is set and
        is <= max_shards_per_node on the given index.

        Args:
            index_name: Index to inspect
            max_shards_per_node: Acceptable upper bound for the setting

        Returns:
            Validation check result
        """
        try:
            settings = self.es.indices.get_settings(index=index_name)
            raw = (
                settings.get(index_name, {})
                .get("settings", {})
                .get("index", {})
                .get("routing", {})
                .get("allocation", {})
                .get("total_shards_per_node")
            )

            if raw is None:
                return ValidationCheck(
                    name="Shard Allocation Per Index",
                    description=(
                        f"{index_name} should have "
                        f"index.routing.allocation.total_shards_per_node <= {max_shards_per_node}"
                    ),
                    passed=False,
                    actual_value="not set",
                    expected_value=f"<= {max_shards_per_node}",
                    severity="critical",
                    hint=(
                        f"Set the shard placement limit on {index_name}:\n"
                        f"PUT /{index_name}/_settings\n"
                        f"{{\"index\":{{\"routing.allocation.total_shards_per_node\":"
                        f"{max_shards_per_node}}}}}"
                    ),
                )

            actual = int(raw)
            passed = 0 < actual <= max_shards_per_node

            return ValidationCheck(
                name="Shard Allocation Per Index",
                description=(
                    f"{index_name} should have total_shards_per_node <= {max_shards_per_node}"
                ),
                passed=passed,
                actual_value=str(actual),
                expected_value=f"1–{max_shards_per_node}",
                severity="critical",
                hint=None if passed else (
                    f"Reduce total_shards_per_node on {index_name} to {max_shards_per_node} "
                    f"or fewer to prevent shard concentration on a single node."
                ),
            )
        except Exception as e:
            logger.error("shard_allocation_per_index_check_failed", error=str(e))
            return ValidationCheck(
                name="Shard Allocation Per Index",
                description="Failed to check shard allocation setting",
                passed=False,
                severity="critical",
            )

    async def check_has_dedicated_masters(self) -> ValidationCheck:
        """
        Check if cluster has dedicated master-only nodes.

        Returns:
            Validation check result
        """
        try:
            nodes = self.es.cat.nodes(format="json", h="name,node.role")

            # Check for nodes with ONLY master role
            master_only_nodes = [
                n for n in nodes
                if n.get("node.role") == "m" or n.get("node.role") == "master"
            ]

            has_dedicated = len(master_only_nodes) > 0

            return ValidationCheck(
                name="Dedicated Masters",
                description="Cluster should have dedicated master-only nodes",
                passed=has_dedicated,
                actual_value=f"{len(master_only_nodes)} dedicated masters",
                expected_value=">= 1 dedicated master node",
                severity="critical",
                hint=None if has_dedicated else "Add dedicated master-only nodes (no data role)",
            )
        except Exception as e:
            logger.error("dedicated_masters_check_failed", error=str(e))
            return ValidationCheck(
                name="Dedicated Masters",
                description="Failed to check node roles",
                passed=False,
                severity="critical",
            )

    async def check_master_nodes_sizing(
        self, min_ram_gb: int = 4
    ) -> ValidationCheck:
        """
        Check if master nodes are properly sized.

        Args:
            min_ram_gb: Minimum RAM in GB for master nodes

        Returns:
            Validation check result
        """
        try:
            nodes = self.es.nodes.stats()

            # Find master-eligible nodes
            master_nodes = []
            for node_id, node_data in nodes["nodes"].items():
                roles = node_data.get("roles", [])
                if "master" in roles:
                    ram_bytes = node_data["os"]["mem"]["total_in_bytes"]
                    ram_gb = ram_bytes / (1024**3)
                    master_nodes.append({"name": node_data["name"], "ram_gb": ram_gb})

            if not master_nodes:
                return ValidationCheck(
                    name="Master Node Sizing",
                    description="No master nodes found",
                    passed=False,
                    severity="critical",
                )

            # Check if all master nodes meet minimum
            undersized = [n for n in master_nodes if n["ram_gb"] < min_ram_gb]
            passed = len(undersized) == 0

            return ValidationCheck(
                name="Master Node Sizing",
                description=f"Master nodes should have >= {min_ram_gb}GB RAM",
                passed=passed,
                actual_value=f"{master_nodes[0]['ram_gb']:.1f}GB" if master_nodes else "unknown",
                expected_value=f">= {min_ram_gb}GB",
                severity="warning",
                hint=None if passed else f"Master nodes need more RAM (found {undersized[0]['ram_gb']:.1f}GB)",
            )
        except Exception as e:
            logger.error("master_sizing_check_failed", error=str(e))
            return ValidationCheck(
                name="Master Node Sizing",
                description="Failed to check master node sizing",
                passed=False,
                severity="warning",
            )

    async def check_pending_tasks(
        self, max_pending: int = 10, max_tasks: int = None
    ) -> ValidationCheck:
        """
        Check cluster pending task count.

        Args:
            max_pending: Maximum acceptable pending tasks (legacy name)
            max_tasks: Maximum acceptable pending tasks (preferred name; overrides max_pending)

        Returns:
            Validation check result
        """
        limit = max_tasks if max_tasks is not None else max_pending
        try:
            pending = self.es.cluster.pending_tasks()
            task_count = len(pending.get("tasks", []))
            passed = task_count <= limit

            return ValidationCheck(
                name="Pending Tasks",
                description=f"Should have <= {limit} pending cluster tasks",
                passed=passed,
                actual_value=str(task_count),
                expected_value=f"<= {limit}",
                severity="critical",
                hint=None if passed else (
                    f"Master task queue has {task_count} pending tasks (limit {limit}). "
                    "This indicates master node contention — commonly caused by rapid "
                    "index creation/deletion churn. "
                    "Run: DELETE /temp-* to remove ephemeral indices, then recheck."
                ),
            )
        except Exception as e:
            logger.error("pending_tasks_check_failed", error=str(e))
            return ValidationCheck(
                name="Pending Tasks",
                description="Failed to check pending tasks",
                passed=False,
                severity="critical",
            )

    async def check_node_memory(
        self, min_ram_gb: int = 8, min_gb: int = None
    ) -> ValidationCheck:
        """
        Check if nodes have sufficient memory.

        Args:
            min_ram_gb: Minimum RAM in GB (legacy parameter name)
            min_gb: Minimum RAM in GB (preferred parameter name; overrides min_ram_gb)

        Returns:
            Validation check result
        """
        limit = min_gb if min_gb is not None else min_ram_gb
        try:
            node_stats = self.es.nodes.stats(metric="os")

            min_node_ram = float("inf")
            for node_id, stats in node_stats["nodes"].items():
                ram_bytes = stats["os"]["mem"]["total_in_bytes"]
                ram_gb = ram_bytes / (1024 ** 3)
                min_node_ram = min(min_node_ram, ram_gb)

            passed = min_node_ram >= limit

            return ValidationCheck(
                name="Node Memory",
                description=f"All nodes should have >= {limit} GB RAM",
                passed=passed,
                actual_value=f"{min_node_ram:.1f} GB (smallest node)",
                expected_value=f">= {limit} GB",
                severity="critical",
                hint=None if passed else (
                    f"Smallest node has {min_node_ram:.1f} GB RAM (need {limit} GB). "
                    f"Scale up nodes to {limit} GB+ so the 50/50 heap-to-page-cache split "
                    "gives enough page cache for the HNSW vector graph."
                ),
            )
        except Exception as e:
            logger.error("node_memory_check_failed", error=str(e))
            return ValidationCheck(
                name="Node Memory",
                description="Failed to check node memory",
                passed=False,
                severity="critical",
            )

    async def check_heap_configuration(self) -> ValidationCheck:
        """
        Check if heap is properly configured (<=50% of RAM).

        Elasticsearch must leave at least 50% of node RAM free for the OS page
        cache, which is critical for HNSW vector graph performance (and Lucene
        I/O generally). Heap above 50% of RAM starves the page cache.

        Returns:
            Validation check result
        """
        try:
            node_stats = self.es.nodes.stats(metric="jvm,os")

            worst_pct = 0.0
            worst_node = ""
            total_ram_gb = 0.0
            heap_gb = 0.0

            for node_id, stats in node_stats["nodes"].items():
                ram_bytes = stats["os"]["mem"]["total_in_bytes"]
                heap_bytes = stats["jvm"]["mem"]["heap_max_in_bytes"]
                pct = (heap_bytes / ram_bytes) * 100 if ram_bytes else 0
                if pct > worst_pct:
                    worst_pct = pct
                    worst_node = stats.get("name", node_id)
                    total_ram_gb = ram_bytes / (1024 ** 3)
                    heap_gb = heap_bytes / (1024 ** 3)

            # Heap must be <= 50% of total RAM.
            passed = worst_pct <= 50.0

            return ValidationCheck(
                name="Heap Configuration",
                description="JVM heap must be <= 50% of total node RAM",
                passed=passed,
                actual_value=f"{heap_gb:.1f} GB ({worst_pct:.0f}% of RAM) on {worst_node}",
                expected_value=f"<= 50% of {total_ram_gb:.0f} GB RAM",
                severity="critical",
                hint=None if passed else (
                    f"Node '{worst_node}' has heap at {worst_pct:.0f}% of RAM "
                    f"(need <= 50%). "
                    f"Target heap: {total_ram_gb/2:.0f} GB. "
                    "On Elastic Cloud, scale the node to a larger instance size — "
                    "heap is automatically set to 50% of instance RAM."
                ),
            )

            return ValidationCheck(
                name="Heap Configuration",
                description="No nodes found",
                passed=False,
                severity="warning",
            )
        except Exception as e:
            logger.error("heap_check_failed", error=str(e))
            return ValidationCheck(
                name="Heap Configuration",
                description="Failed to check heap configuration",
                passed=False,
                severity="warning",
            )

    async def check_circuit_breakers_enabled(self) -> ValidationCheck:
        """
        Check if circuit breakers are enabled.

        Returns:
            Validation check result
        """
        try:
            stats = self.es.nodes.stats(metric="breaker")

            # Circuit breakers should exist and have limits
            has_breakers = False
            for node_id, node_stats in stats["nodes"].items():
                breakers = node_stats.get("breakers", {})
                has_breakers = len(breakers) > 0
                break

            return ValidationCheck(
                name="Circuit Breakers",
                description="Circuit breakers should be enabled",
                passed=has_breakers,
                actual_value="enabled" if has_breakers else "disabled",
                expected_value="enabled",
                severity="info",
                hint=None if has_breakers else "Circuit breakers protect cluster from OOM",
            )
        except Exception as e:
            logger.error("circuit_breakers_check_failed", error=str(e))
            return ValidationCheck(
                name="Circuit Breakers",
                description="Failed to check circuit breakers",
                passed=False,
                severity="info",
            )

    async def check_search_throttling_enabled(self) -> ValidationCheck:
        """
        Check if search throttling is configured.

        Returns:
            Validation check result
        """
        try:
            settings = self.es.cluster.get_settings()

            # Check for search slowlog or rate limiting settings
            search_settings = settings.get("persistent", {})
            has_throttling = any("search" in str(k).lower() and "slowlog" in str(k).lower()
                                for k in search_settings.keys())

            return ValidationCheck(
                name="Search Throttling",
                description="Search rate limiting should be configured",
                passed=has_throttling,
                actual_value="configured" if has_throttling else "not configured",
                expected_value="configured",
                severity="critical",
                hint=None if has_throttling else "Configure search slowlog thresholds",
            )
        except Exception as e:
            logger.error("search_throttling_check_failed", error=str(e))
            return ValidationCheck(
                name="Search Throttling",
                description="Failed to check search throttling",
                passed=False,
                severity="critical",
            )

    async def check_index_throttling_enabled(self) -> ValidationCheck:
        """
        Check if indexing throttling is configured.

        Returns:
            Validation check result
        """
        try:
            settings = self.es.cluster.get_settings()

            # Check for indexing slowlog or rate limiting settings
            index_settings = settings.get("persistent", {})
            has_throttling = any("index" in str(k).lower() and "slowlog" in str(k).lower()
                                for k in index_settings.keys())

            return ValidationCheck(
                name="Index Throttling",
                description="Indexing rate limiting should be configured",
                passed=has_throttling,
                actual_value="configured" if has_throttling else "not configured",
                expected_value="configured",
                severity="critical",
                hint=None if has_throttling else "Configure indexing slowlog thresholds",
            )
        except Exception as e:
            logger.error("index_throttling_check_failed", error=str(e))
            return ValidationCheck(
                name="Index Throttling",
                description="Failed to check index throttling",
                passed=False,
                severity="critical",
            )

    async def check_shard_allocation_awareness(self) -> ValidationCheck:
        """
        Check if shard allocation awareness is configured.

        Returns:
            Validation check result
        """
        try:
            settings = self.es.cluster.get_settings()

            # Check for allocation awareness settings
            cluster_settings = settings.get("persistent", {})
            has_awareness = "cluster.routing.allocation.awareness.attributes" in cluster_settings

            return ValidationCheck(
                name="Shard Allocation Awareness",
                description="Allocation awareness should be configured",
                passed=has_awareness,
                actual_value="configured" if has_awareness else "not configured",
                expected_value="configured",
                severity="warning",
                hint=None if has_awareness else "Configure allocation awareness for tenant isolation",
            )
        except Exception as e:
            logger.error("allocation_awareness_check_failed", error=str(e))
            return ValidationCheck(
                name="Shard Allocation Awareness",
                description="Failed to check allocation awareness",
                passed=False,
                severity="warning",
            )

    def create_validation_result(
        self, checks: List[ValidationCheck]
    ) -> ValidationResult:
        """
        Create validation result from checks.

        Args:
            checks: List of validation checks

        Returns:
            Validation result with summary
        """
        passed_count = sum(1 for c in checks if c.passed)
        total_count = len(checks)
        all_critical_passed = all(
            c.passed for c in checks if c.severity == "critical"
        )

        return ValidationResult(
            passed=all_critical_passed,
            checks=checks,
            total_count=total_count,
            passed_count=passed_count,
        )

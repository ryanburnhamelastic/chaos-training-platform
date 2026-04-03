"""Elastic Cloud cluster management via REST API."""

import os
import httpx
import asyncio
from typing import Dict, Any, Optional
import structlog
from pydantic import BaseModel

logger = structlog.get_logger()


class DeploymentConfig(BaseModel):
    """Configuration for creating an Elastic Cloud deployment."""

    name: str
    version: str = "9.3.2"
    region: str = "aws-us-east-2"
    hot_tier_size_mb: int = 4096  # 4GB RAM
    hot_tier_nodes: int = 2
    zone_count: int = 1


class ClusterCredentials(BaseModel):
    """Cluster connection credentials."""

    deployment_id: str
    elasticsearch_url: str
    kibana_url: str
    username: str
    password: str


class ElasticCloudManager:
    """Manage Elastic Cloud deployments via REST API."""

    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize Elastic Cloud manager.

        Args:
            api_key: Elastic Cloud API key (optional, will read from settings DB if not provided)
        """
        # Try to get API key from parameter, then env var, then settings DB
        if api_key:
            self.api_key = api_key
        else:
            # Try environment variable first (for backward compatibility)
            self.api_key = os.getenv("EC_API_KEY")

            # If not in env, try to read from settings DB
            if not self.api_key:
                try:
                    from chaos_platform.utils.state import get_state_manager
                    state_manager = get_state_manager()
                    self.api_key = state_manager.get_setting("ec_api_key")
                except Exception as e:
                    logger.warning("failed_to_read_api_key_from_db", error=str(e))

        if not self.api_key:
            raise ValueError("Elastic Cloud API key not configured. Please configure it through the setup page.")

        self.base_url = os.getenv("EC_BASE_URL", "https://api.elastic-cloud.com")
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "Authorization": f"ApiKey {self.api_key}",
                "Content-Type": "application/json",
            },
            timeout=30.0,
        )

    async def create_stateful_deployment(
        self, config: DeploymentConfig
    ) -> Dict[str, Any]:
        """
        Create a Stateful Elasticsearch deployment.

        Args:
            config: Deployment configuration

        Returns:
            Deployment info with ID and status

        Raises:
            httpx.HTTPError: If API call fails
        """
        logger.info(
            "creating_deployment",
            name=config.name,
            region=config.region,
            size_mb=config.hot_tier_size_mb,
        )

        # size.value is per-zone memory. For > 1 node/zone, multiply accordingly.
        nodes_per_zone = max(1, config.hot_tier_nodes // config.zone_count)
        size_per_zone = config.hot_tier_size_mb * nodes_per_zone

        version = config.version

        # Exact payload shape from Cloud Console for aws-cpu-optimized-faster-warm-arm.
        # All topology elements must be present; disabled tiers use size: 0.
        deployment_request = {
            "name": config.name,
            "settings": {
                "autoscaling_enabled": False,
                "solution_type": "observability",
            },
            "metadata": {"system_owned": False},
            "resources": {
                "elasticsearch": [
                    {
                        "ref_id": "main-elasticsearch",
                        "region": config.region,
                        "plan": {
                            "deployment_template": {
                                "id": "aws-cpu-optimized-faster-warm-arm",
                            },
                            "elasticsearch": {
                                "version": version,
                                "enabled_built_in_plugins": [],
                            },
                            "cluster_topology": [
                                {
                                    "id": "hot_content",
                                    "node_roles": [
                                        "master", "ingest", "transform",
                                        "data_hot", "remote_cluster_client", "data_content",
                                    ],
                                    "zone_count": config.zone_count,
                                    "elasticsearch": {"node_attributes": {"data": "hot"}},
                                    "instance_configuration_id": "aws.es.datahot.c8gd",
                                    "size": {"value": size_per_zone, "resource": "memory"},
                                },
                                {
                                    "id": "warm",
                                    "node_roles": ["data_warm", "remote_cluster_client"],
                                    "zone_count": 2,
                                    "elasticsearch": {"node_attributes": {"data": "warm"}},
                                    "instance_configuration_id": "aws.es.datawarm.i3en",
                                    "size": {"value": 0, "resource": "memory"},
                                },
                                {
                                    "id": "cold",
                                    "node_roles": ["data_cold", "remote_cluster_client"],
                                    "zone_count": 1,
                                    "elasticsearch": {"node_attributes": {"data": "cold"}},
                                    "instance_configuration_id": "aws.es.datacold.i3en",
                                    "size": {"value": 0, "resource": "memory"},
                                },
                                {
                                    "id": "frozen",
                                    "node_roles": ["data_frozen"],
                                    "zone_count": 1,
                                    "elasticsearch": {"node_attributes": {"data": "frozen"}},
                                    "instance_configuration_id": "aws.es.datafrozen.i3en",
                                    "size": {"value": 0, "resource": "memory"},
                                },
                                {
                                    "id": "master",
                                    "node_roles": ["master", "remote_cluster_client"],
                                    "zone_count": 3,
                                    "instance_configuration_id": "aws.es.master.c8gd",
                                    "size": {"value": 0, "resource": "memory"},
                                },
                                {
                                    "id": "coordinating",
                                    "node_roles": ["ingest", "remote_cluster_client"],
                                    "zone_count": 2,
                                    "instance_configuration_id": "aws.es.coordinating.m6gd",
                                    "size": {"value": 0, "resource": "memory"},
                                },
                                {
                                    "id": "ml",
                                    "node_roles": ["ml", "remote_cluster_client"],
                                    "zone_count": 1,
                                    "instance_configuration_id": "aws.es.ml.c5d",
                                    "autoscaling_tier_override": True,
                                    "autoscaling_min": {"value": 0, "resource": "memory"},
                                    "autoscaling_max": {"value": 65536, "resource": "memory"},
                                },
                            ],
                        },
                        "settings": {"dedicated_masters_threshold": 6},  # require masters only at ≥6 data nodes
                    }
                ],
                "kibana": [
                    {
                        "ref_id": "main-kibana",
                        "region": config.region,
                        "elasticsearch_cluster_ref_id": "main-elasticsearch",
                        "plan": {
                            "kibana": {"version": version},
                            "cluster_topology": [
                                {
                                    "instance_configuration_id": "aws.kibana.c8gd",
                                    "size": {"value": 1024, "resource": "memory"},
                                    "zone_count": 1,
                                }
                            ],
                        },
                    }
                ],
                "integrations_server": [
                    {
                        "ref_id": "main-integrations_server",
                        "region": config.region,
                        "elasticsearch_cluster_ref_id": "main-elasticsearch",
                        "plan": {
                            "integrations_server": {"version": version},
                            "cluster_topology": [
                                {
                                    "instance_configuration_id": "aws.integrationsserver.c8gd",
                                    "size": {"value": 1024, "resource": "memory"},
                                    "zone_count": 1,
                                }
                            ],
                        },
                    }
                ],
            },
        }

        # Create deployment
        response = await self.client.post(
            "/api/v1/deployments", json=deployment_request
        )
        if not response.is_success:
            body = response.text
            logger.error(
                "deployment_api_error",
                status=response.status_code,
                body=body,
            )
            raise ValueError(f"EC API {response.status_code}: {body}")
        response.raise_for_status()

        deployment_data = response.json()
        deployment_id = deployment_data["id"]

        # Extract elastic user password from create response — only returned at creation time.
        # NOTE: The CREATE response returns resources as a LIST with {kind, credentials, ...}.
        #       The GET response returns resources as a DICT keyed by type. Different schemas.
        init_password = None
        for resource in deployment_data.get("resources", []):
            if isinstance(resource, dict) and resource.get("kind") == "elasticsearch":
                creds = resource.get("credentials", {})
                if creds and creds.get("password"):
                    init_password = creds["password"]
                    break

        logger.info("deployment_created", deployment_id=deployment_id, has_password=bool(init_password))

        # Wait for deployment to be ready
        await self._wait_for_deployment_ready(deployment_id)

        # Get cluster URLs (no password reset needed — we have the password from create)
        es_url, kibana_url = await self._get_cluster_urls(deployment_id)

        credentials = ClusterCredentials(
            deployment_id=deployment_id,
            elasticsearch_url=es_url,
            kibana_url=kibana_url,
            username="elastic",
            password=init_password or "",
        )

        return {
            "deployment_id": deployment_id,
            "status": "ready",
            "credentials": credentials.model_dump(),
        }

    async def _wait_for_deployment_ready(
        self, deployment_id: str, max_wait_minutes: int = 15
    ) -> None:
        """
        Wait for deployment to be ready.

        Args:
            deployment_id: Deployment ID
            max_wait_minutes: Maximum time to wait

        Raises:
            TimeoutError: If deployment not ready within max_wait_minutes
        """
        logger.info("waiting_for_deployment", deployment_id=deployment_id)

        max_attempts = max_wait_minutes * 6  # Check every 10 seconds
        for attempt in range(max_attempts):
            response = await self.client.get(f"/api/v1/deployments/{deployment_id}")
            response.raise_for_status()

            data = response.json()
            elasticsearch_status = data["resources"]["elasticsearch"][0]["info"]["status"]

            if elasticsearch_status == "started":
                logger.info("deployment_ready", deployment_id=deployment_id)
                return

            logger.info(
                "deployment_not_ready",
                deployment_id=deployment_id,
                status=elasticsearch_status,
                attempt=attempt + 1,
            )

            await asyncio.sleep(10)

        raise TimeoutError(
            f"Deployment {deployment_id} not ready after {max_wait_minutes} minutes"
        )

    async def _get_cluster_urls(self, deployment_id: str) -> tuple:
        """
        Get ES and Kibana service URLs from deployment info.

        Returns:
            (elasticsearch_url, kibana_url) as full https:// URLs
        """
        response = await self.client.get(f"/api/v1/deployments/{deployment_id}")
        response.raise_for_status()

        data = response.json()
        es_resource = data["resources"]["elasticsearch"][0]
        kibana_resource = data["resources"]["kibana"][0]

        # service_url is the full https:// URL in 9.x; endpoint is the hostname in older format
        es_info = es_resource.get("info", {})
        es_url = (
            es_info.get("metadata", {}).get("service_url")
            or es_info.get("metadata", {}).get("endpoint", "")
        )
        kibana_info = kibana_resource.get("info", {})
        kibana_url = (
            kibana_info.get("metadata", {}).get("service_url")
            or kibana_info.get("metadata", {}).get("endpoint", "")
        )

        # Ensure URLs have https:// prefix
        if es_url and not es_url.startswith("http"):
            es_url = f"https://{es_url}"
        if kibana_url and not kibana_url.startswith("http"):
            kibana_url = f"https://{kibana_url}"

        logger.info("extracted_urls", es_url=es_url, kibana_url=kibana_url)
        return es_url, kibana_url

    async def delete_deployment(self, deployment_id: str) -> None:
        """
        Delete a deployment.

        Args:
            deployment_id: Deployment ID
        """
        logger.info("deleting_deployment", deployment_id=deployment_id)

        response = await self.client.delete(f"/api/v1/deployments/{deployment_id}")
        response.raise_for_status()

        logger.info("deployment_deleted", deployment_id=deployment_id)

    async def get_deployment_status(self, deployment_id: str) -> Dict[str, Any]:
        """
        Get deployment status.

        Args:
            deployment_id: Deployment ID

        Returns:
            Deployment status information
        """
        response = await self.client.get(f"/api/v1/deployments/{deployment_id}")
        response.raise_for_status()

        data = response.json()
        elasticsearch_status = data["resources"]["elasticsearch"][0]["info"]["status"]

        return {
            "deployment_id": deployment_id,
            "status": elasticsearch_status,
            "healthy": data["healthy"],
        }

    def estimate_cost(
        self, size_mb: int, nodes: int, duration_hours: int = 4
    ) -> Dict[str, Any]:
        """
        Estimate cluster cost.

        Args:
            size_mb: Memory per node in MB
            nodes: Number of nodes
            duration_hours: Expected duration in hours

        Returns:
            Cost estimation
        """
        # Rough estimation (adjust based on actual Elastic Cloud pricing)
        # $0.60 per GB RAM per hour (approximate)
        hourly_rate_per_gb = 0.60
        total_gb = (size_mb / 1024) * nodes
        hourly_rate = total_gb * hourly_rate_per_gb

        estimated_total = hourly_rate * duration_hours

        return {
            "hourly_rate": round(hourly_rate, 2),
            "estimated_duration_hours": duration_hours,
            "estimated_total": round(estimated_total, 2),
            "warning": estimated_total > 20,
        }

    async def close(self):
        """Close HTTP client."""
        await self.client.aclose()

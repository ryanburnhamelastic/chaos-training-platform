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
    version: str = "8.17.0"
    region: str = "us-east-1"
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

        # Build deployment request
        deployment_request = {
            "name": config.name,
            "resources": {
                "elasticsearch": [
                    {
                        "region": config.region,
                        "ref_id": "main-elasticsearch",
                        "plan": {
                            "cluster_topology": [
                                {
                                    "id": "hot_content",
                                    "node_type": {
                                        "data": True,
                                        "ingest": True,
                                        "master": True,
                                    },
                                    "zone_count": config.zone_count,
                                    "elasticsearch": {
                                        "node_attributes": {"data": "hot"}
                                    },
                                    "size": {
                                        "resource": "memory",
                                        "value": config.hot_tier_size_mb,
                                    },
                                    "instance_configuration_id": "aws.data.highio.i3",
                                }
                            ],
                            "elasticsearch": {"version": config.version},
                        },
                    }
                ],
                "kibana": [
                    {
                        "elasticsearch_cluster_ref_id": "main-elasticsearch",
                        "region": config.region,
                        "plan": {
                            "cluster_topology": [
                                {
                                    "size": {
                                        "resource": "memory",
                                        "value": 1024,
                                    },
                                    "zone_count": 1,
                                }
                            ],
                            "kibana": {"version": config.version},
                        },
                    }
                ],
            },
        }

        # Create deployment
        response = await self.client.post(
            "/api/v1/deployments", json=deployment_request
        )
        response.raise_for_status()

        deployment_data = response.json()
        deployment_id = deployment_data["id"]

        logger.info("deployment_created", deployment_id=deployment_id)

        # Wait for deployment to be ready
        await self._wait_for_deployment_ready(deployment_id)

        # Get credentials
        credentials = await self.get_cluster_credentials(deployment_id)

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

    async def get_cluster_credentials(
        self, deployment_id: str
    ) -> ClusterCredentials:
        """
        Get cluster connection credentials.

        Args:
            deployment_id: Deployment ID

        Returns:
            Cluster credentials with URLs and password
        """
        # Get deployment info
        response = await self.client.get(f"/api/v1/deployments/{deployment_id}")
        response.raise_for_status()

        data = response.json()
        es_resource = data["resources"]["elasticsearch"][0]
        kibana_resource = data["resources"]["kibana"][0]

        # Extract URLs
        es_url = es_resource["info"]["metadata"]["endpoint"]
        kibana_url = kibana_resource["info"]["metadata"]["endpoint"]

        # Get credentials from deployment metadata
        # Note: Password is only available during creation via specific API call
        # For simplicity, we'll use the elastic user with a reset password
        username = "elastic"

        # Reset elastic user password to get new credentials
        response = await self.client.post(
            f"/api/v1/deployments/{deployment_id}/_reset-password"
        )
        response.raise_for_status()
        password = response.json()["password"]

        return ClusterCredentials(
            deployment_id=deployment_id,
            elasticsearch_url=f"https://{es_url}",
            kibana_url=f"https://{kibana_url}",
            username=username,
            password=password,
        )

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

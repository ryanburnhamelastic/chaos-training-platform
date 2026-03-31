"""Settings and configuration API endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
import structlog

from chaos_platform.utils.state import get_state_manager

logger = structlog.get_logger()

router = APIRouter()


class ConfigRequest(BaseModel):
    """Request model for saving configuration."""

    ec_api_key: str = Field(..., min_length=10, description="Elastic Cloud API key")


class ConfigStatus(BaseModel):
    """Configuration status response."""

    configured: bool
    has_api_key: bool


@router.get("/status", response_model=ConfigStatus)
async def get_config_status():
    """
    Check if the app is configured.

    Returns whether the Elastic Cloud API key has been set.
    """
    state_manager = get_state_manager()
    has_api_key = state_manager.is_configured()

    return ConfigStatus(
        configured=has_api_key,
        has_api_key=has_api_key,
    )


@router.post("/setup")
async def setup_config(config: ConfigRequest):
    """
    Save configuration settings.

    Stores the Elastic Cloud API key securely in the database.
    """
    logger.info("saving_configuration")

    try:
        state_manager = get_state_manager()

        # Save API key
        state_manager.set_setting("ec_api_key", config.ec_api_key)

        logger.info("configuration_saved")

        return {
            "status": "success",
            "message": "Configuration saved successfully",
            "configured": True,
        }

    except Exception as e:
        logger.error("configuration_save_failed", error=str(e))
        raise HTTPException(
            status_code=500,
            detail=f"Failed to save configuration: {str(e)}"
        )


@router.post("/verify-api-key")
async def verify_api_key(config: ConfigRequest):
    """
    Verify that an API key is valid by testing it against Elastic Cloud API.

    Does not save the key, just validates it.
    """
    logger.info("verifying_api_key")

    try:
        from chaos_platform.core.cluster_manager import ElasticCloudManager
        import httpx

        # Try to make a simple API call with the key
        async with httpx.AsyncClient(
            base_url="https://api.elastic-cloud.com",
            headers={
                "Authorization": f"ApiKey {config.ec_api_key}",
                "Content-Type": "application/json",
            },
            timeout=10.0,
        ) as client:
            # Try to list deployments (this endpoint requires valid auth)
            response = await client.get("/api/v1/deployments")

            if response.status_code == 200:
                logger.info("api_key_valid")
                return {
                    "valid": True,
                    "message": "API key is valid",
                }
            elif response.status_code == 401 or response.status_code == 403:
                logger.warning("api_key_invalid", status=response.status_code)
                return {
                    "valid": False,
                    "message": "API key is invalid or does not have sufficient permissions",
                }
            else:
                logger.error("api_key_verification_failed", status=response.status_code)
                return {
                    "valid": False,
                    "message": f"Unexpected response from Elastic Cloud API: {response.status_code}",
                }

    except httpx.HTTPError as e:
        logger.error("api_key_verification_error", error=str(e))
        raise HTTPException(
            status_code=500,
            detail=f"Failed to verify API key: {str(e)}"
        )


@router.delete("/reset")
async def reset_config():
    """
    Reset configuration by deleting the API key.

    Useful for testing or switching accounts.
    """
    logger.info("resetting_configuration")

    try:
        state_manager = get_state_manager()
        state_manager.delete_setting("ec_api_key")

        logger.info("configuration_reset")

        return {
            "status": "success",
            "message": "Configuration reset successfully",
            "configured": False,
        }

    except Exception as e:
        logger.error("configuration_reset_failed", error=str(e))
        raise HTTPException(
            status_code=500,
            detail=f"Failed to reset configuration: {str(e)}"
        )

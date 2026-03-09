"""
Instagram Publisher — Instagram Graph API integration for carousel posting.

Handles:
- Temporary image serving for the Graph API
- Carousel container creation (individual items + carousel)
- Post publishing
- Container status polling

NOTE: Requires INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_ACCOUNT_ID in .env.
These will be provided by the user later.
"""

import asyncio
import logging
import time
from pathlib import Path

import aiohttp
import requests

import config

logger = logging.getLogger(__name__)

GRAPH_API_BASE = "https://graph.facebook.com/v22.0"
MAX_RETRIES = 3
POLL_INTERVAL = 5  # seconds
MAX_POLL_ATTEMPTS = 30  # max 2.5 minutes polling


class InstagramPublishError(Exception):
    """Raised when Instagram publishing fails."""
    pass


def _check_credentials():
    """Verify Instagram credentials are configured."""
    if not config.INSTAGRAM_ACCESS_TOKEN or config.INSTAGRAM_ACCESS_TOKEN == "your_instagram_access_token_here":
        raise InstagramPublishError(
            "Instagram API credentials not configured. "
            "Please set INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_ACCOUNT_ID in your .env file."
        )
    if not config.INSTAGRAM_ACCOUNT_ID or config.INSTAGRAM_ACCOUNT_ID == "your_instagram_account_id_here":
        raise InstagramPublishError(
            "Instagram Account ID not configured. "
            "Please set INSTAGRAM_ACCOUNT_ID in your .env file."
        )


def _make_api_request(
    method: str, 
    endpoint: str, 
    params: dict = None,
    retries: int = MAX_RETRIES,
) -> dict:
    """
    Make a request to the Instagram Graph API with retry logic.
    
    Args:
        method: HTTP method (GET or POST).
        endpoint: API endpoint path.
        params: Request parameters.
        retries: Number of retry attempts.
        
    Returns:
        dict: API response JSON.
    """
    url = f"{GRAPH_API_BASE}/{endpoint}"
    params = params or {}
    params["access_token"] = config.INSTAGRAM_ACCESS_TOKEN
    
    for attempt in range(retries):
        try:
            if method == "POST":
                resp = requests.post(url, data=params, timeout=30)
            else:
                resp = requests.get(url, params=params, timeout=30)
            
            data = resp.json()
            
            if "error" in data:
                error_msg = data["error"].get("message", "Unknown error")
                error_code = data["error"].get("code", "N/A")
                logger.error(f"Graph API error (code={error_code}): {error_msg}")
                
                # Retry on transient errors
                if error_code in (1, 2, 4, 17, 341):
                    if attempt < retries - 1:
                        wait_time = (attempt + 1) * 5
                        logger.info(f"Retrying in {wait_time}s...")
                        time.sleep(wait_time)
                        continue
                
                raise InstagramPublishError(f"API error: {error_msg}")
            
            return data
            
        except requests.RequestException as e:
            logger.error(f"Request failed (attempt {attempt + 1}/{retries}): {e}")
            if attempt < retries - 1:
                time.sleep((attempt + 1) * 3)
            else:
                raise InstagramPublishError(f"Request failed after {retries} attempts: {e}")
    
    raise InstagramPublishError("Unexpected retry exhaustion")


def check_container_status(container_id: str) -> str:
    """
    Poll the status of a media container.
    
    Args:
        container_id: The container ID to check.
        
    Returns:
        str: Container status (FINISHED, ERROR, IN_PROGRESS, EXPIRED).
    """
    data = _make_api_request("GET", container_id, {"fields": "status_code"})
    return data.get("status_code", "UNKNOWN")


def _wait_for_container(container_id: str) -> bool:
    """
    Wait for a media container to finish processing.
    
    Args:
        container_id: The container ID to wait for.
        
    Returns:
        bool: True if container is ready.
    """
    for attempt in range(MAX_POLL_ATTEMPTS):
        status = check_container_status(container_id)
        logger.info(f"Container {container_id}: status={status} (poll {attempt + 1})")
        
        if status == "FINISHED":
            return True
        elif status == "ERROR":
            raise InstagramPublishError(f"Container {container_id} failed processing")
        elif status == "EXPIRED":
            raise InstagramPublishError(f"Container {container_id} expired")
        
        time.sleep(POLL_INTERVAL)
    
    raise InstagramPublishError(
        f"Container {container_id} timed out after {MAX_POLL_ATTEMPTS * POLL_INTERVAL}s"
    )


def create_carousel_post(image_urls: list[str], caption: str) -> str:
    """
    Create and publish an Instagram carousel post.
    
    3-step Instagram Graph API flow:
    1. Create individual media containers for each image
    2. Create carousel container with all children
    3. Publish the carousel
    
    Args:
        image_urls: List of publicly accessible image URLs.
        caption: Post caption/description.
        
    Returns:
        str: Published post ID.
    """
    _check_credentials()
    
    ig_user_id = config.INSTAGRAM_ACCOUNT_ID
    
    # Step 1: Create individual media containers
    logger.info(f"Creating {len(image_urls)} media containers...")
    container_ids = []
    
    for i, url in enumerate(image_urls):
        logger.info(f"Creating container for image {i + 1}/{len(image_urls)}: {url[:80]}...")
        
        data = _make_api_request("POST", f"{ig_user_id}/media", {
            "image_url": url,
            "is_carousel_item": "true",
        })
        
        container_id = data.get("id")
        if not container_id:
            raise InstagramPublishError(f"No container ID returned for image {i + 1}")
        
        container_ids.append(container_id)
        logger.info(f"Container created: {container_id}")
    
    # Wait for all containers to finish processing
    logger.info("Waiting for all containers to finish processing...")
    for cid in container_ids:
        _wait_for_container(cid)
    
    # Step 2: Create carousel container
    logger.info("Creating carousel container...")
    carousel_data = _make_api_request("POST", f"{ig_user_id}/media", {
        "media_type": "CAROUSEL",
        "children": ",".join(container_ids),
        "caption": caption,
    })
    
    carousel_id = carousel_data.get("id")
    if not carousel_id:
        raise InstagramPublishError("No carousel container ID returned")
    
    logger.info(f"Carousel container created: {carousel_id}")
    
    # Wait for carousel to be ready
    _wait_for_container(carousel_id)
    
    # Step 3: Publish
    logger.info("Publishing carousel post...")
    publish_data = _make_api_request("POST", f"{ig_user_id}/media_publish", {
        "creation_id": carousel_id,
    })
    
    post_id = publish_data.get("id")
    if not post_id:
        raise InstagramPublishError("No post ID returned after publishing")
    
    logger.info(f"✅ Carousel published successfully! Post ID: {post_id}")
    return post_id


async def start_image_server(
    image_paths: list[Path], 
    port: int = 8000,
) -> tuple:
    """
    Start a temporary HTTP server to serve images publicly.
    
    The Instagram Graph API requires images to be accessible via public URLs.
    This starts an aiohttp server to serve local files.
    
    Args:
        image_paths: List of local image file paths.
        port: Port to serve on.
        
    Returns:
        tuple: (aiohttp.web.AppRunner, list of public URLs)
    """
    from aiohttp import web
    
    app = web.Application()
    
    # Create routes for each image
    image_map = {}
    for i, path in enumerate(image_paths):
        filename = f"slide_{i + 1}.png"
        image_map[filename] = path
    
    async def serve_image(request):
        filename = request.match_info["filename"]
        if filename not in image_map:
            return web.Response(status=404)
        
        file_path = image_map[filename]
        return web.FileResponse(file_path)
    
    app.router.add_get("/images/{filename}", serve_image)
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    
    # Build public URLs
    base_url = config.PUBLIC_SERVER_URL.rstrip("/")
    urls = [f"{base_url}/images/slide_{i + 1}.png" for i in range(len(image_paths))]
    
    logger.info(f"Image server started on port {port}, serving {len(urls)} images")
    return runner, urls

"""
Image Generator — Unsplash + Picsum for background images.

Uses free APIs (no key required):
- Primary: Unsplash Source API (keyword-based photos)
- Fallback: Lorem Picsum (random beautiful photos)
"""

import asyncio
import logging
from urllib.parse import quote

import aiohttp

import config
from text_processor import translate_for_image_prompt

logger = logging.getLogger(__name__)

# Canvas size
IMG_W, IMG_H = config.CANVAS_SIZE  # 1080 x 1350


async def _fetch_image(session: aiohttp.ClientSession, url: str, timeout: int = 30) -> bytes | None:
    """Fetch image bytes from URL, return None on failure."""
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout), allow_redirects=True) as resp:
            if resp.status == 200:
                content_type = resp.headers.get("Content-Type", "")
                if "image" in content_type or len(await resp.read()) > 5000:
                    # Re-read (aiohttp caches)
                    return await resp.read()
            logger.warning(f"Image fetch failed ({resp.status}): {url[:80]}")
            return None
    except Exception as e:
        logger.warning(f"Image fetch error: {e}")
        return None


async def generate_background(
    text_context: str,
    slide_index: int,
    session: aiohttp.ClientSession = None,
) -> bytes | None:
    """
    Generate/fetch a background image for a slide.
    
    Strategy:
    1. Translate text to English keywords
    2. Try Unsplash Source API with those keywords
    3. Fallback to Lorem Picsum
    """
    # Get English prompt from the text
    try:
        prompt = await translate_for_image_prompt(text_context)
    except Exception as e:
        logger.warning(f"Failed to generate prompt from text: {e}")
        prompt = "A beautiful aesthetic abstract nature background, soft light, blurred"
    
    logger.info(f"Generating background for slide {slide_index + 1} with prompt: '{prompt[:100]}...'")
    
    close_session = False
    if session is None:
        session = aiohttp.ClientSession()
        close_session = True
    
    image_data = None
    
    try:
        # Strategy 1: Hugging Face Inference API (FLUX.1-schnell)
        if config.HF_API_KEY and config.HF_API_KEY != "your_huggingface_api_key_here":
            try:
                url = "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell"
                headers = {
                    "Authorization": f"Bearer {config.HF_API_KEY}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "inputs": prompt,
                }
                
                max_retries = 3
                for attempt in range(max_retries):
                    logger.info(f"Slide {slide_index + 1}: HF Request (attempt {attempt + 1}/{max_retries})...")
                    async with session.post(
                        url,
                        headers=headers,
                        json=payload,
                        timeout=aiohttp.ClientTimeout(total=45)
                    ) as resp:
                        if resp.status == 200:
                            image_data = await resp.read()
                            if image_data and len(image_data) > 10000:
                                logger.info(f"Slide {slide_index + 1}: HF OK ({len(image_data) / 1024:.0f} KB)")
                                return image_data
                        elif resp.status == 503:
                            try:
                                error_data = await resp.json()
                                estimated_time = error_data.get("estimated_time", 10.0)
                            except Exception:
                                estimated_time = 10.0
                            wait_sec = min(estimated_time, 15.0)
                            logger.warning(f"Slide {slide_index + 1}: HF Model loading (503). Waiting {wait_sec}s...")
                            await asyncio.sleep(wait_sec)
                        else:
                            resp_text = await resp.text()
                            logger.warning(f"Slide {slide_index + 1}: HF Generation failed ({resp.status}): {resp_text[:150]}")
                            if attempt < max_retries - 1:
                                await asyncio.sleep(3.0)
            except Exception as e:
                logger.warning(f"Slide {slide_index + 1}: HF Generation error: {e}")
        else:
            logger.warning("HF_API_KEY not configured in .env. Falling back to Picsum.")
        
        # Strategy 2: Picsum (random beautiful photo)
        seed = slide_index * 42 + hash(prompt) % 1000
        picsum_url = f"https://picsum.photos/seed/{seed}/{IMG_W}/{IMG_H}"
        image_data = await _fetch_image(session, picsum_url, timeout=20)
        
        if image_data and len(image_data) > 10000:
            logger.info(f"Slide {slide_index + 1}: Picsum OK ({len(image_data) / 1024:.0f} KB)")
            return image_data
        
        # Strategy 3: Picsum without seed
        picsum_url2 = f"https://picsum.photos/{IMG_W}/{IMG_H}"
        image_data = await _fetch_image(session, picsum_url2, timeout=15)
        
        if image_data and len(image_data) > 5000:
            logger.info(f"Slide {slide_index + 1}: Picsum random OK")
            return image_data
        
        logger.warning(f"Slide {slide_index + 1}: All image sources failed, using fallback")
        return None
        
    finally:
        if close_session:
            await session.close()


async def generate_backgrounds_batch(blocks: list[str]) -> list[bytes | None]:
    """
    Fetch background images for all slides.
    Uses sequential requests to avoid rate limiting.
    """
    logger.info(f"Fetching {len(blocks)} background images...")
    
    backgrounds = []
    async with aiohttp.ClientSession() as session:
        for i, block in enumerate(blocks):
            try:
                bg = await generate_background(block, i, session)
                backgrounds.append(bg)
            except Exception as e:
                logger.error(f"Failed background for slide {i + 1}: {e}")
                backgrounds.append(None)
            
            # Small delay between requests to be polite
            if i < len(blocks) - 1:
                await asyncio.sleep(0.5)
    
    ok_count = sum(1 for b in backgrounds if b is not None)
    logger.info(f"Backgrounds: {ok_count}/{len(blocks)} fetched successfully")
    return backgrounds

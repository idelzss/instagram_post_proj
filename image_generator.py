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
    # Get English keywords from the text
    try:
        keywords = await translate_for_image_prompt(text_context)
        # Clean up — take first 3 words max for search
        keywords = " ".join(keywords.split()[:3])
    except Exception:
        keywords = "nature abstract"
    
    logger.info(f"Fetching background for slide {slide_index + 1}: keywords='{keywords}'")
    
    close_session = False
    if session is None:
        session = aiohttp.ClientSession()
        close_session = True
    
    image_data = None
    
    try:
        # Strategy 1: Unsplash Source API (keyword search)
        encoded_kw = quote(keywords)
        unsplash_url = f"https://source.unsplash.com/{IMG_W}x{IMG_H}/?{encoded_kw}"
        image_data = await _fetch_image(session, unsplash_url, timeout=20)
        
        if image_data and len(image_data) > 10000:
            logger.info(f"Slide {slide_index + 1}: Unsplash OK ({len(image_data) / 1024:.0f} KB)")
            return image_data
        
        # Strategy 2: Picsum (random beautiful photo)
        seed = slide_index * 42 + hash(keywords) % 1000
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

"""
Slide Composer — Pillow-based carousel slide composition engine.

Features:
- Blurred background images for depth
- Semi-transparent GREY text backgrounds
- Dynamic text positioning (not strictly centered)
- Product photo integration (hero shot + corner placement)
- Montserrat Bold typography
"""

import io
import logging
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance

import config

logger = logging.getLogger(__name__)

# ─── Color Palette ─────────────────────────────────────────────
WHITE = (255, 255, 255)
LIGHT_GREY = (230, 230, 230)
BLACK = (0, 0, 0)

TEXT_BG_GREY = (40, 40, 48, 185)        # Dark grey, ~73% opacity
TEXT_BG_TITLE = (30, 30, 38, 200)       # Slightly darker for title
DARK_OVERLAY = (0, 0, 0, 80)
SWIPE_COLOR = (255, 255, 255, 140)
SLIDE_NUM_COLOR = (255, 255, 255, 100)
ACCENT_LINE_COLOR = (200, 80, 80, 200)

# ─── Layout Constants ──────────────────────────────────────────
CANVAS_W, CANVAS_H = config.CANVAS_SIZE  # 1080 x 1350
SAFE_MARGIN_SIDE = 70
TEXT_PADDING_H = 40
TEXT_PADDING_V = 35
ROUNDED_RADIUS = 24
BLUR_RADIUS = 18

# Dynamic Y-axis offsets
POSITION_VARIANTS = [-120, -60, 0, 60, -90, 30, -40, 80]

# Product photo max dimensions (keeps aspect ratio)
PRODUCT_HERO_MAX = (500, 550)       # Large on title slide
PRODUCT_CORNER_MAX = (220, 250)     # On content slides
PRODUCT_CORNER_MARGIN = 50
PRODUCT_RADIUS = 28                 # Rounded corner radius


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(str(config.DEFAULT_FONT_PATH), size)
    except (OSError, IOError):
        logger.warning("Font not found, using default")
        return ImageFont.load_default()


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines = []
    current_line = ""
    for word in words:
        test_line = f"{current_line} {word}".strip()
        bbox = font.getbbox(test_line)
        if (bbox[2] - bbox[0]) <= max_width:
            current_line = test_line
        else:
            if current_line:
                lines.append(current_line)
            current_line = word
    if current_line:
        lines.append(current_line)
    return lines if lines else [text]


def _draw_rounded_rect(draw, xy, fill, radius=ROUNDED_RADIUS):
    draw.rounded_rectangle(xy, radius=radius, fill=fill)


def _prepare_background(background_bytes: bytes | None, blur: bool = True) -> Image.Image:
    if background_bytes:
        try:
            bg = Image.open(io.BytesIO(background_bytes)).convert("RGBA")
            bg = bg.resize((CANVAS_W, CANVAS_H), Image.LANCZOS)
        except Exception as e:
            logger.warning(f"Failed to load background: {e}")
            bg = _create_fallback_background()
    else:
        bg = _create_fallback_background()
    
    if blur:
        bg_rgb = bg.convert("RGB")
        bg_blurred = bg_rgb.filter(ImageFilter.GaussianBlur(radius=BLUR_RADIUS))
        enhancer = ImageEnhance.Brightness(bg_blurred)
        bg = enhancer.enhance(0.55).convert("RGBA")
    
    overlay = Image.new("RGBA", bg.size, DARK_OVERLAY)
    return Image.alpha_composite(bg, overlay)


def _create_fallback_background() -> Image.Image:
    img = Image.new("RGBA", (CANVAS_W, CANVAS_H), (28, 28, 36, 255))
    draw = ImageDraw.Draw(img)
    for y in range(CANVAS_H):
        r = int(28 + 15 * (y / CANVAS_H))
        g = int(28 + 10 * (y / CANVAS_H))
        b = int(36 + 20 * (y / CANVAS_H))
        draw.line([(0, y), (CANVAS_W, y)], fill=(r, g, b, 255))
    return img


def _draw_accent_line(draw, x, y, height):
    draw.rounded_rectangle((x, y, x + 4, y + height), radius=2, fill=ACCENT_LINE_COLOR)


def _draw_swipe_indicator(draw, canvas_w, canvas_h):
    """Draw swipe indicator at bottom-right."""
    small_font = _load_font(14)
    label = "ГОРТАЙ"
    label_bbox = small_font.getbbox(label)
    label_w = label_bbox[2] - label_bbox[0]
    
    # Position: bottom-right area
    text_x = canvas_w - label_w - 50
    text_y = canvas_h - 55
    draw.text((text_x, text_y), label, font=small_font, fill=SWIPE_COLOR)
    
    # Arrow chevron › after text
    ax = text_x + label_w + 12
    ay = text_y + 7
    s = 8
    draw.line([(ax, ay - s), (ax + s, ay), (ax, ay + s)], fill=SWIPE_COLOR, width=2)


def _draw_slide_number(draw, slide_num, total, canvas_w, canvas_h):
    num_font = _load_font(15)
    text = f"{slide_num}/{total}"
    bbox = num_font.getbbox(text)
    x = (canvas_w - (bbox[2] - bbox[0])) // 2
    draw.text((x, canvas_h - 42), text, font=num_font, fill=SLIDE_NUM_COLOR)


def _prepare_product_photo(photo_bytes: bytes, max_size: tuple[int, int]) -> Image.Image:
    """
    Load product photo, resize keeping aspect ratio (full view),
    and apply rounded corners.
    """
    img = Image.open(io.BytesIO(photo_bytes)).convert("RGBA")
    
    # Resize keeping aspect ratio to fit within max_size
    img.thumbnail(max_size, Image.LANCZOS)
    w, h = img.size
    
    # Apply rounded corners
    mask = Image.new("L", (w, h), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle((0, 0, w, h), radius=PRODUCT_RADIUS, fill=255)
    img.putalpha(mask)
    
    return img


def _add_product_hero(canvas: Image.Image, product_bytes: bytes) -> Image.Image:
    """
    Add product photo as a 'hero shot' on the title slide.
    Full view, centered, with soft shadow.
    """
    product = _prepare_product_photo(product_bytes, PRODUCT_HERO_MAX)
    pw, ph = product.size
    
    # Create shadow slightly larger
    shadow = Image.new("RGBA", (pw + 20, ph + 20), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (10, 10, pw + 10, ph + 10),
        radius=PRODUCT_RADIUS + 2, fill=(0, 0, 0, 55)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
    
    # Position: centered, lower area of canvas
    x = (CANVAS_W - pw) // 2
    y = CANVAS_H - ph - 130
    
    canvas.paste(shadow, (x - 10, y - 10), shadow)
    canvas.paste(product, (x, y), product)
    
    return canvas


def _add_product_corner(canvas: Image.Image, product_bytes: bytes) -> Image.Image:
    """
    Add product photo on content slides.
    Bottom-right, full view with rounded corners and shadow.
    """
    product = _prepare_product_photo(product_bytes, PRODUCT_CORNER_MAX)
    pw, ph = product.size
    
    # Small shadow
    shadow = Image.new("RGBA", (pw + 12, ph + 12), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (6, 6, pw + 6, ph + 6),
        radius=PRODUCT_RADIUS, fill=(0, 0, 0, 45)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6))
    
    # Position: bottom-right corner
    x = CANVAS_W - pw - PRODUCT_CORNER_MARGIN
    y = CANVAS_H - ph - 85
    
    canvas.paste(shadow, (x - 6, y - 6), shadow)
    canvas.paste(product, (x, y), product)
    
    return canvas


# ─── Title Slide ───────────────────────────────────────────────

def compose_title_slide(
    title: str,
    background: bytes | None,
    product_photo: bytes | None = None,
) -> Image.Image:
    canvas = _prepare_background(background, blur=True)
    draw = ImageDraw.Draw(canvas)
    
    title_font = _load_font(58)
    max_text_width = CANVAS_W - (SAFE_MARGIN_SIDE * 2) - (TEXT_PADDING_H * 2) - 20
    lines = _wrap_text(title.upper(), title_font, max_text_width)
    
    line_height = title_font.getbbox("Щ")[3] - title_font.getbbox("Щ")[1]
    line_spacing = 16
    total_text_height = len(lines) * line_height + (len(lines) - 1) * line_spacing
    
    # If product photo exists, push text up higher
    if product_photo:
        block_y = 160  # Fixed upper position when product is shown
    else:
        block_y = (CANVAS_H - total_text_height) // 2 - 80
    
    # Grey text background
    bg_x1 = SAFE_MARGIN_SIDE
    bg_y1 = block_y - TEXT_PADDING_V
    bg_x2 = CANVAS_W - SAFE_MARGIN_SIDE
    bg_y2 = block_y + total_text_height + TEXT_PADDING_V
    
    _draw_rounded_rect(draw, (bg_x1, bg_y1, bg_x2, bg_y2), fill=TEXT_BG_TITLE, radius=ROUNDED_RADIUS)
    _draw_accent_line(draw, bg_x1 + 12, bg_y1 + 16, bg_y2 - bg_y1 - 32)
    
    # Render text
    text_x = bg_x1 + TEXT_PADDING_H + 14
    current_y = block_y
    for line in lines:
        draw.text((text_x, current_y), line, font=title_font, fill=WHITE)
        current_y += line_height + line_spacing
    
    # Add product hero shot if available
    if product_photo:
        canvas = _add_product_hero(canvas, product_photo)
        draw = ImageDraw.Draw(canvas)  # Refresh draw after paste
    
    _draw_swipe_indicator(draw, CANVAS_W, CANVAS_H)
    
    return canvas


# ─── Content Slide ─────────────────────────────────────────────

def compose_content_slide(
    text: str,
    background: bytes | None,
    slide_num: int,
    total: int,
    product_photo: bytes | None = None,
) -> Image.Image:
    canvas = _prepare_background(background, blur=True)
    draw = ImageDraw.Draw(canvas)
    
    content_font = _load_font(42)
    max_text_width = CANVAS_W - (SAFE_MARGIN_SIDE * 2) - (TEXT_PADDING_H * 2)
    lines = _wrap_text(text, content_font, max_text_width)
    
    line_height = content_font.getbbox("Щ")[3] - content_font.getbbox("Щ")[1]
    line_spacing = 14
    total_text_height = len(lines) * line_height + (len(lines) - 1) * line_spacing
    
    # Dynamic Y position
    y_offset = POSITION_VARIANTS[(slide_num - 1) % len(POSITION_VARIANTS)]
    block_y = (CANVAS_H - total_text_height) // 2 + y_offset
    
    # Clamp to safe zone
    block_y = max(120, min(block_y, CANVAS_H - total_text_height - TEXT_PADDING_V * 2 - 80))
    
    # If product photo, shift text up to make room for corner photo
    if product_photo:
        block_y = min(block_y, CANVAS_H - total_text_height - 350)
        block_y = max(120, block_y)
    
    # Grey text background
    bg_x1 = SAFE_MARGIN_SIDE
    bg_y1 = block_y - TEXT_PADDING_V
    bg_x2 = CANVAS_W - SAFE_MARGIN_SIDE
    bg_y2 = block_y + total_text_height + TEXT_PADDING_V
    
    _draw_rounded_rect(draw, (bg_x1, bg_y1, bg_x2, bg_y2), fill=TEXT_BG_GREY, radius=ROUNDED_RADIUS)
    _draw_accent_line(draw, bg_x1 + 12, bg_y1 + 14, bg_y2 - bg_y1 - 28)
    
    # Render text
    text_x = bg_x1 + TEXT_PADDING_H + 10
    current_y = block_y
    for line in lines:
        draw.text((text_x, current_y), line, font=content_font, fill=LIGHT_GREY)
        current_y += line_height + line_spacing
    
    # Add product corner photo if available
    if product_photo:
        canvas = _add_product_corner(canvas, product_photo)
        draw = ImageDraw.Draw(canvas)
    
    _draw_slide_number(draw, slide_num, total, CANVAS_W, CANVAS_H)
    
    if slide_num < total:
        _draw_swipe_indicator(draw, CANVAS_W, CANVAS_H)
    
    return canvas


# ─── Compose All ───────────────────────────────────────────────

def compose_all_slides(
    title: str,
    blocks: list[str],
    backgrounds: list[bytes | None],
    product_photo: bytes | None = None,
) -> list[Path]:
    total = len(blocks)
    output_paths = []
    
    # Clean output directory
    for old_file in config.OUTPUT_DIR.glob("slide_*.png"):
        old_file.unlink()
    
    logger.info(f"Composing {total} slides (product_photo={'Yes' if product_photo else 'No'})...")
    
    for i, (block, bg) in enumerate(zip(blocks, backgrounds)):
        if i == 0:
            slide = compose_title_slide(title, bg, product_photo)
        else:
            slide = compose_content_slide(block, bg, i + 1, total, product_photo)
        
        output_path = config.OUTPUT_DIR / f"slide_{i + 1:02d}.png"
        slide_rgb = slide.convert("RGB")
        slide_rgb.save(str(output_path), "PNG", quality=95)
        output_paths.append(output_path)
        
        logger.info(f"Slide {i + 1}/{total} saved: {output_path.name}")
    
    logger.info(f"All {total} slides composed and saved")
    return output_paths

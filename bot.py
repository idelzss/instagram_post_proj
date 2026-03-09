"""
Instagram Carousel Bot — Main Telegram bot entry point.

Uses aiogram 3.x with FSM (Finite State Machine) for conversation flow:
1. User sends text → PROCESSING
2. Bot processes text, generates images → sends preview → REVIEW
3. User approves/rejects/regenerates → DESCRIPTION_CHOICE or IDLE
4. User chooses AI/custom description → PUBLISH_CONFIRM
5. User publishes → Instagram post
"""

import asyncio
import logging
import sys
import re
from datetime import datetime
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InputMediaPhoto,
    Message,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import config
from text_processor import process_text, generate_description
from image_generator import generate_backgrounds_batch
from slide_composer import compose_all_slides
from instagram_publisher import (
    create_carousel_post,
    start_image_server,
    InstagramPublishError,
)
from dashboard import dashboard, start_dashboard

# ─── Logging ───────────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(name)-20s | %(levelname)-7s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

def format_error_msg(e: Exception) -> str:
    """Parses exceptions (especially Gemini 429 errors) into user-friendly messages."""
    error_text = str(e)
    # Check for Gemini 429 limit error with seconds
    if "429" in error_text and "retry in" in error_text.lower():
        match = re.search(r"retry in (\d+(?:\.\d+)?)s", error_text, re.IGNORECASE)
        if match:
            seconds = int(float(match.group(1)))
            return f"⏳ <b>Ліміт запитів!</b>\nЗачекайте <b>{seconds} сек.</b> і спробуйте знову."
    return f"❌ <b>Помилка:</b>\n<code>{error_text[:300]}</code>"

# ─── Bot & Dispatcher ─────────────────────────────────────────
bot = Bot(
    token=config.TELEGRAM_BOT_TOKEN, 
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()
router = Router()
dp.include_router(router)


# ─── FSM States ────────────────────────────────────────────────
class BotStates(StatesGroup):
    idle = State()
    awaiting_photo = State()     # Asking if user has product photo
    receiving_photo = State()    # Waiting for user to send photo
    choosing_count = State()     # Choosing number of slides
    processing = State()
    review = State()
    description_choice = State()
    awaiting_description = State()
    publish_confirm = State()
    publishing = State()


# ─── Callback data constants ──────────────────────────────────
CB_APPROVE = "approve"
CB_REJECT = "reject"
CB_REGENERATE = "regenerate"
CB_REGEN_PHOTO = "regen_photo"
CB_REGEN_NO_PHOTO = "regen_nophoto"
CB_DESC_AI = "desc_ai"
CB_DESC_CUSTOM = "desc_custom"
CB_PUBLISH = "publish"
CB_EDIT_DESC = "edit_desc"
CB_CANCEL = "cancel"
CB_HAS_PHOTO = "has_photo"
CB_NO_PHOTO = "no_photo"
CB_COUNT_AI = "count_ai"
# CB_COUNT_1..CB_COUNT_8 generated dynamically


# ─── Keyboards ─────────────────────────────────────────────────
def get_review_keyboard() -> types.InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Затвердити", callback_data=CB_APPROVE)
    builder.button(text="🔄 Перегенерувати", callback_data=CB_REGENERATE)
    builder.button(text="📸 Переген. з фото", callback_data=CB_REGEN_PHOTO)
    builder.button(text="🖼️ Переген. без фото", callback_data=CB_REGEN_NO_PHOTO)
    builder.button(text="❌ Скасувати", callback_data=CB_REJECT)
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def get_description_keyboard() -> types.InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🤖 AI опис", callback_data=CB_DESC_AI)
    builder.button(text="✍️ Свій опис", callback_data=CB_DESC_CUSTOM)
    builder.button(text="❌ Скасувати", callback_data=CB_CANCEL)
    builder.adjust(2, 1)
    return builder.as_markup()


def get_publish_keyboard() -> types.InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🚀 Опублікувати", callback_data=CB_PUBLISH)
    builder.button(text="✏️ Змінити опис", callback_data=CB_EDIT_DESC)
    builder.button(text="❌ Скасувати", callback_data=CB_CANCEL)
    builder.adjust(2, 1)
    return builder.as_markup()


# ─── /start ────────────────────────────────────────────────────
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.set_state(BotStates.idle)
    await message.answer(
        "👋 <b>Вітаю!</b> Я — бот для створення Instagram каруселей.\n\n"
        "📝 Надішліть мені текст, і я:\n"
        "1. Обробю його через AI (виправлю граматику, зроблю вірусним)\n"
        "2. Розіб'ю на 5-8 слайдів\n"
        "3. Згенерую фонові зображення\n"
        "4. Створю готову карусель для Instagram\n\n"
        "Просто надішліть текст, щоб почати! 🚀"
    )


# ─── /help ─────────────────────────────────────────────────────
@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "📖 <b>Команди:</b>\n"
        "/start — Почати роботу\n"
        "/help — Показати довідку\n"
        "/cancel — Скасувати поточну операцію\n\n"
        "📝 <b>Як користуватися:</b>\n"
        "1. Надішліть будь-який текст\n"
        "2. Дочекайтеся генерації слайдів\n"
        "3. Перегляньте та затвердіть або перегенеруйте\n"
        "4. Оберіть тип опису (AI або свій)\n"
        "5. Опублікуйте в Instagram! 🎉"
    )
    

# ─── /cancel ───────────────────────────────────────────────────
@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is None or current_state == BotStates.idle:
        await message.answer("🤷 Немає активної операції для скасування.")
        return
    
    await state.clear()
    await state.set_state(BotStates.idle)
    await message.answer("🚫 Операцію скасовано. Надішліть новий текст, щоб почати знову.")


# ─── Text input (main entry point) ────────────────────────────
@router.message(BotStates.idle, F.text)
@router.message(F.text & ~F.text.startswith("/"))
async def handle_text_input(message: Message, state: FSMContext):
    current_state = await state.get_state()
    
    # If already processing, ignore
    if current_state == BotStates.processing:
        await message.answer("⏳ Я ще обробляю попередній запит. Зачекайте, будь ласка.")
        return
    
    # If in another state, ask to cancel first
    if current_state and current_state not in (BotStates.idle, None, BotStates.awaiting_description):
        await message.answer(
            "⚠️ У вас є незавершена операція. "
            "Використайте /cancel, щоб скасувати її."
        )
        return
    
    # Handle custom description input
    if current_state == BotStates.awaiting_description:
        return await handle_custom_description(message, state)
    
    raw_text = message.text
    if len(raw_text) < 20:
        await message.answer("⚠️ Текст занадто короткий. Надішліть щонайменше 20 символів.")
        return
    
    await state.update_data(raw_text=raw_text, product_photo=None)
    
    # Ask about product photo
    photo_kb = InlineKeyboardBuilder()
    photo_kb.button(text="📸 Так, є фото", callback_data=CB_HAS_PHOTO)
    photo_kb.button(text="❌ Ні, без фото", callback_data=CB_NO_PHOTO)
    photo_kb.adjust(2)
    
    await message.answer(
        "📸 <b>Чи є у вас фото товару/продукту?</b>\n\n"
        "Якщо так — фото буде елегантно інтегроване в слайди.\n"
        "Якщо ні — бот згенерує красиві фони автоматично.",
        reply_markup=photo_kb.as_markup(),
    )
    await state.set_state(BotStates.awaiting_photo)
    
# ─── Photo flow callbacks ─────────────────────────────────────
@router.callback_query(BotStates.awaiting_photo, F.data == CB_NO_PHOTO)
async def cb_no_photo(callback: CallbackQuery, state: FSMContext):
    await callback.answer("👍 Без фото")
    await callback.message.edit_text("👍 Добре, без фото товару.")
    await _show_count_picker(callback.message, state)


@router.callback_query(BotStates.awaiting_photo, F.data == CB_HAS_PHOTO)
async def cb_has_photo(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.edit_text(
        "📸 <b>Надішліть фото товару</b>\n\n"
        "Надішліть одне фото (не файлом, а як зображення).\n"
        "Воно буде елегантно інтегроване у ваші слайди."
    )
    await state.set_state(BotStates.receiving_photo)


@router.message(BotStates.receiving_photo, F.photo)
async def handle_product_photo(message: Message, state: FSMContext):
    """Receive product photo and proceed to pipeline."""
    # Download the largest photo version
    photo = message.photo[-1]  # Largest size
    file = await bot.get_file(photo.file_id)
    photo_bytes = await bot.download_file(file.file_path)
    product_photo = photo_bytes.read()
    
    await state.update_data(product_photo=product_photo)
    await message.answer("✅ Фото отримано!")
    await _show_count_picker(message, state)


@router.message(BotStates.receiving_photo)
async def handle_not_photo(message: Message):
    await message.answer("⚠️ Будь ласка, надішліть саме <b>фото</b> (не файл і не текст).")

async def _show_count_picker(message: Message, state: FSMContext):
    """Show slide count picker."""
    kb = InlineKeyboardBuilder()
    for n in range(1, 9):
        kb.button(text=str(n), callback_data=f"count_{n}")
    kb.button(text="🤖 AI вирішить", callback_data=CB_COUNT_AI)
    kb.adjust(4, 4, 1)  # 2 rows of 4 + AI button
    
    await message.answer(
        "📊 <b>Скільки слайдів створити?</b>\n\n"
        "Оберіть кількість від 1 до 8, або дозвольте AI обрати оптимальну.",
        reply_markup=kb.as_markup(),
    )
    await state.set_state(BotStates.choosing_count)


@router.callback_query(BotStates.choosing_count, F.data == CB_COUNT_AI)
async def cb_count_ai(callback: CallbackQuery, state: FSMContext):
    await callback.answer("🤖 AI вирішить")
    await callback.message.edit_text("🤖 AI сам обере кількість слайдів.")
    await state.update_data(num_blocks=0)  # 0 = let AI decide
    await state.set_state(BotStates.processing)
    data = await state.get_data()
    await _run_pipeline(
        callback.message, state, data["raw_text"],
        product_photo=data.get("product_photo"),
        num_blocks=0,
    )


@router.callback_query(BotStates.choosing_count, F.data.startswith("count_"))
async def cb_count_number(callback: CallbackQuery, state: FSMContext):
    num = int(callback.data.split("_")[1])
    await callback.answer(f"✅ {num} слайдів")
    await callback.message.edit_text(f"📊 Створюю {num} слайдів...")
    await state.update_data(num_blocks=num)
    await state.set_state(BotStates.processing)
    data = await state.get_data()
    await _run_pipeline(
        callback.message, state, data["raw_text"],
        product_photo=data.get("product_photo"),
        num_blocks=num,
    )


# ─── Main processing pipeline ─────────────────────────────────
async def _run_pipeline(message: Message, state: FSMContext, raw_text: str, product_photo: bytes | None = None, num_blocks: int = 0):
    """Execute the full processing pipeline."""
    # Dashboard: reset pipeline & update stats
    dashboard.reset_pipeline()
    dashboard.update_stats(total_requests=dashboard.stats["total_requests"] + 1)
    dashboard.last_request = {
        "text": raw_text[:500],
        "title": "",
        "blocks_count": 0,
        "timestamp": datetime.now().strftime("%H:%M:%S"),
    }
    await dashboard.broadcast({"type": "request", "data": dashboard.last_request})
    
    status_msg = await message.answer(
        "⏳ <b>Обробляю текст...</b>\n\n"
        "🔄 Крок 1/3: Обробка тексту через AI..."
    )
    
    try:
        # Step 1: Process text
        dashboard.update_stage("text_processing", "processing", "Обробка через AI...", 30)
        processed = await process_text(raw_text, num_blocks=num_blocks)
        title = processed["title"]
        blocks = processed["blocks"]
        hashtags = processed.get("hashtags", [])
        dashboard.update_stage("text_processing", "done", f"{len(blocks)} блоків", 100)
        
        dashboard.last_request["title"] = title[:100]
        dashboard.last_request["blocks_count"] = len(blocks)
        await dashboard.broadcast({"type": "request", "data": dashboard.last_request})
        
        await status_msg.edit_text(
            "⏳ <b>Обробляю текст...</b>\n\n"
            f"✅ Крок 1/3: Текст оброблено ({len(blocks)} блоків)\n"
            "🔄 Крок 2/3: Завантаження фонових зображень..."
        )
        
        # Step 2: Get background images
        dashboard.update_stage("image_generation", "processing", f"Завантаження {len(blocks)} фонів...", 30)
        backgrounds = await generate_backgrounds_batch(blocks)
        dashboard.update_stage("image_generation", "done", f"{len(blocks)} фонів", 100)
        
        await status_msg.edit_text(
            "⏳ <b>Обробляю текст...</b>\n\n"
            f"✅ Крок 1/3: Текст оброблено ({len(blocks)} блоків)\n"
            "✅ Крок 2/3: Фони завантажено\n"
            "🔄 Крок 3/3: Композиція слайдів..."
        )
        
        # Step 3: Compose slides (with product photo if available)
        dashboard.update_stage("slide_composition", "processing", "Композиція слайдів...", 50)
        slide_paths = compose_all_slides(title, blocks, backgrounds, product_photo=product_photo)
        dashboard.update_stage("slide_composition", "done", f"{len(slide_paths)} слайдів", 100)
        dashboard.update_stats(
            total_slides_generated=dashboard.stats["total_slides_generated"] + len(slide_paths)
        )
        
        await status_msg.edit_text(
            "✅ <b>Готово!</b>\n\n"
            f"📊 Створено {len(slide_paths)} слайдів\n"
            "📤 Надсилаю превью..."
        )
        
        # Store data for later use
        await state.update_data(
            title=title,
            blocks=blocks,
            hashtags=hashtags,
            slide_paths=[str(p) for p in slide_paths],
        )
        
        # Send slides as media group
        media_group = []
        for i, path in enumerate(slide_paths):
            with open(path, "rb") as f:
                photo_data = f.read()
            
            caption = f"Слайд {i + 1}/{len(slide_paths)}"
            if i == 0:
                caption = f"🎯 Заголовок: {title[:100]}"
            
            media_group.append(
                InputMediaPhoto(
                    media=BufferedInputFile(photo_data, filename=f"slide_{i+1}.png"),
                    caption=caption,
                )
            )
        
        await message.answer_media_group(media=media_group)
        
        # Send review buttons
        dashboard.update_stage("review", "processing", "Очікування рішення...", 50)
        await message.answer(
            "👆 Ось ваша карусель!\n\n"
            "Що робимо далі?",
            reply_markup=get_review_keyboard(),
        )
        
        await state.set_state(BotStates.review)
        
    except Exception as e:
        logger.error(f"Error processing text: {e}", exc_info=True)
        dashboard.update_stats(total_errors=dashboard.stats["total_errors"] + 1)
        dashboard.pipeline["status"] = "error"
        msg = format_error_msg(e)
        await status_msg.edit_text(
            f"{msg}\n\nСпробуйте ще раз або використайте /cancel."
        )
        await state.set_state(BotStates.idle)



# ─── Review callbacks ─────────────────────────────────────────
@router.callback_query(BotStates.review, F.data == CB_APPROVE)
async def cb_approve(callback: CallbackQuery, state: FSMContext):
    await callback.answer("✅ Затверджено!")
    dashboard.update_stage("review", "done", "Затверджено", 100)
    await callback.message.edit_text(
        "✅ Карусель затверджена!\n\n"
        "Як ви хочете додати опис до посту?",
        reply_markup=get_description_keyboard(),
    )
    await state.set_state(BotStates.description_choice)


@router.callback_query(BotStates.review, F.data == CB_REGENERATE)
async def cb_regenerate(callback: CallbackQuery, state: FSMContext):
    await callback.answer("🔄 Перегенерація...")
    data = await state.get_data()
    raw_text = data.get("raw_text", "")
    
    await callback.message.edit_text("🔄 <b>Перегенерація слайдів...</b>")
    await state.set_state(BotStates.processing)
    
    try:
        # Re-process
        product_photo = data.get("product_photo", None)
        num_blocks = data.get("num_blocks", 0)
        processed = await process_text(raw_text, num_blocks=num_blocks)
        backgrounds = await generate_backgrounds_batch(processed["blocks"])
        slide_paths = compose_all_slides(
            processed["title"], processed["blocks"], backgrounds,
            product_photo=product_photo
        )
        
        await state.update_data(
            title=processed["title"],
            blocks=processed["blocks"],
            hashtags=processed.get("hashtags", []),
            slide_paths=[str(p) for p in slide_paths],
        )
        
        # Send new preview
        media_group = []
        for i, path in enumerate(slide_paths):
            with open(path, "rb") as f:
                photo_data = f.read()
            caption = f"Слайд {i + 1}/{len(slide_paths)}"
            if i == 0:
                caption = f"🎯 Заголовок: {processed['title'][:100]}"
            media_group.append(
                InputMediaPhoto(
                    media=BufferedInputFile(photo_data, filename=f"slide_{i+1}.png"),
                    caption=caption,
                )
            )
        
        await callback.message.answer_media_group(media=media_group)
        await callback.message.answer(
            "👆 Нова версія каруселі!\n\nЩо робимо далі?",
            reply_markup=get_review_keyboard(),
        )
        await state.set_state(BotStates.review)
        
    except Exception as e:
        logger.error(f"Regeneration error: {e}", exc_info=True)
        msg = format_error_msg(e)
        await callback.message.answer(msg)
        await state.set_state(BotStates.idle)


@router.callback_query(BotStates.review, F.data == CB_REGEN_PHOTO)
async def cb_regen_photo(callback: CallbackQuery, state: FSMContext):
    """Ask user to send a new product photo, then regenerate."""
    await callback.answer()
    await callback.message.edit_text(
        "📸 <b>Надішліть нове фото товару</b>\n\n"
        "Після отримання фото я перегенерую слайди з ним."
    )
    await state.set_state(BotStates.receiving_photo)


@router.callback_query(BotStates.review, F.data == CB_REGEN_NO_PHOTO)
async def cb_regen_no_photo(callback: CallbackQuery, state: FSMContext):
    """Regenerate slides without any product photo."""
    await callback.answer("🖼️ Без фото")
    await callback.message.edit_text("🔄 <b>Перегенерація без фото товару...</b>")
    data = await state.get_data()
    await state.update_data(product_photo=None)  # Clear product photo
    await state.set_state(BotStates.processing)
    
    raw_text = data.get("raw_text", "")
    num_blocks = data.get("num_blocks", 0)
    
    try:
        processed = await process_text(raw_text, num_blocks=num_blocks)
        backgrounds = await generate_backgrounds_batch(processed["blocks"])
        slide_paths = compose_all_slides(
            processed["title"], processed["blocks"], backgrounds,
            product_photo=None
        )
        
        await state.update_data(
            title=processed["title"],
            blocks=processed["blocks"],
            hashtags=processed.get("hashtags", []),
            slide_paths=[str(p) for p in slide_paths],
        )
        
        media_group = []
        for i, path in enumerate(slide_paths):
            with open(path, "rb") as f:
                photo_data = f.read()
            caption = f"Слайд {i + 1}/{len(slide_paths)}"
            if i == 0:
                caption = f"🎯 Заголовок: {processed['title'][:100]}"
            media_group.append(
                InputMediaPhoto(
                    media=BufferedInputFile(photo_data, filename=f"slide_{i+1}.png"),
                    caption=caption,
                )
            )
        
        await callback.message.answer_media_group(media=media_group)
        await callback.message.answer(
            "👆 Нова версія (без фото товару)!\n\nЩо робимо далі?",
            reply_markup=get_review_keyboard(),
        )
        await state.set_state(BotStates.review)
        
    except Exception as e:
        logger.error(f"Regen no-photo error: {e}", exc_info=True)
        await callback.message.answer(format_error_msg(e))
        await state.set_state(BotStates.idle)


@router.callback_query(BotStates.review, F.data == CB_REJECT)
async def cb_reject(callback: CallbackQuery, state: FSMContext):
    await callback.answer("❌ Скасовано")
    await state.clear()
    await state.set_state(BotStates.idle)
    await callback.message.edit_text(
        "❌ Карусель скасована.\n\n"
        "Надішліть новий текст, щоб почати знову."
    )


# ─── Description choice callbacks ─────────────────────────────
@router.callback_query(BotStates.description_choice, F.data == CB_DESC_AI)
async def cb_description_ai(callback: CallbackQuery, state: FSMContext):
    await callback.answer("🤖 Генерую опис...")
    data = await state.get_data()
    blocks = data.get("blocks", [])
    hashtags = data.get("hashtags", [])
    
    await callback.message.edit_text("🤖 <b>Генерую AI опис...</b>")
    
    try:
        description = await generate_description(blocks, hashtags)
        await state.update_data(description=description)
        
        await callback.message.edit_text(
            f"📝 <b>Згенерований опис:</b>\n\n{description}\n\n"
            "Підтвердіть публікацію або змініть опис:",
            reply_markup=get_publish_keyboard(),
        )
        await state.set_state(BotStates.publish_confirm)
        
    except Exception as e:
        logger.error(f"Description generation error: {e}", exc_info=True)
        msg = format_error_msg(e)
        await callback.message.edit_text(
            f"{msg}\n\nСпробуйте ще раз:",
            reply_markup=get_description_keyboard(),
        )


@router.callback_query(BotStates.description_choice, F.data == CB_DESC_CUSTOM)
async def cb_description_custom(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.edit_text(
        "✍️ <b>Напишіть свій опис для посту:</b>\n\n"
        "Надішліть текст опису наступним повідомленням."
    )
    await state.set_state(BotStates.awaiting_description)


# ─── Custom description input ─────────────────────────────────
@router.message(BotStates.awaiting_description, F.text)
async def handle_custom_description(message: Message, state: FSMContext):
    description = message.text
    await state.update_data(description=description)
    
    await message.answer(
        f"📝 <b>Ваш опис:</b>\n\n{description}\n\n"
        "Підтвердіть публікацію або змініть опис:",
        reply_markup=get_publish_keyboard(),
    )
    await state.set_state(BotStates.publish_confirm)


# ─── Publish callbacks ────────────────────────────────────────
@router.callback_query(BotStates.publish_confirm, F.data == CB_PUBLISH)
async def cb_publish(callback: CallbackQuery, state: FSMContext):
    await callback.answer("🚀 Публікую...")
    data = await state.get_data()
    slide_paths = [Path(p) for p in data.get("slide_paths", [])]
    description = data.get("description", "")
    
    if not slide_paths:
        await callback.message.edit_text("❌ Помилка: слайди не знайдено.")
        await state.set_state(BotStates.idle)
        return
    
    await callback.message.edit_text("🚀 <b>Публікую в Instagram...</b>\n\n⏳ Завантаження зображень...")
    await state.set_state(BotStates.publishing)
    dashboard.update_stage("publishing", "processing", "Завантаження зображень...", 20)
    
    server_runner = None
    try:
        # Start temporary image server
        server_runner, image_urls = await start_image_server(slide_paths)
        
        dashboard.update_stage("publishing", "processing", "Створення каруселі...", 50)
        await callback.message.edit_text(
            "🚀 <b>Публікую в Instagram...</b>\n\n"
            "✅ Сервер зображень запущено\n"
            "⏳ Створення каруселі..."
        )
        
        # Publish to Instagram (runs in executor since it uses sync requests)
        loop = asyncio.get_event_loop()
        post_id = await loop.run_in_executor(
            None, create_carousel_post, image_urls, description
        )
        
        dashboard.update_stage("publishing", "done", f"Post ID: {post_id}", 100)
        dashboard.update_stats(
            total_published=dashboard.stats["total_published"] + 1
        )
        dashboard.pipeline["status"] = "done"
        
        await callback.message.edit_text(
            "🎉 <b>Успішно опубліковано!</b>\n\n"
            f"📱 Post ID: <code>{post_id}</code>\n"
            "Перевірте свій Instagram! 🥳\n\n"
            "Надішліть новий текст для наступного посту."
        )
        
    except InstagramPublishError as e:
        logger.error(f"Instagram publish error: {e}")
        dashboard.update_stage("publishing", "error", str(e)[:80], 0)
        dashboard.update_stats(total_errors=dashboard.stats["total_errors"] + 1)
        await callback.message.edit_text(
            f"❌ <b>Помилка публікації:</b>\n<code>{str(e)[:400]}</code>\n\n"
            "Перевірте налаштування Instagram API в .env файлі.\n"
            "Надішліть /start, щоб почати знову."
        )
    except Exception as e:
        logger.error(f"Publish error: {e}", exc_info=True)
        dashboard.update_stage("publishing", "error", str(e)[:80], 0)
        dashboard.update_stats(total_errors=dashboard.stats["total_errors"] + 1)
        await callback.message.edit_text(
            f"❌ <b>Неочікувана помилка:</b>\n<code>{str(e)[:400]}</code>"
        )
    finally:
        if server_runner:
            await server_runner.cleanup()
        await state.clear()
        await state.set_state(BotStates.idle)


@router.callback_query(BotStates.publish_confirm, F.data == CB_EDIT_DESC)
async def cb_edit_description(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await callback.message.edit_text(
        "Як ви хочете змінити опис?",
        reply_markup=get_description_keyboard(),
    )
    await state.set_state(BotStates.description_choice)


# ─── Global cancel callback ───────────────────────────────────
@router.callback_query(F.data == CB_CANCEL)
async def cb_global_cancel(callback: CallbackQuery, state: FSMContext):
    await callback.answer("❌ Скасовано")
    await state.clear()
    await state.set_state(BotStates.idle)
    await callback.message.edit_text(
        "❌ Операцію скасовано.\n\nНадішліть новий текст, щоб почати знову."
    )


# ─── Entry point ──────────────────────────────────────────────
async def main():
    logger.info("🚀 Starting Instagram Carousel Bot...")
    logger.info(f"Model: {config.MODEL_NAME}")
    logger.info(f"Language: {config.LANGUAGE}")
    
    # Start dashboard
    dashboard_runner = await start_dashboard(port=8080)
    logger.info("📊 Dashboard available at http://localhost:8080")
    
    # Skip updates that arrived while the bot was offline
    await bot.delete_webhook(drop_pending_updates=True)
    
    logger.info("Bot is running. Press Ctrl+C to stop.")
    try:
        await dp.start_polling(bot)
    finally:
        await dashboard_runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user.")
    except Exception as e:
        logger.critical(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)

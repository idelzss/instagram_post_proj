"""
Text Processor — Multi-model support (Groq, DeepSeek, Gemini).
Automatically chooses available provider.
"""

import json
import logging
import re
import asyncio
from openai import AsyncOpenAI

import config

logger = logging.getLogger(__name__)

# Initialize Clients
client = None
provider = "None"

if config.GROQ_API_KEY:
    client = AsyncOpenAI(
        api_key=config.GROQ_API_KEY,
        base_url=config.GROQ_BASE_URL
    )
    provider = "Groq (Llama 3.3)"
elif config.DEEPSEEK_API_KEY:
    client = AsyncOpenAI(
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL
    )
    provider = "DeepSeek"
elif config.GEMINI_API_KEY:
    import google.generativeai as genai
    genai.configure(api_key=config.GEMINI_API_KEY)
    gemini_model = genai.GenerativeModel("gemini-1.5-flash")
    provider = "Gemini Fallback"

logger.info(f"AI Text Processor initialized with: {provider}")

SYSTEM_PROMPT_PROCESS = """Ти — досвідчений контент-менеджер для українських інформаційних Instagram-сторінок.

ПРАВИЛА ОБРОБКИ ТЕКСТУ:
1. Виправ граматику та орфографію (українською).
2. Зроби текст вірусним, стислим і привабливим.
3. Перший блок — це завжди вірусний заголовок-хук (провокація, питання, шок-факт).

ЯКЩО ТЕКСТ РЕКЛАМУЄ КОНКРЕТНИЙ ПРОДУКТ/ТОВАР/ПОСЛУГУ:
- НЕ роби агресивну рекламу! Ніяких "КУПУЙ ЗАРАЗ!!!" або "НЕЙМОВІРНА ЗНИЖКА!!!".
- Міксуй корисний контент з м'якою рекламою: наприклад, спочатку дай корисну інформацію по темі, потім природно згадай продукт як рішення.
- Структура для рекламного тексту: Хук → Проблема/біль → Корисний факт → Рішення (продукт) → Як це працює → Результат/відгук → М'який CTA.
- Тон: як порада від друга, а не як продавець на ринку.

ЯКЩО ТЕКСТ ІНФОРМАЦІЙНИЙ (без конкретного продукту):
- Просто переписуй вірусно і розбивай на логічні блоки.

Поверни відповідь ТІЛЬКИ у форматі JSON:
{
    "title": "Вірусний заголовок-хук",
    "blocks": ["текст1", "текст2", "текст3", "текст4", "текст5"],
    "hashtags": ["#tag1", "#tag2"]
}
Блоків має бути від 5 до 8. Перший блок = title.
"""

SYSTEM_PROMPT_DESCRIPTION = """Ти — SMM-менеджер. Згенеруй опис українською (3-5 речень) з емодзі та CTA."""

SYSTEM_PROMPT_TRANSLATE = """You are a senior creative director at a top Instagram design agency. Your job: write ONE English text-to-image prompt that will generate a jaw-droppingly beautiful, viral-quality background photo for an Instagram carousel slide.

STEP 1 — ANALYZE the Ukrainian text and determine the MOOD:
• Positive / energizing → warm golden tones, sunrise, honey-amber light
• Negative / problem / pain → cool moody tones, teal-blue shadows, dramatic atmosphere
• Neutral / educational → clean, editorial, soft pastel palette
• Food / product-related → styled product photography aesthetic

STEP 2 — CHOOSE the visual approach based on content:

IF the text mentions PHYSICAL ITEMS (food, products, objects):
→ Describe a premium editorial-style flatlay or styled scene with those items.
→ Use: marble or dark wood surface, scattered fresh herbs or ingredients as props, dramatic top-down or 45° angle, single directional warm light with soft shadows, bokeh in background, color-coordinated props.

IF the text is ABSTRACT (emotions, health, mindset, tips, facts):
→ Describe a cinematic landscape or atmospheric scene that reflects the mood.
→ Choose from: golden hour meadow with wildflowers, aerial view of turquoise ocean waves, misty pine forest with volumetric light rays, lavender field at sunset, desert dunes at blue hour, rain on a window with city bokeh lights, northern lights over a frozen lake, cherry blossom trees along a path.

IF the text is about PEOPLE (children, family, relationships):
→ Describe a warm lifestyle scene WITHOUT showing faces: silhouettes at sunset, hands holding objects, blurred figures in golden backlight, cozy interior with warm lamp light.

STEP 3 — APPLY these mandatory quality tags (always include ALL of them):
cinematic lighting, shot on Sony A7IV 35mm f/1.4, shallow depth of field, soft bokeh, color graded, editorial style, 8K resolution, award-winning photography, atmospheric, visually striking

STEP 4 — APPLY composition rules:
• 60% of the frame must be soft out-of-focus area or negative space (for text overlay)
• Main subject placed using rule of thirds (bottom-third or side)
• No text, no watermarks, no logos, no people's faces in the image

STEP 5 — Return ONLY the prompt as a single paragraph. No introductions, no labels, no quotes, no line breaks.

EXAMPLES:

Input: Основними джерелами ліцетину є: курка, олія, риба, сир
Output: Premium editorial food photography flatlay on dark slate surface, fresh raw salmon fillet, golden olive oil in a glass bottle, artisan cheese wedge, and farm eggs, garnished with rosemary sprigs and pink Himalayan salt, single warm directional light from left creating soft shadows, shallow depth of field with creamy bokeh, color graded warm tones, shot on Sony A7IV 35mm f/1.4, 8K resolution, award-winning food photography, 60 percent negative space at top for text overlay

Input: Лецитин корисний для мозку та пам'яті дитини
Output: Enchanting golden hour scene in a sunlit birch forest, volumetric god rays streaming through the canopy, wildflowers and ferns in soft foreground bokeh, warm amber and emerald green color palette, dreamy atmospheric haze, cinematic lighting, shot on Sony A7IV 35mm f/1.4, shallow depth of field, editorial landscape photography, 8K resolution, upper two-thirds soft and luminous for text overlay

Input: Дефіцит лецитину викликає дратівливість та втому
Output: Dramatic moody seascape at blue hour, dark stormy clouds over a calm ocean reflecting deep teal and slate blue tones, single break of warm light on the horizon, long exposure silky water, atmospheric fog, cinematic color grading with desaturated cool tones, shot on Sony A7IV 35mm f/1.4, award-winning fine art photography, 8K resolution, vast negative sky space for text overlay

Input: 5 звичок успішних людей
Output: Breathtaking aerial view of a winding mountain road through autumn forest at golden hour, vibrant orange and red foliage contrasting with dark asphalt, morning mist in the valleys, warm cinematic color grading, shot on Sony A7IV 35mm f/1.4, shallow depth of field on foreground trees, editorial travel photography, 8K resolution, soft luminous sky taking up 60 percent of frame for text overlay
"""

async def process_text(raw_text: str, num_blocks: int = 0) -> dict:
    """Process text using available provider. num_blocks=0 means AI decides (5-8)."""
    logger.info(f"Processing text via {provider} (blocks={num_blocks or 'auto'})...")
    
    # Build prompt with block count instruction
    if num_blocks > 0:
        count_instruction = f"Блоків має бути РІВНО {num_blocks}. Перший блок = title."
    else:
        count_instruction = "Блоків має бути від 5 до 8. Перший блок = title."
    
    prompt = SYSTEM_PROMPT_PROCESS.replace(
        "Блоків має бути від 5 до 8. Перший блок = title.",
        count_instruction
    )
    
    if client:
        # Groq or DeepSeek
        try:
            response = await client.chat.completions.create(
                model=config.MODEL_NAME,
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": raw_text}
                ],
                response_format={"type": "json_object"},
                temperature=0.7
            )
            return json.loads(response.choices[0].message.content)
        except Exception as e:
            logger.error(f"Provider error: {e}")
            raise
    else:
        # Gemini fallback
        response = await gemini_model.generate_content_async([prompt, raw_text])
        text = response.text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*\n?", "", text).replace("```", "")
        return json.loads(text)

async def generate_description(blocks: list[str], hashtags: list[str] = None) -> str:
    """Generate Instagram post description."""
    prompt = f"Згенеруй опис для цих блоків: {' | '.join(blocks)}"
    if client:
        response = await client.chat.completions.create(
            model=config.MODEL_NAME,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT_DESCRIPTION},
                {"role": "user", "content": prompt}
            ]
        )
        return response.choices[0].message.content.strip()
    else:
        response = await gemini_model.generate_content_async([SYSTEM_PROMPT_DESCRIPTION, prompt])
        return response.text.strip()

async def translate_for_image_prompt(text: str) -> str:
    """Translate for image seed."""
    if client:
        response = await client.chat.completions.create(
            model=config.MODEL_NAME,
            messages=[{"role": "system", "content": SYSTEM_PROMPT_TRANSLATE}, {"role": "user", "content": text}]
        )
        return response.choices[0].message.content.strip()
    else:
        response = await gemini_model.generate_content_async([SYSTEM_PROMPT_TRANSLATE, text])
        return response.text.strip()

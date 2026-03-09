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

SYSTEM_PROMPT_TRANSLATE = """Translate Ukrainian to English for image generation. Max 15 words. Return ONLY translation."""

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

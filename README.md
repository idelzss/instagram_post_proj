# Instagram Carousel Bot 🤖📸

Telegram бот для автоматизації створення та публікації Instagram каруселей.

## Як це працює

1. **Надсилаєте текст** боту в Telegram
2. **AI обробляє** текст: виправляє граматику, робить вірусним, ділить на 5-8 блоків
3. **Генеруються фони** через Pollinations.ai на основі контексту тексту
4. **Створюються слайди** з текстовими оверлеями (Montserrat Bold, напівпрозорі фони)
5. **Превью в Telegram** з кнопками: Затвердити / Перегенерувати / Скасувати
6. **Опис** — AI генерує або ви пишете свій
7. **Публікація** в Instagram через Graph API

## Встановлення

### 1. Клонуйте проект

```bash
cd instagram_post_proj
```

### 2. Встановіть залежності

```bash
pip install -r requirements.txt
```

### 3. Налаштуйте змінні середовища

```bash
copy .env.example .env
```

Відредагуйте `.env` та заповніть:

| Змінна | Опис | Де отримати |
|--------|------|-------------|
| `TELEGRAM_BOT_TOKEN` | Токен Telegram бота | [@BotFather](https://t.me/BotFather) |
| `GEMINI_API_KEY` | API ключ Google AI | [Google AI Studio](https://aistudio.google.com/) |
| `INSTAGRAM_ACCESS_TOKEN` | Токен Instagram Graph API | [Meta Developers](https://developers.facebook.com/) |
| `INSTAGRAM_ACCOUNT_ID` | ID Instagram бізнес-акаунта | Meta Business Suite |
| `PUBLIC_SERVER_URL` | Публічний URL для зображень | ngrok або подібний сервіс |

### 4. Запустіть бота

```bash
python bot.py
```

## Структура проекту

```
├── bot.py                  # Telegram бот (aiogram 3.x FSM)
├── config.py               # Конфігурація
├── text_processor.py       # Обробка тексту через Gemini 2.0 Flash
├── image_generator.py      # Генерація фонів через Pollinations.ai
├── slide_composer.py       # Композиція слайдів (Pillow)
├── instagram_publisher.py  # Публікація в Instagram (Graph API)
├── requirements.txt        # Залежності
├── .env.example            # Шаблон змінних середовища
├── fonts/
│   └── Montserrat-Bold.ttf # Шрифт для слайдів
└── output/                 # Згенеровані слайди
```

## Технології

- **aiogram 3.x** — Telegram Bot API
- **Gemini 2.0 Flash** — обробка тексту, генерація описів
- **Pollinations.ai** — генерація фонових зображень (безкоштовно, без API ключа)
- **Pillow** — композиція слайдів, текстові оверлеї
- **Instagram Graph API v22.0** — публікація каруселей

## Дизайн слайдів

- **Розмір:** 1080 × 1350 px (4:5)
- **Шрифт:** Montserrat Bold, білий
- **Заголовок:** Червоний акцентний блок з вірусним хуком
- **Контент:** Напівпрозорий темний фон за текстом
- **Навігація:** Індикатор "ГОРТАЙ" + номер слайда

## Примітки щодо Instagram API

Для публікації потрібно:
1. Створити Meta Developer App
2. Підключити Instagram Business/Creator акаунт до Facebook Page
3. Отримати Long-Lived User Access Token з дозволами `instagram_basic` + `instagram_content_publish`
4. Зображення мають бути доступні через публічний URL (використовуйте ngrok)

> **Без Instagram API:** Бот працює повністю для генерації та превью слайдів. Тільки фінальна публікація потребує API ключ.

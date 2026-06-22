import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Base directories
BASE_DIR = Path(__file__).resolve().parent
FONTS_DIR = BASE_DIR / "fonts"
OUTPUT_DIR = BASE_DIR / "output"
FONTS_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# Configuration
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
INSTAGRAM_ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN")
INSTAGRAM_ACCOUNT_ID = os.getenv("INSTAGRAM_ACCOUNT_ID")
HF_API_KEY = os.getenv("HF_API_KEY")
PUBLIC_SERVER_URL = os.getenv("PUBLIC_SERVER_URL", "http://localhost:8000")

MODEL_NAME = os.getenv("MODEL_NAME", "llama-3.3-70b-versatile")
LANGUAGE = os.getenv("LANGUAGE", "uk")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Design Constraints
CANVAS_SIZE = (1080, 1350)
SAFE_ZONE = (1080, 1080)
DEFAULT_FONT_PATH = FONTS_DIR / "Montserrat-Bold.ttf"

# Pollinations.ai Config
POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt"

def validate_config():
    """Validates that all strictly required environment variables are set."""
    missing = []
    if not TELEGRAM_BOT_TOKEN: missing.append("TELEGRAM_BOT_TOKEN")
    if missing:
        # Check if at least one AI provider is configured
        if not any([GEMINI_API_KEY, DEEPSEEK_API_KEY, GROQ_API_KEY]):
            raise ValueError(f"Missing required environment variables: {', '.join(missing)} AND you need either GEMINI_API_KEY, DEEPSEEK_API_KEY, or GROQ_API_KEY")
        elif "TELEGRAM_BOT_TOKEN" in missing:
             raise ValueError(f"Missing required environment variables: {', '.join(missing)}")

validate_config()

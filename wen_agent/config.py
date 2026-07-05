"""設定與 logging 初始化。"""

import os
import logging

from dotenv import load_dotenv

load_dotenv()

_LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

logging.basicConfig(level=_LOG_LEVEL, format=_LOG_FORMAT, datefmt=_DATE_FORMAT)

# 全螢幕 TUI 會佔用終端機，stderr log 會打亂畫面；設 LOG_FILE 就把 log 寫到檔案，
# 方便在 VSCode 另開一個分頁 tail 觀察程式行為（debug 時很好用）。
_LOG_FILE = os.getenv("LOG_FILE")
if _LOG_FILE:
    _fh = logging.FileHandler(_LOG_FILE, encoding="utf-8")
    _fh.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
    logging.getLogger().addHandler(_fh)

# httpx 每次請求都會在 INFO 印一行，互動時太吵，壓到 WARNING
logging.getLogger("httpx").setLevel(logging.WARNING)

# 一則對話訊息，例如 {"role": "user", "content": "hi"}
Message = dict[str, str]

API_BASE: str = "https://openrouter.ai/api/v1"
ENDPOINT: str = f"{API_BASE}/chat/completions"
MODELS_ENDPOINT: str = f"{API_BASE}/models"
OPENROUTER_API_TOKEN: str = os.getenv("OPENROUTER_API_TOKEN", "unknown")
MODEL: str = os.getenv("OPENROUTER_MODEL", "poolside/laguna-xs-2.1:free")

SYSTEM_PROMPT: str = "You are a helpful assistant."

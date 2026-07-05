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


def enable_debug(log_file: str = "debug.log") -> str:
    """開啟 DEBUG 級別並把 log 寫進 log_file，供 CLI 的 --debug 呼叫。

    只把 root level 調到 DEBUG（httpx 仍維持 WARNING，避免洗版）。若已存在指向
    同一檔案的 FileHandler（例如 LOG_FILE 環境變數已設）就不重複加。回傳實際路徑，
    方便呼叫端顯示。
    """
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    # httpx/httpcore 在 DEBUG 會噴大量連線層雜訊，蓋掉自家 log；壓到 WARNING。
    # 串流的關鍵資訊 client.py 自己就有記（發送請求 / 收到回覆 / chunk 數）。
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    abspath = os.path.abspath(log_file)
    exists = any(
        isinstance(h, logging.FileHandler)
        and os.path.abspath(h.baseFilename) == abspath
        for h in root.handlers
    )
    if not exists:
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
        root.addHandler(fh)
    return abspath


# 一則對話訊息，例如 {"role": "user", "content": "hi"}
Message = dict[str, str]

API_BASE: str = "https://openrouter.ai/api/v1"
ENDPOINT: str = f"{API_BASE}/chat/completions"
MODELS_ENDPOINT: str = f"{API_BASE}/models"
OPENROUTER_API_TOKEN: str = os.getenv("OPENROUTER_API_TOKEN", "unknown")
MODEL: str = os.getenv("OPENROUTER_MODEL", "poolside/laguna-xs-2.1:free")

SYSTEM_PROMPT: str = "You are a helpful assistant."

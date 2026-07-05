"""互動式 chatbot 進入點：組裝 UI 與背景 worker，處理全螢幕期間的 logging。"""

import asyncio
import logging

import httpx

# 匯入 config 會觸發 logging 初始化（load_dotenv + basicConfig），需最先發生
from wen_agent.config import MODEL, OPENROUTER_API_TOKEN
from wen_agent.client import REQUEST_TIMEOUT
from wen_agent.protocol import QueueItem
from wen_agent.ui import build_app
from wen_agent.worker import prefetch_models, worker

logger = logging.getLogger("wen_agent")


async def main() -> None:
    logger.info("啟動 chatbot，model=%s", MODEL)

    send_q: "asyncio.Queue[QueueItem]" = asyncio.Queue()
    free_models: list[str] = []  # UI 自動完成與 worker 共用同一個 list 物件
    app, emit = build_app(send_q, free_models)

    if OPENROUTER_API_TOKEN == "unknown":
        emit("[警告] 未設定 OPENROUTER_API_TOKEN，請求可能會失敗\n\n")

    # 全螢幕期間只關掉 console(StreamHandler) log，避免 stderr 寫入打亂畫面；
    # FileHandler 保留，這樣 debug 時 log 仍會持續寫進 LOG_FILE 供觀察。
    root_logger = logging.getLogger()
    console_handlers = [
        h
        for h in root_logger.handlers
        if isinstance(h, logging.StreamHandler)
        and not isinstance(h, logging.FileHandler)
    ]
    for h in console_handlers:
        root_logger.removeHandler(h)
    # 關鍵：拿掉 console handler 後若一個 handler 都沒有，logging 會啟用 lastResort
    # 把訊息（含 traceback）直接寫到 stderr，打爛全螢幕畫面。加一個 NullHandler 墊底。
    null_handler = logging.NullHandler()
    root_logger.addHandler(null_handler)

    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        chat = asyncio.create_task(worker(send_q, client, emit, free_models))
        prefetch = asyncio.create_task(prefetch_models(free_models))
        try:
            await app.run_async()
        finally:
            chat.cancel()
            prefetch.cancel()
            for task in (chat, prefetch):
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            root_logger.removeHandler(null_handler)
            for h in console_handlers:  # 還原 console log
                root_logger.addHandler(h)

    print("bye!")


if __name__ == "__main__":
    asyncio.run(main())

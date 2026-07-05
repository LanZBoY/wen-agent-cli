"""對話 worker：背景 task，擁有對話歷史並把回應逐 token 送進輸出區。"""

import asyncio
import logging
from collections.abc import Callable

import httpx

from .client import list_free_models, stream_reply
from .config import MODEL, SYSTEM_PROMPT, Message
from .protocol import Clear, ListModels, QueueItem, SetModel

logger = logging.getLogger("wen_agent.worker")

BOT = "bot> "  # 純文字，顏色交給 ChatLexer 依行首上色


def _resolve_model(
    arg: str,
    free_models: list[str],
    current: str,
    emit: Callable[[str], None],
) -> str:
    """把 /model 的參數解析成模型 id：純數字視為清單編號，其餘直接當 id。

    解析失敗時 emit 提示並回傳原本的 model。
    """
    arg = arg.strip()
    if arg.isdigit():
        if not free_models:
            emit("[提示] 請先用 /models 列出清單，再用編號切換\n\n")
            return current
        idx = int(arg) - 1
        if 0 <= idx < len(free_models):
            emit(f"(已切換模型：{free_models[idx]})\n\n")
            return free_models[idx]
        emit(f"[錯誤] 編號超出範圍（1–{len(free_models)}）\n\n")
        return current
    emit(f"(已切換模型：{arg})\n\n")
    return arg


async def worker(
    send_q: "asyncio.Queue[QueueItem]",
    client: httpx.AsyncClient,
    emit: Callable[[str], None],
    free_models: list[str],
) -> None:
    """背景 task：擁有對話歷史，取回應並逐 token 送進輸出區。

    被取消（cancel）時直接結束——不需要額外的停止旗標。
    ``free_models`` 是與 UI 共用的 list，就地更新以供 /model <編號> 與自動完成使用。
    """
    messages: list[Message] = [{"role": "system", "content": SYSTEM_PROMPT}]
    current_model: str = MODEL

    while True:
        # 阻塞等待第一則訊息
        first: QueueItem = await send_q.get()

        # 單輪處理整包在 try 裡：任何錯誤都只結束這一輪、印出訊息，
        # 絕不讓例外逃出去害死 worker task（那會讓整個對話卡死）。
        try:
            # 一次取出所有已排隊的訊息（含 AI 回應期間輸入的），合併成一批
            pending: list[QueueItem] = [first]
            while True:
                try:
                    pending.append(send_q.get_nowait())
                except asyncio.QueueEmpty:
                    break

            batch: list[str] = []
            for item in pending:
                if isinstance(item, Clear):
                    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
                    batch.clear()
                    emit("(已清空對話歷史)\n\n")
                elif isinstance(item, ListModels):
                    free_models[:] = await list_free_models()
                    lines = [
                        f"  {i + 1}. {mid}{' ←目前' if mid == current_model else ''}"
                        for i, mid in enumerate(free_models)
                    ]
                    emit(
                        f"免費模型（{len(free_models)} 個）：\n"
                        + "\n".join(lines)
                        + f"\n用 /model <編號或id> 切換（目前：{current_model}）\n\n"
                    )
                elif isinstance(item, SetModel):
                    current_model = _resolve_model(
                        item.arg, free_models, current_model, emit
                    )
                else:
                    batch.append(item)

            if not batch:
                continue

            combined: str = "\n".join(batch)
            logger.debug(
                "送出 %d 則合併訊息（model=%s，歷史共 %d 則）",
                len(batch),
                current_model,
                len(messages) + 1,
            )
            messages.append({"role": "user", "content": combined})

            emit(BOT)
            reply_parts: list[str] = []
            try:
                async for delta in stream_reply(
                    messages, client=client, model=current_model
                ):
                    reply_parts.append(delta)
                    emit(delta)  # 逐 token 送進輸出區 → 動態串流
                emit("\n\n")
                logger.debug("回應完成，%d 個 chunk", len(reply_parts))
            except Exception as e:
                # 涵蓋 HTTP、限流、壞掉的串流、中途 error 物件等所有回應階段錯誤。
                # 這些多半是預期內的操作性錯誤（如 429），用 warning 記一行即可，
                # 不要 logger.exception 噴整包 traceback。
                logger.warning("串流回應失敗：%s", e)
                emit(f"\n[錯誤] {e}\n\n")
                messages.pop()  # 移除這輪失敗的 user 訊息
                continue

            messages.append({"role": "assistant", "content": "".join(reply_parts)})
        except Exception as e:
            # 總括防線：控制訊號處理（如抓模型清單）或其他未預期錯誤都接住
            logger.exception("worker 這輪發生未預期錯誤")
            emit(f"\n[錯誤] 發生未預期錯誤：{e}\n\n")


async def prefetch_models(free_models: list[str]) -> None:
    """開場先在背景抓一次免費模型清單，讓 /model 的自動完成一開始就有東西可補。

    失敗不影響使用（頂多要等使用者手動 /models），只記一行 debug。
    """
    try:
        free_models[:] = await list_free_models()
    except Exception as e:
        logger.debug("預抓免費模型清單失敗（不影響使用）：%s", e)

"""OpenRouter 串流 client：負責發送對話並取回 AI 回應（asyncio）。"""

import json
import logging
from collections.abc import AsyncIterator

import httpx
from async_lru import alru_cache

from .config import ENDPOINT, MODELS_ENDPOINT, OPENROUTER_API_TOKEN, MODEL, Message

logger = logging.getLogger("wen_agent.client")

_MODELS_TTL = 300.0  # 免費模型清單快取秒數

# 連線 10s；串流每段之間最多等 90s（涵蓋免費模型較慢的首字時間）。
# 關鍵：不能用 timeout=None，否則模型 stall 時會無限卡住、且不會拋例外。
REQUEST_TIMEOUT = httpx.Timeout(connect=10.0, read=90.0, write=10.0, pool=10.0)


def _error_message(body: str) -> str:
    """從 OpenRouter 的錯誤 body 抽出人看得懂的訊息，抽不到就回原文。"""
    try:
        err = json.loads(body).get("error", {})
        # provider 的 raw 訊息通常最具體（例如限流原因），其次才是通用 message
        return err.get("metadata", {}).get("raw") or err.get("message") or body
    except Exception:
        return body


@alru_cache(maxsize=1, ttl=_MODELS_TTL)
async def _fetch_free_models() -> list[str]:
    """實際打端點抓免費模型 id（依 id 排序）。

    快取交給 ``alru_cache``：TTL 到期自動失效，且並發呼叫只會實際打一次
    （in-flight 去重），不必自己拿鎖。此查詢不需認證，用短命 client 即可。
    """
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        resp = await client.get(MODELS_ENDPOINT)
        resp.raise_for_status()
        data = resp.json()["data"]

    free = sorted(
        m["id"]
        for m in data
        if m.get("pricing", {}).get("prompt") == "0"
        and m.get("pricing", {}).get("completion") == "0"
    )
    logger.debug("免費模型重抓 %d 個", len(free))
    return free


async def list_free_models(*, force_refresh: bool = False) -> list[str]:
    """回傳所有免費模型 id（pricing 的 prompt/completion 皆為 "0"），結果快取 300s。

    ``force_refresh=True`` 會清掉快取強制重抓。
    """
    if force_refresh:
        _fetch_free_models.cache_clear()
    return await _fetch_free_models()


async def stream_reply(
    messages: list[Message],
    client: httpx.AsyncClient | None = None,
    model: str = MODEL,
) -> AsyncIterator[str]:
    """發送對話並以串流方式逐段 yield 回覆片段 (delta)。

    只負責取回應，不做任何列印；由呼叫端決定如何顯示與累積。
    可傳入共用的 ``AsyncClient``；多個 subagent 並發時共用同一個連線池最省資源。
    未傳入時會自建一個，用完即關。``model`` 可逐次指定，預設為 config 的 MODEL。
    """
    logger.debug("發送請求：model=%s, messages=%d 則", model, len(messages))

    owns_client = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=REQUEST_TIMEOUT)

    try:
        async with client.stream(
            "POST",
            ENDPOINT,
            headers={"Authorization": f"Bearer {OPENROUTER_API_TOKEN}"},
            json={"model": model, "messages": messages, "stream": True},
        ) as resp:
            if resp.status_code >= 400:
                # 串流模式下 body 尚未讀取，先讀出來讓錯誤訊息有用
                body = (await resp.aread()).decode("utf-8", "replace")
                raise RuntimeError(f"HTTP {resp.status_code}：{_error_message(body)}")

            total = 0
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue

                data = line[len("data: ") :]
                if data == "[DONE]":
                    break

                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue  # 跳過壞掉 / 非 JSON 的 keepalive 行

                # 串流中可能夾帶錯誤物件（OpenRouter 有時 200 也會回 error）
                if chunk.get("error"):
                    err = chunk["error"]
                    msg = err.get("metadata", {}).get("raw") or err.get("message") or str(err)
                    raise RuntimeError(msg)

                choices = chunk.get("choices")
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content")
                if delta:
                    total += len(delta)
                    yield delta

            logger.debug("收到回覆：%d 字元", total)
    finally:
        if owns_client:
            await client.aclose()

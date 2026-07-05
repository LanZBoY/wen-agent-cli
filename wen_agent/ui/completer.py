"""輸入列的自動完成（slash 指令 + 免費模型 id）。"""

from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.document import Document

# 指令名稱 → 說明（供自動完成的 display_meta 顯示；順序即選單順序）
COMMANDS: dict[str, str] = {
    "/models": "列出免費模型",
    "/model": "切換模型（用法：/model <編號或id>）",
    "/clear": "清空對話歷史",
    "/help": "顯示指令說明",
    "/exit": "離開",
    "/quit": "離開",
}


class SlashCompleter(Completer):
    """輸入列自動完成：``/`` 開頭補指令名稱；打到 ``/model `` 後補免費模型 id。

    ``free_models`` 由 worker/預抓 task 就地更新（共用同一個 list 物件），
    因此這裡每次都讀得到最新的清單。
    """

    def __init__(self, free_models: list[str]) -> None:
        self._free_models = free_models

    def get_completions(self, document: Document, complete_event):
        text = document.text_before_cursor
        if not text.startswith("/"):
            return

        # 已經打到 "/model " → 改補模型 id，依游標前字詞過濾
        if text.startswith("/model "):
            word = document.get_word_before_cursor(WORD=True)
            for mid in self._free_models:
                if mid.startswith(word):
                    yield Completion(mid, start_position=-len(word))
            return

        # 否則補指令名稱（/mod 會同時列出 /models 與 /model）
        for cmd, desc in COMMANDS.items():
            if cmd.startswith(text):
                yield Completion(cmd, start_position=-len(text), display_meta=desc)

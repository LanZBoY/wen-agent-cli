"""組出全螢幕 TUI：上方輸出區逐 token 串流 + 底部固定輸入列。"""

import asyncio
from collections.abc import Callable

from prompt_toolkit.application import Application
from prompt_toolkit.document import Document
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Float, FloatContainer, HSplit, Layout, Window
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.widgets import TextArea

from ..config import MODEL
from ..protocol import CLEAR, ListModels, QueueItem, SetModel
from .completer import SlashCompleter
from .lexer import ChatLexer

BANNER = (
    f"Chatbot ({MODEL})　輸入 /help 看指令，/exit 離開\n"
    "（AI 回應時可繼續輸入，訊息會排隊等回應結束後一起送出）\n\n"
)

HELP = (
    "指令：\n"
    "  /models             列出免費模型\n"
    "  /model <編號或id>   切換模型\n"
    "  /clear              清空對話歷史\n"
    "  /help               顯示這個說明\n"
    "  /exit, /quit        離開\n"
)


def build_app(
    send_q: "asyncio.Queue[QueueItem]", free_models: list[str]
) -> tuple[Application, Callable[[str], None]]:
    """組出全螢幕 UI，回傳 (app, emit)。free_models 供輸入列自動完成讀取。"""
    output_area = TextArea(
        text=BANNER,
        read_only=True,
        scrollbar=True,
        focusable=False,
        wrap_lines=True,
        lexer=ChatLexer(),
    )
    input_area = TextArea(
        height=1,
        prompt="you> ",
        multiline=False,
        wrap_lines=False,
        completer=SlashCompleter(free_models),
        complete_while_typing=True,
    )

    def emit(text: str) -> None:
        """把文字接到輸出區尾端並捲到底、觸發重繪（可從背景 task 呼叫）。"""
        buf = output_area.buffer
        new = buf.text + text
        buf.set_document(Document(new, len(new)), bypass_readonly=True)
        app.invalidate()

    def handle_line(text: str) -> None:
        text = text.strip()
        if not text:
            return
        emit(f"you> {text}\n")
        if text in ("/exit", "/quit"):
            app.exit()
            return
        if text == "/help":
            emit(HELP + "\n")
            return
        if text == "/clear":
            send_q.put_nowait(CLEAR)
            return
        if text == "/models":
            send_q.put_nowait(ListModels())
            return
        if text.startswith("/model"):
            arg = text[len("/model"):].strip()
            if not arg:
                emit("用法：/models 列出免費模型；/model <編號或id> 切換\n\n")
            else:
                send_q.put_nowait(SetModel(arg))
            return
        send_q.put_nowait(text)

    def on_accept(buff) -> bool:
        handle_line(buff.text)
        return False  # 清空輸入列

    input_area.accept_handler = on_accept

    kb = KeyBindings()

    @kb.add("c-c")
    @kb.add("c-d")
    def _(event) -> None:
        event.app.exit()

    # 全螢幕自訂 layout 不會自動掛完成選單，需用 FloatContainer 疊一個
    # CompletionsMenu（浮在游標處）。
    root = FloatContainer(
        content=HSplit(
            [
                output_area,
                Window(height=1, char="="),
                input_area,
            ]
        ),
        floats=[
            Float(
                xcursor=True,
                ycursor=True,
                content=CompletionsMenu(max_height=16, scroll_offset=1),
            )
        ],
    )
    app = Application(
        layout=Layout(root, focused_element=input_area),
        key_bindings=kb,
        full_screen=True,
        mouse_support=True,
    )
    return app, emit

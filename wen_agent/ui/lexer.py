"""輸出區的行首上色。"""

from collections.abc import Callable

from prompt_toolkit.document import Document
from prompt_toolkit.lexers import Lexer


class ChatLexer(Lexer):
    """依行首把 bot> / you> 標籤上色。"""

    def lex_document(self, document: Document) -> Callable[[int], list]:
        lines = document.lines

        def get_line(lineno: int) -> list:
            line = lines[lineno]
            if line.startswith("bot>"):
                return [("bold fg:ansigreen", "bot>"), ("", line[4:])]
            if line.startswith("you>"):
                return [("bold fg:ansicyan", "you>"), ("", line[4:])]
            return [("", line)]

        return get_line

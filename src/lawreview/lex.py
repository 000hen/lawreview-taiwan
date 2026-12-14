"""Text → tokens: law names (the longest known name at each position, from a trie), 本法・同法 marks,
`（以下簡稱…）` notes and 第X條 citations, read once left to right."""

import re
from dataclasses import dataclass, field

NUM = r"[0-9０-９零〇○一二三四五六七八九十百千兩]+"
ARTICLE_RE = re.compile(
    rf"第({NUM})條(?:之({NUM})(?![0-9０-９零〇○一二三四五六七八九十百千兩億萬元定]))?((?:第{NUM}[項款目])*)"
)

LAW_KINDS = ("法", "條例", "通則")
SELF_MARKS = [f"本{x}{kind}" for x in ("", "施行") for kind in ("法", "條例", "通則", "律", "憲法")]
SAME_MARKS = [f"{x}{kind}" for x in "同該" for kind in LAW_KINDS]
NOTE_OPEN = "（以下簡稱"

LAW, SELF, SAME, NOTE, ARTICLE = "law", "self", "same", "note", "article"


@dataclass(frozen=True)
class Token:
    kind: str
    start: int
    end: int
    text: str
    """LAW, SELF, SAME: the words; NOTE: the abbreviation inside the note; ARTICLE: the citation."""
    match: re.Match | None = field(default=None, compare=False)


class Trie:
    def __init__(self, words: dict[str, str]):
        self.root: dict = {}
        self.add(words)

    def add(self, words: dict[str, str]) -> None:
        for word, kind in words.items():
            node = self.root
            for char in word:
                node = node.setdefault(char, {})
            node[None] = kind

    def longest(self, text: str, i: int) -> tuple[int, str] | None:
        """End and kind of the longest word starting at `i`."""
        node, found = self.root, None
        for j in range(i, len(text)):
            node = node.get(text[j])
            if node is None:
                break
            if None in node:
                found = (j + 1, node[None])
        return found


def lex(text: str, names: Trie) -> list[Token]:
    """Citations, notes and the longest name at each position; a name never starts inside another token."""
    articles = {m.start(): m for m in ARTICLE_RE.finditer(text)}
    tokens: list[Token] = []
    i = 0
    while i < len(text):
        if text[i] not in names.root and text[i] != "（" and i not in articles:
            i += 1
            continue
        if m := articles.get(i):
            tokens.append(Token(ARTICLE, i, m.end(), m.group(0), m))
            i = m.end()
            continue
        if text.startswith(NOTE_OPEN, i) and (close := text.find("）", i)) >= 0:
            tokens.append(Token(NOTE, i, close + 1, text[i + len(NOTE_OPEN) : close]))
            i = close + 1
            continue
        if hit := names.longest(text, i):
            end, kind = hit
            tokens.append(Token(kind, i, end, text[i:end]))
            i = end
            continue
        i += 1
    return tokens

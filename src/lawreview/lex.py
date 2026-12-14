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
ITS_RULES = "其施行細則"
"""`退撫法第三十二條及其施行細則第三十二條`: the enforcement rules of the law named last."""
RULES_SUFFIX = "施行細則"
OLD_LAW = "舊法"
"""In an enforcement act, the implemented law before the amendment."""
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
    note: tuple[str, str] | None = field(default=None, compare=False)
    """LAW split by a note (`公務人員退休資遣撫卹法（以下簡稱退撫法）施行細則`): the abbreviation and the known name before it."""


@dataclass(frozen=True)
class Word:
    end: int
    kind: str
    text: str
    note: tuple[str, str] | None = None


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

    def extended(self, words: dict[str, str]) -> "Trie":
        """A copy with `words` added; only the nodes on their paths are copied."""
        trie = Trie({})
        trie.root = dict(self.root)
        for word, kind in words.items():
            node = trie.root
            for char in word:
                node[char] = node = dict(node.get(char, {}))
            node[None] = kind
        return trie

    def has(self, word: str) -> bool:
        hit = self.longest(word, 0)
        return bool(hit) and hit.end == len(word) and hit.note is None

    def longest(self, text: str, i: int) -> Word | None:
        """The longest word starting at `i`; one `（以下簡稱…）` note inside the word is skipped."""
        node, found, note = self.root, None, None
        words, j = "", i
        while j < len(text):
            if (
                words
                and note is None
                and text.startswith(NOTE_OPEN, j)
                and (close := text.find("）", j)) >= 0
            ):
                note = (text[j + len(NOTE_OPEN) : close], words if None in node else "")
                j = close + 1
                continue
            node = node.get(text[j])
            if node is None:
                break
            words += text[j]
            j += 1
            if None in node:
                found = Word(j, node[None], words, note)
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
            tokens.append(Token(hit.kind, i, hit.end, hit.text, note=hit.note))
            i = hit.end
            continue
        i += 1
    return tokens

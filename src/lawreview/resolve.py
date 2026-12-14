import re
from dataclasses import dataclass

from .extract import SENTENCE_RE, Extractor, law_aliases
from .lex import NUM
from .parse import ArticleKey, Law, Line, Structure, article_label, to_int


def parent_law(law: Law, laws_by_name: dict[str, Law]) -> Law | None:
    """The law an enforcement act (X施行法) implements; its bare references may point there."""
    if not law.name.endswith("施行法"):
        return None
    base = law.name.removesuffix("施行法")
    part = re.fullmatch(r"(.+?法)(?:總則|.{1,2}編)", base)
    return laws_by_name.get(base) or (laws_by_name.get(part.group(1)) if part else None)


COUNT = "[二三四五六七八九十][一二三四五六七八九十]*"
ITEM_TAIL = rf"第({NUM})款(?:至第({NUM})款)?"
RELATIVE_TOKEN_RE = re.compile(
    rf"前({COUNT})([條項款])"
    rf"|([前次]條)(?:第({NUM})項)?(?:{ITEM_TAIL})?"
    rf"|([前同]項)(?:{ITEM_TAIL})?"
    rf"|前款|同款"
)
LAST_PARA_RE = re.compile(rf"(?:第({NUM})條(?:之({NUM}))?)?(?:第({NUM})|(前))項")
LAST_ITEM_RE = re.compile(
    rf"(?:第({NUM})條(?:之({NUM}))?)?(?:第({NUM})項|(前)項)?第({NUM})款"
)

# `第十三條第一項同款`: the item of that paragraph numbered like the one just cited; only the paragraph is checked.
# `第一項前二款`: the first items of that paragraph.
PARA_BEFORE_ITEM_RE = re.compile(rf"(?:(?:第{NUM}條(?:之{NUM})?)?第{NUM}|前)項$")

Target = tuple[ArticleKey, int, int]


def target_label(target: Target) -> str:
    key, para, item = target
    return (
        article_label(key)
        + (f"第{para}項" if para else "")
        + (f"第{item}款" if item else "")
    )


def _last_mention(
    regex: re.Pattern, prefix: str, key: ArticleKey, line: Line
) -> tuple[ArticleKey, int, int]:
    """Article, paragraph, item named last before `同項`/`同款`; the current position when none is named."""
    matches = list(regex.finditer(prefix))
    if not matches:
        return key, line.para, line.item
    g = matches[-1].groups()
    art = (to_int(g[0]), to_int(g[1]) if g[1] else 0) if g[0] else key
    if regex is LAST_PARA_RE:
        return art, to_int(g[2]) if g[2] else line.para - 1, 0
    if g[2]:
        para = to_int(g[2])
    elif g[3]:
        para = line.para - 1
    else:
        para = line.para if art == key else 0
    return art, para, to_int(g[4])


def _last_item(first: str | None, last: str | None) -> int:
    return to_int(last or first) if first else 0


def resolve_relative(
    token: str, prefix: str, key: ArticleKey, line: Line, order: list[ArticleKey]
) -> Target | None:
    """Concrete target of a relative reference, or None when it points before the first or after the last unit.
    `前二項` and other counted references check the farthest unit; a trailing item range checks its last item."""
    m = RELATIVE_TOKEN_RE.fullmatch(token)
    if m.group(1):
        count, unit = to_int(m.group(1)), m.group(2)
        if unit == "條":
            i = order.index(key) - count
            return (order[i], 0, 0) if i >= 0 else None
        if unit == "項":
            return (key, line.para - count, 0) if line.para > count else None
        if para := PARA_BEFORE_ITEM_RE.search(prefix):
            art, para_no, _ = _last_mention(LAST_PARA_RE, para.group(0), key, line)
            return (art, para_no, count) if para_no > 0 else None
        return (key, line.para, line.item - count) if line.item > count else None
    if m.group(3):
        i = order.index(key) + (-1 if m.group(3) == "前條" else 1)
        para = to_int(m.group(4)) if m.group(4) else 0
        return (order[i], para, _last_item(m.group(5), m.group(6))) if 0 <= i < len(order) else None
    if m.group(7) == "前項":
        return (key, line.para - 1, _last_item(m.group(8), m.group(9))) if line.para > 1 else None
    if m.group(7) == "同項":
        return _last_mention(LAST_PARA_RE, prefix, key, line)[:2] + (_last_item(m.group(8), m.group(9)),)
    if token == "前款":
        return (key, line.para, line.item - 1) if line.item > 1 else None
    if para := PARA_BEFORE_ITEM_RE.search(prefix):
        art, para_no, _ = _last_mention(LAST_PARA_RE, para.group(0), key, line)
        return (art, para_no, 0) if para_no > 0 else None
    return _last_mention(LAST_ITEM_RE, prefix, key, line)


def target_exists(
    target: Target, existing: set[ArticleKey], structure: Structure
) -> bool:
    """Paragraph and item are checked only when `structure` has the article; an item without a paragraph only in a single-paragraph article."""
    key, para, item = target
    if key not in existing:
        return False
    paras = structure.get(key)
    if not paras:
        return True
    if para > len(paras):
        return False
    if item and not para:
        if len(paras) > 1:
            return True
        para = 1
    return not item or item <= len(paras[para - 1])


@dataclass
class Resolved:
    src: ArticleKey
    kind: str
    text: str
    law: str | None
    target: Target | None
    historical: bool = False
    span: tuple[int, int, int] | None = None
    line_text: str = ""


def line_span(text: str, start: int, end: int) -> tuple[int, int, int]:
    """(line index, start, end) of a span of `text`, counted in the stripped line."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", start)
    line = text[line_start : len(text) if line_end < 0 else line_end]
    indent = len(line) - len(line.lstrip())
    shift = line_start + indent
    return text.count("\n", 0, start), start - shift, end - shift


def resolve_explicit(
    law: Law, extractor: Extractor, parent: Law | None = None
) -> list[Resolved]:
    """Explicit 第X條 references; `law` is None for this law, else the cited law's name as written."""
    existing = law.existing()
    resolved = []
    for src, article in law.articles.items():
        if article.deleted:
            continue
        for ref in extractor.refs(article.text):
            targets = list(dict.fromkeys((ref.start, ref.end)))
            subdivision = (ref.para, ref.item) if len(targets) == 1 else (0, 0)
            external = (
                None
                if ref.external in law_aliases(law.name)
                else ref.external
            )
            if not external and any(t not in existing for t in targets):
                if ref.fallback:
                    external = ref.fallback
                elif parent and all(t in parent.existing() for t in targets):
                    external = parent.name
            text = (external or "") + ref.text
            start, end = ref.span
            written = ref.written or ref.external
            if ref.external and external == ref.external and article.text.endswith(written, 0, start):
                start -= len(written)
            span = line_span(article.text, start, end)
            line_text = article.text.split("\n")[span[0]].strip()
            kind = (
                "internal"
                if not external
                else "authority"
                if ref.authority
                else "external"
            )
            resolved += [
                Resolved(src, kind, text, external, (t, *subdivision), ref.historical, span, line_text)
                for t in targets
            ]
    return resolved


def resolve_relative_refs(
    law: Law, articles: dict[ArticleKey, list[Line]], extractor: Extractor
) -> list[Resolved]:
    """前項・同項・前款・同款・前條・次條 resolved to concrete targets in this law."""
    existing = law.existing()
    order = sorted(articles)
    resolved = []
    for key, lines in articles.items():
        if key not in existing:
            continue
        for index, line in enumerate(lines):
            line_refs = None
            for sentence in SENTENCE_RE.finditer(line.text):
                for m in RELATIVE_TOKEN_RE.finditer(sentence.group(0)):
                    prefix = sentence.group(0)[: m.start()]
                    if m.group(0).startswith("同"):
                        line_refs = line_refs if line_refs is not None else extractor.refs(line.text)
                        position = sentence.start() + m.start()
                        prior = [r for r in line_refs if sentence.start() <= r.span[0] and r.span[1] <= position]
                        if prior and prior[-1].external:
                            continue
                    target = resolve_relative(m.group(0), prefix, key, line, order)
                    text = f"{m.group(0)}->{target_label(target) if target else 'none'}"
                    start = sentence.start() + m.start()
                    span = (index, start, start + len(m.group(0)))
                    resolved.append(
                        Resolved(key, "relative", text, None, target, False, span, line.text)
                    )
    return resolved


def law_index(laws: list[Law]) -> dict[str, Law]:
    """Law by each of its aliases; a current law wins over a repealed one of the same name."""
    index = {}
    for law in sorted(laws, key=lambda law: not law.repealed):
        for alias in law_aliases(law.name):
            index[alias] = law
    return index


def status(
    ref: Resolved,
    law: Law,
    structure: Structure,
    index: dict[str, Law],
    structures: dict[str, Structure],
) -> str | None:
    """None when the target exists and is in force; otherwise historical (old-version context, not an issue),
    unparsed (cited law unknown), target_missing, target_deleted, or not_in_force.
    `structure` is this law's, used for relative references; explicit ones use `structures` by pcode,
    which holds only laws whose HTML gives their paragraphs and items."""
    target_law = index.get(ref.law) if ref.law else law
    if target_law is None:
        return "unparsed"
    existing = target_law.existing()
    shape = structure if ref.kind == "relative" else structures.get(target_law.pcode, {})
    if ref.target and target_exists(ref.target, existing, shape):
        pending = (
            ref.target[0] in target_law.pending and ref.src not in law.pending_text
        )
        return "not_in_force" if pending and not ref.historical else None
    if ref.historical:
        return "historical"
    if (
        ref.target
        and ref.target[0] in target_law.articles
        and ref.target[0] not in existing
    ):
        return "target_deleted"
    return "target_missing"

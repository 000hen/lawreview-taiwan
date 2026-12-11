import argparse
import hashlib
import http.client
import json
import os
import shutil
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

from .extract import (
    RELATIVE_RE,
    Extractor,
    Resolved,
    known_law_names,
    law_index,
    parent_law,
    resolve_explicit,
    resolve_relative_refs,
    status,
)
from .parse import (
    Dataset,
    Law,
    Structure,
    article_label,
    load_zip,
    parse_html,
    structure_of,
)

HTML_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode={}"
USER_AGENT = "tw-law-lean/0.1 (cross-reference checker)"
FAILURES = {"target_missing", "target_deleted", "not_in_force"}


def ensure_zip(path: Path) -> None:
    if path.exists():
        return
    url = os.environ.get("LAW_ZIP_URL")
    if not url:
        sys.exit(f"{path} not found and LAW_ZIP_URL is not set")
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=300) as resp:
        path.write_bytes(resp.read())


def fetch_page(pcode: str) -> bytes:
    req = urllib.request.Request(
        HTML_URL.format(pcode), headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
    if b'class="law-article"' not in body or b'class="col-no"' not in body:
        raise ValueError("unexpected page content")
    return body


def cmd_fetch_html(args: argparse.Namespace) -> int:
    zip_path = Path(args.zip)
    ensure_zip(zip_path)
    out_dir = Path(args.dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = [
        law
        for law in load_zip(str(zip_path)).laws
        if not law.repealed
        and law.pcode
        and any(RELATIVE_RE.search(a.text) for a in law.articles.values())
    ]
    fetched = failed = 0
    with (out_dir / "errors.tsv").open("a", encoding="utf-8", newline="\n") as log:
        for law in targets:
            path = out_dir / f"{law.pcode}.html"
            if path.exists():
                continue
            if fetched + failed:
                time.sleep(args.delay)
            try:
                path.write_bytes(fetch_page(law.pcode))
                fetched += 1
            except (OSError, http.client.HTTPException, ValueError) as e:
                failed += 1
                log.write(
                    f"{time.strftime('%Y-%m-%dT%H:%M:%S')}\t{law.pcode}\t{law.name}\t{e}\n"
                )
                log.flush()
                if failed >= args.max_failures:
                    print("too many failures, stopping")
                    break
    print(f"targets={len(targets)} fetched={fetched} failed={failed}")
    return 0


Analysis = tuple[Dataset, dict[str, Law], list[tuple[Law, Structure, list[Resolved]]]]


def analyze(args: argparse.Namespace) -> Analysis:
    zip_path = Path(args.zip)
    ensure_zip(zip_path)
    dataset = load_zip(str(zip_path))
    laws = dataset.laws
    extractor = Extractor(known_law_names(laws))
    index = law_index(laws)
    by_name = {law.name: law for law in laws}
    results = []
    for law in laws:
        page = Path(args.html_dir) / f"{law.pcode}.html"
        articles = parse_html(page.read_text(encoding="utf-8")) if page.exists() else {}
        resolved = resolve_explicit(law, extractor, parent_law(law, by_name))
        if not law.repealed:
            resolved += resolve_relative_refs(law, articles, extractor)
        results.append((law, structure_of(articles), resolved))
    return dataset, index, results


def issue_id(pcode: str, article: str, kind: str, ref_text: str) -> str:
    return hashlib.sha1(f"{pcode}|{article}|{kind}|{ref_text}".encode()).hexdigest()


def issues_of(results, index: dict[str, Law]) -> list[dict]:
    issues = {}
    for law, structure, resolved in results:
        if law.repealed:
            continue
        for ref in sorted(resolved, key=lambda r: r.src):
            reason = status(ref, law, structure, index)
            if reason in (None, "historical"):
                continue
            article = article_label(ref.src)
            id_ = issue_id(law.pcode, article, ref.kind, ref.text)
            issues.setdefault(
                id_,
                {
                    "id": id_,
                    "pcode": law.pcode,
                    "law": law.name,
                    "article": article,
                    "kind": ref.kind,
                    "ref_text": ref.text,
                    "reason": reason,
                },
            )
    return sorted(issues.values(), key=lambda i: (i["pcode"], i["id"]))


def law_pages(results, index: dict[str, Law]) -> dict[str, dict]:
    """Per law: cross-law references grouped by the other law, outgoing and incoming."""
    pages: dict[str, dict] = {}

    def page(law: Law) -> dict:
        return pages.setdefault(
            law.pcode,
            {
                "pcode": law.pcode,
                "name": law.name,
                "repealed": law.repealed,
                "articles": len(law.articles),
                "outgoing": {},
                "incoming": {},
            },
        )

    for law, _, resolved in results:
        if law.repealed:
            continue
        page(law)
        for ref in resolved:
            target_law = index.get(ref.law) if ref.law else None
            if target_law is None or target_law is law or ref.target is None:
                continue
            link = {
                "article": article_label(ref.src),
                "kind": ref.kind,
                "ref_text": ref.text,
                "target": article_label(ref.target[0]),
            }
            out = page(law)["outgoing"].setdefault(
                target_law.pcode,
                {"pcode": target_law.pcode, "name": target_law.name, "refs": []},
            )
            out["refs"].append(link)
            inc = page(target_law)["incoming"].setdefault(
                law.pcode, {"pcode": law.pcode, "name": law.name, "refs": []}
            )
            inc["refs"].append(link)
    for p in pages.values():
        p["outgoing"] = sorted(p["outgoing"].values(), key=lambda g: g["pcode"])
        p["incoming"] = sorted(p["incoming"].values(), key=lambda g: g["pcode"])
    return pages


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def cmd_check(args: argparse.Namespace) -> int:
    dataset, index, results = analyze(args)
    snapshot = dataset.source_date.strftime("%Y-%m")
    out = Path(args.out) / snapshot
    issues = issues_of(results, index)
    write_json(
        out / "issues.json",
        {
            "snapshot": snapshot,
            "source_date": dataset.source_date.isoformat(),
            "issues": issues,
        },
    )
    laws_dir = out / "laws"
    if laws_dir.exists():
        shutil.rmtree(laws_dir)
    for pcode, data in law_pages(results, index).items():
        write_json(laws_dir / f"{pcode}.json", data)
    counts = Counter(i["reason"] for i in issues)
    with_html = sum(
        1 for law, structure, _ in results if structure and not law.repealed
    )
    print(
        f"laws={sum(not law.repealed for law in dataset.laws)} with_html={with_html} {dict(sorted(counts.items()))} -> {out}"
    )
    return 1 if any(i["reason"] in FAILURES for i in issues) else 0


def cmd_diff(args: argparse.Namespace) -> int:
    def ids(folder: str) -> set[str]:
        data = json.loads((Path(folder) / "issues.json").read_text(encoding="utf-8"))
        return {i["id"] for i in data["issues"]}

    old, new = ids(args.old), ids(args.new)
    added, resolved = sorted(new - old), sorted(old - new)
    result = {
        "added": added,
        "resolved": resolved,
        "counts": {"added": len(added), "resolved": len(resolved)},
    }
    if args.out:
        write_json(Path(args.out), result)
    else:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tw_law_lean")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_inputs(p):
        p.add_argument("--zip", default="data/law.zip")
        p.add_argument("--html-dir", default="data/html")

    check = sub.add_parser("check")
    add_inputs(check)
    check.add_argument("--out", default="data/snapshots")
    check.set_defaults(func=cmd_check)
    diff = sub.add_parser("diff")
    diff.add_argument("old")
    diff.add_argument("new")
    diff.add_argument("--out")
    diff.set_defaults(func=cmd_diff)
    fetch = sub.add_parser("fetch-html")
    fetch.add_argument("--zip", default="data/law.zip")
    fetch.add_argument("--dir", default="data/html")
    fetch.add_argument("--delay", type=float, default=1.5)
    fetch.add_argument("--max-failures", type=int, default=20)
    fetch.set_defaults(func=cmd_fetch_html)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

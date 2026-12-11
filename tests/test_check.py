import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tw_law_lean.cli import main  # noqa: E402
from tw_law_lean.extract import Extractor, known_law_names, law_index, resolve_explicit, resolve_relative, resolve_relative_refs, status  # noqa: E402
from tw_law_lean.parse import Article, Law, article_label, parse_article_no, parse_html, parse_xml, pending_articles, structure_of, to_int  # noqa: E402
from datetime import date  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "laws.xml"


def load_fixture():
    laws = parse_xml(FIXTURE.read_bytes()).laws
    return {law.name: law for law in laws}, Extractor(known_law_names(laws))


def findings(law, resolved, index, structure=None):
    rows = [(article_label(r.src), r.text, status(r, law, structure or {}, index)) for r in resolved]
    return sorted(row for row in rows if row[2])


class NumberTest(unittest.TestCase):
    def test_chinese_numerals(self):
        cases = {"一": 1, "十": 10, "十五": 15, "二十": 20, "一百零一": 101, "七百五十六": 756,
                 "一千零七十七": 1077, "一百十二": 112, "１２": 12, "7": 7}
        for text, value in cases.items():
            self.assertEqual(to_int(text), value, text)

    def test_article_numbers(self):
        self.assertEqual(parse_article_no("第 101-1 條"), (101, 1))
        self.assertEqual(parse_article_no("第 5 條"), (5, 0))
        self.assertEqual(parse_article_no("28"), (28, 0))


class PendingTest(unittest.TestCase):
    keys = [(1, 0), (5, 0), (6, 0), (6, 1), (7, 0)]

    def pending(self, note, effective="99991231"):
        return pending_articles(effective, note, self.keys, date(2026, 11, 27))

    def test_added_articles_await_a_date(self):
        note = "1.一百十年一月一日增訂之第 6-1  條條文施行日期，由行政院定之。\n2.一百十二年修正第 1 條，自公布日施行。"
        self.assertEqual(self.pending(note), ({(6, 1)}, set()))

    def test_amended_articles_are_only_pending_text(self):
        note = "一百十四年六月二十七日修正第 5、6 條條文，除第 5  條第 1  項第 5\n款自一百十五年一月一日施行外；其餘條文施行日期，由行政院定之。"
        self.assertEqual(self.pending(note), (set(), {(5, 0), (6, 0)}))

    def test_whole_law_and_dated_clauses(self):
        self.assertEqual(self.pending("施行日期以命令定之。")[0], set(self.keys))
        self.assertEqual(self.pending("一百十五年九月十一日制定之第 1～6  條條文，自公布後六個月施行。")[0], {(1, 0), (5, 0), (6, 0)})
        self.assertEqual(self.pending("一百十五年一月一日增訂第 7 條，自公布後三個月施行。")[0], set())
        self.assertEqual(self.pending("施行日期以命令定之。", effective="20260101"), (set(), set()))


class ExtractTest(unittest.TestCase):
    def setUp(self):
        self.laws, self.extractor = load_fixture()

    def refs(self, text):
        return [(r.start, r.end, r.external) for r in self.extractor.refs(text)]

    def test_branch_article(self):
        self.assertEqual(self.refs("依第一百零一條之一規定"), [((101, 1), (101, 1), None)])

    def test_numeric_suffix_is_not_branch(self):
        self.assertEqual(self.refs("併計第五條之三十億元限額"), [((5, 0), (5, 0), None)])

    def test_range(self):
        self.assertEqual(self.refs("第三條至第五條"), [((3, 0), (5, 0), None)])

    def test_external_chain(self):
        self.assertEqual(
            self.refs("依民法第一百八十四條、第一百八十五條處理"),
            [((184, 0), (184, 0), "民法"), ((185, 0), (185, 0), "民法")],
        )

    def test_internal_marker_after_external(self):
        self.assertEqual(self.refs("依民法第一條及本法第二條"), [((1, 0), (1, 0), "民法"), ((2, 0), (2, 0), None)])

    def test_findings(self):
        law = self.laws["測試法"]
        resolved = resolve_explicit(law, self.extractor)
        self.assertEqual(
            findings(law, resolved, law_index(list(self.laws.values()))),
            sorted([
                ("第1條", "民法第一千條", "target_missing"),
                ("第2條", "第三條至第五條", "target_deleted"),
                ("第2條", "第九條", "target_missing"),
                ("第4條", "第三條", "target_deleted"),
                ("第4條", "某某辦法第三條", "unparsed"),
                ("第5條", "民法第七百條", "target_missing"),
                ("第5條", "第六條", "not_in_force"),
                ("第101條之1", "第七條", "historical"),
            ]),
        )

    def test_kinds(self):
        law = self.laws["測試法"]
        kinds = {(article_label(r.src), r.text): r.kind for r in resolve_explicit(law, self.extractor)}
        self.assertEqual(kinds[("第1條", "民法第一千條")], "authority")
        self.assertEqual(kinds[("第1條", "第二條")], "internal")
        self.assertEqual(kinds[("第2條", "民法第一百八十四條")], "external")
        for text in ("本施行法依民法第九條之規定制定之。", "依民法第九條規定制定本條例。"):
            self.assertTrue(self.extractor.refs(text)[0].authority, text)
        self.assertFalse(self.extractor.refs("本法施行前依民法第九條核准者，仍有效。")[0].authority)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.zip = self.dir / "law.zip"
        with zipfile.ZipFile(self.zip, "w") as z:
            z.write(FIXTURE, "FalV.xml")

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, out: Path) -> int:
        return main(["check", "--zip", str(self.zip), "--html-dir", str(self.dir / "html"), "--out", str(out)])

    def read(self, path: Path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_issues_contract(self):
        self.assertEqual(self.check(self.dir / "a"), 1)
        data = self.read(self.dir / "a" / "2026-11" / "issues.json")
        self.assertEqual((data["snapshot"], data["source_date"]), ("2026-11", "2026-11-27"))
        self.assertEqual(set(data), {"snapshot", "source_date", "issues"})
        for issue in data["issues"]:
            self.assertEqual(set(issue), {"id", "pcode", "law", "article", "kind", "ref_text", "reason"})
            self.assertIn(issue["reason"], {"target_missing", "target_deleted", "not_in_force", "unparsed"})
        self.assertNotIn("舊法", {i["law"] for i in data["issues"]})
        reasons = {(i["article"], i["ref_text"]): i["reason"] for i in data["issues"]}
        self.assertEqual(reasons[("第2條", "第三條至第五條")], "target_deleted")
        self.assertEqual(reasons[("第5條", "第六條")], "not_in_force")
        self.assertNotIn(("第101條之1", "第七條"), reasons)

    def test_law_pages(self):
        self.check(self.dir / "a")
        laws = self.dir / "a" / "2026-11" / "laws"
        own, civil = self.read(laws / "Z0000001.json"), self.read(laws / "Z0000002.json")
        self.assertEqual([g["name"] for g in own["outgoing"]], ["民法", "舊法"])
        self.assertEqual([r["target"] for r in own["outgoing"][0]["refs"]], ["第1000條", "第184條", "第185條", "第700條"])
        self.assertEqual(own["outgoing"][0]["refs"][0]["kind"], "authority")
        self.assertEqual(civil["incoming"][0]["pcode"], "Z0000001")
        self.assertEqual(civil["incoming"][0]["refs"], own["outgoing"][0]["refs"])

    def test_ids_stable_and_diff_of_same_input_empty(self):
        self.check(self.dir / "a")
        self.check(self.dir / "b")
        a, b = self.dir / "a" / "2026-11", self.dir / "b" / "2026-11"
        self.assertEqual((a / "issues.json").read_bytes(), (b / "issues.json").read_bytes())
        main(["diff", str(a), str(b), "--out", str(self.dir / "diff.json")])
        self.assertEqual(self.read(self.dir / "diff.json"), {"added": [], "resolved": [], "counts": {"added": 0, "resolved": 0}})

    def test_diff_added_and_resolved(self):
        self.check(self.dir / "a")
        a = self.dir / "a" / "2026-11"
        data = self.read(a / "issues.json")
        gone, kept = data["issues"][0], data["issues"][1:]
        new = self.dir / "new"
        new.mkdir()
        new_issue = dict(gone, id="f" * 40)
        (new / "issues.json").write_text(json.dumps(dict(data, issues=kept + [new_issue])), encoding="utf-8")
        main(["diff", str(a), str(new), "--out", str(self.dir / "diff.json")])
        diff = self.read(self.dir / "diff.json")
        self.assertEqual((diff["added"], diff["resolved"]), (["f" * 40], [gone["id"]]))
        self.assertEqual(diff["counts"], {"added": 1, "resolved": 1})


RELATIVE_FIXTURE = ROOT / "tests" / "fixtures" / "relative.html"


class RelativeTest(unittest.TestCase):
    def setUp(self):
        self.articles = parse_html(RELATIVE_FIXTURE.read_text(encoding="utf-8"))
        self.law = Law("相對法", "Z0000009", False, {
            key: Article(key, "\n".join(line.text for line in lines), lines[0].text == "（刪除）")
            for key, lines in self.articles.items()
        })

    def test_structure(self):
        structure = structure_of(self.articles)
        self.assertEqual(structure[(1, 0)], [[0, 0]])
        self.assertEqual(structure[(2, 0)], [[], []])
        self.assertEqual(structure[(5, 0)], [[2], []])

    def test_continuation_line_keeps_position(self):
        line = self.articles[(5, 0)][4]
        self.assertEqual((line.text, line.para, line.item, line.sub), ("續行段落。", 1, 1, 2))

    def test_same_item_after_previous_paragraph_item(self):
        line = self.articles[(2, 0)][1]
        target = resolve_relative("同款", "依前項第二款規定，並依", (2, 0), line, sorted(self.articles))
        self.assertEqual(target, ((2, 0), 1, 2))

    def test_relative_findings(self):
        _, extractor = load_fixture()
        resolved = resolve_relative_refs(self.law, self.articles, extractor)
        self.assertEqual(
            findings(self.law, resolved, {}, structure_of(self.articles)),
            sorted([
                ("第3條", "前項->none", "target_missing"),
                ("第3條", "次條->第4條", "target_deleted"),
                ("第5條", "前款->none", "target_missing"),
                ("第5條", "同款->第5條第1項第3款", "target_missing"),
                ("第5條", "次條->none", "target_missing"),
            ]),
        )


if __name__ == "__main__":
    unittest.main()

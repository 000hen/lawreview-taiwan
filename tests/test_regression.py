"""Excerpts of real article text (2026-11 dataset) with hand-checked extraction results.

Each case was a false positive or a tricky pattern found while reviewing issues; add a case
here before changing a rule in rules/ or relative/.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from lawreview.extract import Extractor  # noqa: E402
from lawreview.parse import Line  # noqa: E402
from lawreview.relative import resolve_relative  # noqa: E402

KNOWN_NAMES = [
    "刑法", "中華民國刑法", "陸海空軍刑法", "民法", "公職人員選舉罷免法", "刑事訴訟法",
    "公司法", "社會救助法", "交通部組織法", "民用航空法", "幼兒教育及照顧法",
    "憲法增修條文", "醫療法", "存款保險條例", "教師法",
    "毒品危害防制條例", "兒童及少年性剝削防制條例", "所得稅法", "有限合夥法", "個人資料保護法", "醫事人員人事條例",
    "證券交易法", "行政訴訟法", "公務人員退休資遣撫卹法", "公務人員退休資遣撫卹法施行細則", "交通部中央氣象局組織條例",
]

# (source, text, [(ref text, law named, fallback law, historical, authority)])
EXPLICIT_CASES = [
    (
        "陸海空軍刑法 §76: list items under a lead-in naming 刑法",
        "現役軍人犯刑法下列之罪者，除本法另有規定外，依各該規定處罰：\n"
        "一、外患罪章第一百零九條至第一百十二條之罪。\n"
        "三、故意犯公共危險罪章第一百七十三條至第一百七十七條、第一百八十五條之一之罪。\n"
        "前項各罪，特別法另有規定者，從其規定。",
        [
            ("第一百零九條至第一百十二條", None, "刑法", False, False),
            ("第一百七十三條至第一百七十七條", None, "刑法", False, False),
            ("第一百八十五條之一", None, "刑法", False, False),
        ],
    ),
    (
        "中華民國九十六年罪犯減刑條例 §3: 、-list keeps the law name",
        "二、公職人員選舉罷免法第八十七條、第八十七條之一、第八十七條之二第一項後段、第二項、"
        "第九十一條第一項及第九十一條之一第一項之罪。",
        [
            ("第八十七條", "公職人員選舉罷免法", None, False, False),
            ("第八十七條之一", "公職人員選舉罷免法", None, False, False),
            ("第八十七條之二第一項", "公職人員選舉罷免法", None, False, False),
            ("第九十一條第一項", "公職人員選舉罷免法", None, False, False),
            ("第九十一條之一第一項", "公職人員選舉罷免法", None, False, False),
        ],
    ),
    (
        "證券交易法 §22: a law mentioned as a whole is only a fallback",
        "已依本法發行股票之公司，於依公司法之規定發行新股時，除依第四十三條之六第一項及第二項規定辦理者外，仍應依前項規定辦理。",
        [("第四十三條之六第一項", None, "公司法", False, False)],
    ),
    (
        "全民健康保險法 §49: law name before a comma is only a fallback",
        "符合社會救助法規定之低收入戶成員就醫時，依第四十三條及第四十七條規定應自行負擔之費用，由中央社政主管機關編列預算補助。",
        [
            ("第四十三條", None, "社會救助法", False, False),
            ("第四十七條", None, "社會救助法", False, False),
        ],
    ),
    (
        "交通部民用航空局組織條例 §1: authority clause citing two laws",
        "本條例依交通部組織法第十四條及民用航空法第三條規定制定之。",
        [
            ("第十四條", "交通部組織法", None, False, True),
            ("第三條", "民用航空法", None, False, True),
        ],
    ),
    (
        "國民大會同意權行使法 §2: chained paragraphs keep the law name",
        "國民大會依憲法增修條文第十三條第一項、第十四條第二項、第十五條第二項規定，就總統提名之左列人員行使同意權：",
        [
            ("第十三條第一項", "憲法增修條文", None, False, False),
            ("第十四條第二項", "憲法增修條文", None, False, False),
            ("第十五條第二項", "憲法增修條文", None, False, False),
        ],
    ),
    (
        "所得稅法 §114-1: 行為時 marks the old version",
        "中華民國一百零六年十二月三十一日以前，營利事業依行為時第六十六條之一至第六十六條之四規定應設置股東可扣抵稅額帳戶而不設置者，處三千元以上七千五百元以下罰鍰。",
        [("第六十六條之一至第六十六條之四", None, None, True, False)],
    ),
    (
        "民法債編施行法 §36: effective-date clause",
        "中華民國八十八年四月二十一日修正公布之民法債編修正條文及本施行法修正條文，自八十九年五月五日施行。但民法第一百六十六條之一施行日期，由行政院會同司法院另定之。",
        [("第一百六十六條之一", "民法", None, True, False)],
    ),
    (
        "刑事訴訟法施行法 §7-6: the law carries past ；",
        "中華民國九十八年六月十二日修正通過之刑事訴訟法第二百五十三條之二、第四百四十九條，自九十八年九月一日施行；第九十三條自九十九年一月一日施行。",
        [
            ("第二百五十三條之二", "刑事訴訟法", None, True, False),
            ("第四百四十九條", "刑事訴訟法", None, True, False),
            ("第九十三條", None, "刑事訴訟法", True, False),
        ],
    ),
    (
        "專利法 §151: transitional clause naming provisions that apply only after an amendment",
        "第二十二條第三項第二款、第一百二十條準用第二十二條第三項第二款、第一百二十一條第一項有關物品之部分設計、第一百二十一條第二項、第一百二十二條第三項第一款、第一百二十七條、第一百二十九條第二項規定，於本法中華民國一百年十一月二十九日修正之條文施行後，提出之專利申請案，始適用之。",
        [
            ("第二十二條第三項第二款", None, None, True, False),
            ("第一百二十條", None, None, True, False),
            ("第二十二條第三項第二款", None, None, True, False),
            ("第一百二十一條第一項", None, None, True, False),
            ("第一百二十一條第二項", None, None, True, False),
            ("第一百二十二條第三項第一款", None, None, True, False),
            ("第一百二十七條", None, None, True, False),
            ("第一百二十九條第二項", None, None, True, False),
        ],
    ),
    (
        "教保服務人員條例 §3: known law name before an abbreviation note",
        "本條例所稱教保服務人員，指幼兒教育及照顧法（以下簡稱幼照法）第三條第五款所定提供教保服務之園長、教師、教保員及助理教保員。",
        [("第三條第五款", "幼兒教育及照顧法", None, False, False)],
    ),
    (
        "醫療法 §113: 醫療法人 is not a citation of 醫療法",
        "醫療法人違反第三十四條第二項、第三十五條第一項或第四十條之規定者，中央主管機關得處新臺幣一萬元以上十萬元以下罰鍰。",
        [
            ("第三十四條第二項", None, "醫療法", False, False),
            ("第三十五條第一項", None, "醫療法", False, False),
            ("第四十條", None, "醫療法", False, False),
        ],
    ),
    (
        "日據時代…處理條例 §10: 之三十億元 is an amount, not a branch article",
        "併計第五條之三十億元限額。",
        [("第五條", None, None, False, False)],
    ),
    (
        "行政院金融重建基金設置及管理條例 §4: 該條例 is the law cited just before",
        "存保公司依存款保險條例第十五條第一項、第十七條第二項前段規定辦理時，得申請運用本基金，"
        "不受該條例第九條有關最高保額及第十五條第二項、第十七條第二項但書有關成本應小於現金賠付之損失之限制。",
        [
            ("第十五條第一項", "存款保險條例", None, False, False),
            ("第十七條第二項", "存款保險條例", None, False, False),
            ("第九條", "存款保險條例", None, False, False),
            ("第十五條第二項", "存款保險條例", None, False, False),
            ("第十七條第二項", "存款保險條例", None, False, False),
        ],
    ),
    (
        "公務人員任用法 §33-1: 該條例 naming a law outside the dataset stays unresolved",
        "中華民國八十年十一月一日公布之技術人員任用條例（以下簡稱該條例）廢止後，原依該條例銓敘審定有案之人員，"
        "除適用醫事人員人事條例規定辦理改任者外，依下列規定辦理：\n"
        "一、原依該條例第五條第一項規定銓敘審定有案之人員，改依本法任用。",
        [("第五條第一項", "該條例", None, False, False)],
    ),
    (
        "威權統治時期國家不法行為被害者權利回復條例 §6: a 標準 outside the dataset is not this law",
        "但依戒嚴時期不當叛亂暨匪諜審判案件補償金核發標準第二條第二項及第四條受有增加之補償者，不再增給。",
        [
            ("第二條第二項", "戒嚴時期不當叛亂暨匪諜審判案件補償金核發標準", None, False, False),
            ("第四條", "戒嚴時期不當叛亂暨匪諜審判案件補償金核發標準", None, False, False),
        ],
    ),
    (
        "銀行業戰前存款放款清償條例 §9: an unknown name longer than twelve characters keeps its start",
        "本條例公布後銀行業存款放款之清償，不適用復員後辦理民事訴訟補充條例第十二條之規定。",
        [("第十二條", "復員後辦理民事訴訟補充條例", None, False, False)],
    ),
    (
        "交通部中央氣象局附屬氣象測報機構組織通則 §1: a name split by an abbreviation note",
        "本通則依交通部中央氣象局（以下簡稱本局）組織條例第十四條規定制定之。",
        [("第十四條", "交通部中央氣象局組織條例", None, False, True)],
    ),
    (
        "公務人員個人專戶制退休資遣撫卹法 §17: a known name, its note, then 施行細則",
        "出具為終生無工作能力證明之相關作業方式，適用公務人員退休資遣撫卹法（以下簡稱退撫法）施行細則第十七條規定。",
        [("第十七條", "公務人員退休資遣撫卹法施行細則", None, False, False)],
    ),
    (
        "金融科技發展與創新實驗條例 §26: 同法 before a comma is still the fallback",
        "六、證券交易法第一百七十五條第一項有關違反同法第十八條第一項、第四十四條第一項規定，"
        "或第一百七十七條第一項有關違反同法第四十五條第二項規定。",
        [
            ("第一百七十五條第一項", "證券交易法", None, False, False),
            ("第十八條第一項", "證券交易法", None, False, False),
            ("第四十四條第一項", "證券交易法", None, False, False),
            ("第一百七十七條第一項", None, "證券交易法", False, False),
            ("第四十五條第二項", "證券交易法", None, False, False),
        ],
    ),
    (
        "行政訴訟法施行法 §22: 舊法 is the law before the amendment",
        "於修正行政訴訟法施行前已繫屬於高等行政法院，而於修正行政訴訟法施行後尚未終結之上訴或抗告事件，"
        "除舊法第二百三十五條之一規定外，適用舊法及修正行政訴訟法第二百六十三條之四規定。",
        [
            ("第二百三十五條之一", "舊法", None, True, False),
            ("第二百六十三條之四", "行政訴訟法", None, True, False),
        ],
    ),
]

SAME_LAW_CASES = [
    (
        "外役監條例 §4: 同條例 after a law named without an article",
        "六、犯兒童及少年性剝削防制條例第三十三條第一項犯同條第三項之罪。\n七、犯毒品危害防制條例之罪。但犯同條例第十條、第十一條者，不在此限。",
        [("第三十三條第一項", "兒童及少年性剝削防制條例"), ("第十條", "毒品危害防制條例"), ("第十一條", "毒品危害防制條例")],
    ),
    (
        "產業創新條例 §23-1: 同法 is the law named last, not the law cited last",
        "依有限合夥法第十五條規定設立者，由合夥人依所得稅法規定徵免所得稅，合夥人為個人者，不適用同法第十五條第四項規定。",
        [("第十五條", "有限合夥法"), ("第十五條第四項", "所得稅法")],
    ),
    (
        "促進轉型正義條例 §16: 該法 after a whole-law mention",
        "依刑事訴訟法第二百四十五條規定辦理之調查，涉及個人資料保護法所定個人資料之使用者，視為符合該法第十六條第二款。",
        [("第二百四十五條", "刑事訴訟法"), ("第十六條第二款", "個人資料保護法")],
    ),
    (
        "產業創新條例 §23-1: 同法 after 本條例, with the law named earlier",
        "應依所得稅法第七十一條第一項規定期限內辦理結算，不適用同法第三十九條第一項但書虧損扣除、本條例及其他法律有關租稅優惠之規定，"
        "並免依同法第六十六條之九未分配盈餘加徵營利事業所得稅",
        [("第七十一條第一項", "所得稅法"), ("第三十九條第一項", "所得稅法"), ("第六十六條之九", "所得稅法")],
    ),
]

# (source, text defining abbreviations elsewhere in the law, text, [(ref text, law, written name)])
ABBREVIATION_CASES = [
    (
        "教保服務人員條例 §14: 幼照法 defined in §3",
        "本條例所稱教保服務人員，指幼兒教育及照顧法（以下簡稱幼照法）第三條第五款所定提供教保服務之園長。",
        "三、有幼照法第二十三條各款、第二十五條第一項第一款情形。\n"
        "五、有教師法第十四條第一項各款、第十九條第一項第一款情形。",
        [
            ("第二十三條", "幼兒教育及照顧法", "幼照法"),
            ("第二十五條第一項第一款", "幼兒教育及照顧法", "幼照法"),
            ("第十四條第一項", "教師法", None),
            ("第十九條第一項第一款", "教師法", None),
        ],
    ),
    (
        "教保服務人員條例 §3: the abbreviation inside its own note is not a mention",
        "",
        "本條例所稱教保服務人員，指幼兒教育及照顧法（以下簡稱幼照法）第三條第五款所定提供教保服務之園長。",
        [("第三條第五款", "幼兒教育及照顧法", None)],
    ),
    (
        "公務人員個人專戶制退休資遣撫卹法 §20, §30: 退撫法施行細則 and 及其施行細則",
        "適用公務人員退休資遣撫卹法（以下簡稱退撫法）施行細則第十七條規定。",
        "其辦理程序適用退撫法施行細則第十八條有關規定。\n"
        "適用退撫法第三十二條及其施行細則第三十二條規定。",
        [
            ("第十八條", "公務人員退休資遣撫卹法施行細則", "退撫法施行細則"),
            ("第三十二條", "公務人員退休資遣撫卹法", "退撫法"),
            ("第三十二條", "公務人員退休資遣撫卹法施行細則", "其施行細則"),
        ],
    ),
]

# (source, text, [(ref text, paragraph, item)])
SUBDIVISION_CASES = [
    (
        "證人保護法 §2: paragraph and item of each cited article",
        "十、公職人員選舉罷免法第八十八條第一項、第八十九條第一項、第二項、第九十條之一第一項、"
        "第九十一條第一項第一款或第九十一條之一第一項之罪。",
        [
            ("第八十八條第一項", 1, 0),
            ("第八十九條第一項", 1, 0),
            ("第九十條之一第一項", 1, 0),
            ("第九十一條第一項第一款", 1, 1),
            ("第九十一條之一第一項", 1, 0),
        ],
    ),
    (
        "教保服務人員條例 §3: item without paragraph",
        "指幼兒教育及照顧法（以下簡稱幼照法）第三條第五款所定提供教保服務之園長。",
        [("第三條第五款", 0, 5)],
    ),
]

# (source, token, sentence prefix, citing article, line, expected target)
RELATIVE_CASES = [
    (
        "原住民身分法 §3: 同款 after 前項第二款",
        "同款", "依前項第二款規定取得原住民身分者，其子女從其姓者，應依", (3, 0), Line("", 2, 0, 0),
        ((3, 0), 1, 2),
    ),
    (
        "遠洋漁業條例 §38: 同款 of another article's paragraph",
        "同款", "遠洋漁業相關業者三年內有第一項第一款或第二款所列第十三條第一項", (38, 0), Line("", 6, 0, 0),
        ((13, 0), 1, 0),
    ),
    (
        "投資經營非我國籍漁船管理條例 §10: 同款 of another article's paragraph",
        "同款", "中華民國人最近三年內違反第八條第一項", (10, 0), Line("", 3, 0, 0),
        ((8, 0), 1, 0),
    ),
    (
        "原住民身分法 §5: 同項 after 前項 is the previous paragraph",
        "同項第一款", "依前項第三款規定喪失原住民身分，且無", (5, 0), Line("", 2, 0, 0),
        ((5, 0), 1, 1),
    ),
    (
        "原住民身分法 §5: 前二條 reaches two articles back",
        "前二條", "依", (5, 0), Line("", 1, 1, 0),
        ((3, 0), 0, 0),
    ),
    (
        "就業服務法 §12: 前兩項 is a counted reference like 前二項",
        "前兩項", "", (12, 0), Line("", 3, 0, 0),
        ((12, 0), 1, 0),
    ),
    (
        "社會秩序維護法 §10: 前兩條",
        "前兩條", "除依", (10, 0), Line("", 1, 0, 0),
        ((8, 0), 0, 0),
    ),
    (
        "法院組織法 §66-3: 前項前二款 are the first items of the previous paragraph",
        "前二款", "檢察事務官處理前項", (66, 3), Line("", 2, 0, 0),
        ((66, 3), 1, 2),
    ),
    (
        "公教人員保險法 §48: 第一項前二款",
        "前二款", "第一項", (48, 0), Line("", 5, 0, 0),
        ((48, 0), 1, 2),
    ),
    (
        "證券投資人及期貨交易人保護法 §18: 前項第一款至第三款 checks the last item",
        "前項第一款至第三款", "", (18, 0), Line("", 2, 0, 0),
        ((18, 0), 1, 3),
    ),
    (
        "著作權集體管理團體條例 §5: 前條 is the inserted §4-1, which has no such item",
        "前條第一項第二款至第五款", "應檢附著作財產權人名冊及", (5, 0), Line("", 1, 0, 0),
        ((4, 1), 1, 5),
    ),
    (
        "銀行法 §108: 前三項 inside the items of the first paragraph",
        "前三項", "從事於其他與", (108, 0), Line("", 1, 4, 0),
        None,
    ),
    (
        "牙體技術師法 §56: 前二項 in the second paragraph",
        "前二項", "", (56, 0), Line("", 2, 0, 0),
        None,
    ),
]


class RegressionTest(unittest.TestCase):
    def test_explicit(self):
        extractor = Extractor(KNOWN_NAMES)
        for source, text, expected in EXPLICIT_CASES:
            with self.subTest(source):
                actual = [
                    (r.text, r.external, r.fallback, r.historical, r.authority)
                    for r in extractor.for_law(text).refs(text)
                ]
                self.assertEqual(actual, expected)

    def test_same_law(self):
        extractor = Extractor(KNOWN_NAMES)
        for source, text, expected in SAME_LAW_CASES:
            with self.subTest(source):
                self.assertEqual([(r.text, r.external) for r in extractor.refs(text)], expected)

    def test_abbreviation(self):
        for source, definition, text, expected in ABBREVIATION_CASES:
            with self.subTest(source):
                extractor = Extractor(KNOWN_NAMES).for_law(definition + "\n" + text)
                actual = [(r.text, r.external, r.written) for r in extractor.refs(text)]
                self.assertEqual(actual, expected)

    def test_subdivision(self):
        extractor = Extractor(KNOWN_NAMES)
        for source, text, expected in SUBDIVISION_CASES:
            with self.subTest(source):
                actual = [(r.text, r.para, r.item) for r in extractor.refs(text)]
                self.assertEqual(actual, expected)

    def test_relative(self):
        for source, token, prefix, key, line, expected in RELATIVE_CASES:
            with self.subTest(source):
                ends = {key, expected[0]} if expected else {key}
                lo, hi = min(ends)[0], max(ends)[0]
                order = sorted(ends | {(n, 0) for n in range(lo, hi + 1)})
                self.assertEqual(resolve_relative(token, prefix, key, line, order), expected)


if __name__ == "__main__":
    unittest.main()

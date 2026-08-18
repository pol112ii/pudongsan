"""개발자용 단위 테스트.

    python -m unittest discover -s tests -v

사용자용 점검은 `python -m cheongyak --selftest` 입니다.
이 파일은 그 점검이 다루지 않는 세부 경계값을 확인합니다.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cheongyak.blogpost import _markdown_to_html, build_post  # noqa: E402
from cheongyak.collector import Collector  # noqa: E402
from cheongyak.config import Config  # noqa: E402
from cheongyak.korean import josa, with_josa  # noqa: E402
from cheongyak.models import (  # noqa: E402
    STATUS_CLOSED,
    STATUS_OPEN,
    STATUS_UNKNOWN,
    STATUS_UPCOMING,
    STATUS_WAITING_RESULT,
    HouseType,
    Notice,
    fmt_month,
    fmt_range,
    fmt_won,
    to_date,
)
from cheongyak.report import build_csv, build_summary  # noqa: E402
from cheongyak.search import parse_query, search  # noqa: E402
from cheongyak.textwidth import ljust, truncate, width  # noqa: E402

TODAY = dt.date(2026, 8, 18)


def make_notice(**overrides) -> Notice:
    raw = {
        "HOUSE_MANAGE_NO": "1", "PBLANC_NO": "1",
        "HOUSE_NM": "테스트 아파트",
        "SUBSCRPT_AREA_CODE_NM": "서울",
        "HSSPLY_ADRES": "서울특별시 서초구 반포동 1",
        "TOT_SUPLY_HSHLDCO": "100",
        "RCRIT_PBLANC_DE": "2026-08-01",
    }
    raw.update(overrides)
    return Notice.from_raw(raw, "APT")


class KoreanParticleTest(unittest.TestCase):
    def test_batchim(self):
        self.assertEqual(josa("원베일리", "은"), "는")
        self.assertEqual(josa("포레온", "은"), "은")
        self.assertEqual(josa("자이", "이"), "가")
        self.assertEqual(josa("포레온", "이"), "이")

    def test_digits_and_latin(self):
        self.assertEqual(with_josa("A2블록", "은"), "A2블록은")
        self.assertEqual(with_josa("3차", "은"), "3차는")

    def test_ro_uses_ril_exception(self):
        # 'ㄹ' 받침 뒤에는 '으로'가 아니라 '로'
        self.assertEqual(josa("서울", "으로"), "로")
        self.assertEqual(josa("인천", "으로"), "으로")
        self.assertEqual(josa("송도", "으로"), "로")


class TextWidthTest(unittest.TestCase):
    def test_width(self):
        self.assertEqual(width("abc"), 3)
        self.assertEqual(width("서울"), 4)
        self.assertEqual(width("서울시2"), 7)  # 한글 3자(6) + 숫자 1자

    def test_ljust_aligns_by_display_width(self):
        rows = [ljust("1순위(해당지역)", 20), ljust("2순위", 20)]
        self.assertEqual(len({width(r) for r in rows}), 1)

    def test_truncate(self):
        self.assertEqual(truncate("서울특별시", 10), "서울특별시")
        self.assertTrue(width(truncate("서울특별시 서초구 반포동 1-3", 12)) <= 12)


class ValueParsingTest(unittest.TestCase):
    def test_date_formats(self):
        for text in ("2026-08-18", "20260818", "2026.08.18", "2026/08/18",
                     "2026-08-18T00:00:00"):
            self.assertEqual(to_date(text), dt.date(2026, 8, 18), text)

    def test_bad_dates(self):
        for text in ("", None, "미정", "0000-00-00", "2026-13-45"):
            self.assertIsNone(to_date(text), repr(text))

    def test_money(self):
        self.assertEqual(fmt_won(78000), "7억 8,000만원")
        self.assertEqual(fmt_won(10000), "1억원")
        self.assertEqual(fmt_won(0), "-")
        self.assertEqual(fmt_won(None), "-")

    def test_month(self):
        self.assertEqual(fmt_month("202812"), "2028년 12월")
        self.assertEqual(fmt_month("2028-12"), "2028년 12월")
        self.assertEqual(fmt_month(""), "-")

    def test_range(self):
        start, end = dt.date(2026, 8, 1), dt.date(2026, 8, 3)
        self.assertIn("~", fmt_range(start, end))
        self.assertNotIn("~", fmt_range(start, start))
        self.assertEqual(fmt_range(None, None), "-")


class StatusBoundaryTest(unittest.TestCase):
    def notice_with_window(self, start: str, end: str, winner: str | None = None) -> Notice:
        extra = {"GNRL_RNK1_CRSPAREA_RCPTDE": start, "GNRL_RNK1_CRSPAREA_ENDDE": end}
        if winner:
            extra["PRZWNER_PRESNATN_DE"] = winner
        return make_notice(**extra)

    def test_upcoming_open_closed(self):
        notice = self.notice_with_window("2026-08-20", "2026-08-22", "2026-08-28")
        self.assertEqual(notice.status(dt.date(2026, 8, 19)), STATUS_UPCOMING)
        self.assertEqual(notice.status(dt.date(2026, 8, 20)), STATUS_OPEN)
        self.assertEqual(notice.status(dt.date(2026, 8, 22)), STATUS_OPEN)
        self.assertEqual(notice.status(dt.date(2026, 8, 23)), STATUS_WAITING_RESULT)
        self.assertEqual(notice.status(dt.date(2026, 8, 29)), STATUS_CLOSED)

    def test_unknown_when_no_schedule(self):
        self.assertEqual(make_notice().status(TODAY), STATUS_UNKNOWN)

    def test_days_until_open(self):
        notice = self.notice_with_window("2026-08-25", "2026-08-27")
        self.assertEqual(notice.days_until_open(TODAY), 7)


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.pool = [
            make_notice(HOUSE_NM="래미안 원베일리", HSSPLY_ADRES="서울특별시 서초구 반포동"),
            make_notice(HOUSE_NM="힐스테이트 마곡", HSSPLY_ADRES="서울특별시 강서구 마곡동"),
            make_notice(HOUSE_NM="반포 자이", HSSPLY_ADRES="서울특별시 서초구 반포동"),
        ]

    def test_stopwords_are_dropped(self):
        query = parse_query("반포 래미안 청약 분양 정보")
        self.assertEqual(query.include, ["반포", "래미안"])

    def test_only_stopwords_kept_when_nothing_else(self):
        # '청약'만 넣었으면 그걸 검색어로 살려 둔다
        self.assertEqual(parse_query("청약").include, ["청약"])

    def test_name_match_outranks_address_match(self):
        hits, _ = search(self.pool, "반포")
        self.assertEqual(hits[0].name, "반포 자이")

    def test_exclusion(self):
        hits, _ = search(self.pool, "서초 -자이")
        self.assertEqual([n.name for n in hits], ["래미안 원베일리"])

    def test_no_match_returns_empty(self):
        hits, loose = search(self.pool, "부산 해운대")
        self.assertEqual(hits, [])
        self.assertFalse(loose)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.result = Collector(None, Config(), today=TODAY).collect_demo()

    def test_summary_mentions_every_notice(self):
        text = build_summary(self.result, Config(), today=TODAY)
        for notice in self.result.notices:
            self.assertIn(notice.name, text)

    def test_summary_when_empty(self):
        empty = Collector(None, Config(), today=TODAY).collect_demo()
        empty.notices = []
        text = build_summary(empty, Config(), keyword="없는단지", today=TODAY)
        self.assertIn("조건에 맞는 공고가 없습니다", text)
        self.assertIn("없는단지", text)

    def test_csv_quotes_commas(self):
        text = build_csv(self.result.notices, TODAY)
        import csv
        import io

        rows = list(csv.reader(io.StringIO(text)))
        header = rows[0]
        self.assertEqual(len(rows), len(self.result.notices) + 1)
        for row in rows[1:]:
            self.assertEqual(len(row), len(header))
        # 주택형 칸은 '59㎡, 84㎡' 처럼 쉼표를 품는다 -> 따옴표로 묶여야 함
        self.assertIn('"', text)


class BlogPostTest(unittest.TestCase):
    def setUp(self):
        self.result = Collector(None, Config(), today=TODAY).collect_demo()

    def test_single_post_structure(self):
        hits, _ = search(self.result.notices, "반포 래미안")
        post = build_post(hits, keyword="반포 래미안", today=TODAY)
        self.assertEqual(len(hits), 1)
        self.assertIn("## 한눈에 보는 핵심 요약", post.markdown)
        self.assertIn("## 청약 일정", post.markdown)
        self.assertTrue(post.tags)
        self.assertTrue(all(not t.startswith("#") for t in post.tags))

    def test_roundup_lists_all(self):
        post = build_post(self.result.notices, today=TODAY, regions=["서울", "경기", "인천"])
        for notice in self.result.notices:
            self.assertIn(notice.name, post.markdown)

    def test_empty_post_still_valid(self):
        post = build_post([], keyword="없는단지", today=TODAY)
        self.assertIn("없는단지", post.title)
        self.assertIn("<h1", post.html)

    def test_no_broken_particles(self):
        post = build_post(self.result.notices[:1], today=TODAY)
        self.assertNotIn("은(는)", post.markdown)
        self.assertNotIn("이(가)", post.markdown)


class MarkdownToHtmlTest(unittest.TestCase):
    def test_table(self):
        html = _markdown_to_html("| a | b |\n| --- | --- |\n| 1 | 2 |\n", "t")
        self.assertIn("<table", html)
        self.assertIn("<th", html)
        self.assertEqual(html.count("<td"), 2)
        self.assertNotIn("---", html)

    def test_checkbox_list(self):
        html = _markdown_to_html("- [ ] 확인\n- [x] 완료\n", "t")
        self.assertIn("☐ 확인", html)
        self.assertIn("☑ 완료", html)

    def test_escapes_html_in_content(self):
        html = _markdown_to_html("본문 <script>alert(1)</script>\n", "t")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_bold_survives_escaping(self):
        html = _markdown_to_html("**굵게** 보통\n", "t")
        self.assertIn("<strong>굵게</strong>", html)


class ConfigTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "설정.json"
            original = Config(service_key="키", regions=["서울"], kinds=["APT"],
                              since_days=30, keyword="반포")
            original.save(path)
            loaded = Config.load(path)
            self.assertEqual(loaded.service_key, "키")
            self.assertEqual(loaded.regions, ["서울"])
            self.assertEqual(loaded.since_days, 30)
            self.assertEqual(loaded.keyword, "반포")

    def test_broken_file_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "설정.json"
            path.write_text("{망가진 json", encoding="utf-8")
            config = Config.load(path)
            self.assertEqual(config.regions, ["서울", "경기", "인천"])

    def test_unknown_region_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "설정.json"
            path.write_text(json.dumps({"regions": ["제주", "서울"]}), encoding="utf-8")
            self.assertEqual(Config.load(path).regions, ["서울"])


class DemoDataTest(unittest.TestCase):
    def test_dates_follow_today(self):
        # 예시 데이터는 언제 열어도 '요즘 공고'로 보이도록 오늘 기준으로 밀린다.
        today = dt.date(2030, 1, 15)
        near = Collector(None, Config(), today=today).collect_demo()
        self.assertTrue(near.notices)
        for notice in near.notices:
            self.assertIsNotNone(notice.notice_date, notice.name)
            self.assertLessEqual(
                abs((notice.notice_date - today).days), 60,
                f"{notice.name}: {notice.notice_date}",
            )
            self.assertIsNotNone(notice.first_receipt, notice.name)
            self.assertLessEqual(abs((notice.first_receipt - today).days), 60, notice.name)

    def test_house_types_have_prices(self):
        result = Collector(None, Config(), today=TODAY).collect_demo()
        for notice in result.notices:
            self.assertTrue(notice.house_types, notice.name)
            for house_type in notice.house_types:
                self.assertIsInstance(house_type, HouseType)
                self.assertIsNotNone(house_type.top_price_manwon)

    def test_region_filter_applies(self):
        config = Config(regions=["인천"])
        result = Collector(None, config, today=TODAY).collect_demo()
        self.assertTrue(result.notices)
        self.assertTrue(all(n.region == "인천" for n in result.notices))


if __name__ == "__main__":
    unittest.main(verbosity=2)

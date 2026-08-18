"""프로그램 자체 점검 (--selftest).

인터넷이나 인증키 없이도 실행됩니다.
API 호출부는 이 컴퓨터 안에서 잠깐 띄우는 '가짜 서버'로 검사합니다.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __app_name__, __version__
from .textwidth import ljust

_results: list[tuple[bool, str, str]] = []


def check(label: str):
    """점검 항목 하나를 데코레이터로 등록."""

    def wrapper(func):
        try:
            func()
            _results.append((True, label, ""))
        except AssertionError as exc:
            _results.append((False, label, str(exc) or "조건이 맞지 않습니다"))
        except Exception as exc:  # pragma: no cover
            _results.append((False, label, f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}"))
        return func

    return wrapper


# ---------------------------------------------------------------------------
# 가짜 API 서버
# ---------------------------------------------------------------------------

class _FakeHandler(BaseHTTPRequestHandler):
    rows: list[dict] = []
    mode: str = "ok"

    def log_message(self, *args):  # 조용히
        pass

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        key = (params.get("serviceKey") or [""])[0]

        if type(self).mode == "badkey" or not key:
            body = (
                '<OpenAPI_ServiceResponse><cmmMsgHeader>'
                '<returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg>'
                "</cmmMsgHeader></OpenAPI_ServiceResponse>"
            ).encode("utf-8")
            self.send_response(401)
            self.send_header("Content-Type", "application/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if type(self).mode == "quota":
            body = json.dumps({"code": 429, "msg": "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS"}).encode()
            self.send_response(403)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if type(self).mode == "nocond" and any(k.startswith("cond[") for k in params):
            body = json.dumps({"code": 400, "msg": "INVALID_REQUEST_PARAMETER_ERROR"}).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        page = int((params.get("page") or ["1"])[0])
        per_page = int((params.get("perPage") or ["10"])[0])
        rows = type(self).rows
        start = (page - 1) * per_page
        chunk = rows[start:start + per_page]
        body = json.dumps(
            {
                "page": page,
                "perPage": per_page,
                "currentCount": len(chunk),
                "matchCount": len(rows),
                "totalCount": len(rows),
                "data": chunk,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FakeServer:
    """with FakeServer(rows) as base_url: ... 형태로 씁니다."""

    def __init__(self, rows: list[dict], mode: str = "ok"):
        self.rows = rows
        self.mode = mode
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self._saved_env: dict[str, str | None] = {}

    def __enter__(self) -> str:
        _FakeHandler.rows = self.rows
        _FakeHandler.mode = self.mode
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakeHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        # 회사 프록시 설정이 걸려 있어도 localhost 로는 직접 가도록
        for name in ("http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY"):
            self._saved_env[name] = os.environ.get(name)
        os.environ.pop("http_proxy", None)
        os.environ.pop("HTTP_PROXY", None)
        os.environ["no_proxy"] = "127.0.0.1,localhost"
        os.environ["NO_PROXY"] = "127.0.0.1,localhost"
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/api"

    def __exit__(self, *exc_info) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        for name, value in self._saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _fake_rows(count: int) -> list[dict]:
    rows = []
    areas = ["서울", "경기", "인천", "부산"]
    for index in range(count):
        area = areas[index % len(areas)]
        city = {"서울": "서울특별시 서초구 반포동", "경기": "경기도 성남시 분당구",
                "인천": "인천광역시 연수구 송도동", "부산": "부산광역시 해운대구"}[area]
        rows.append({
            "HOUSE_MANAGE_NO": f"90000{index:03d}",
            "PBLANC_NO": f"90000{index:03d}",
            "HOUSE_NM": f"점검단지 {index:03d}",
            "HOUSE_SECD_NM": "APT",
            "SUBSCRPT_AREA_CODE_NM": area,
            "HSSPLY_ADRES": f"{city} {index}",
            "TOT_SUPLY_HSHLDCO": str(100 + index),
            "RCRIT_PBLANC_DE": (_dt.date.today() - _dt.timedelta(days=3)).isoformat(),
            "GNRL_RNK1_CRSPAREA_RCPTDE": (_dt.date.today() + _dt.timedelta(days=5)).isoformat(),
            "GNRL_RNK1_CRSPAREA_ENDDE": (_dt.date.today() + _dt.timedelta(days=5)).isoformat(),
            "PRZWNER_PRESNATN_DE": (_dt.date.today() + _dt.timedelta(days=12)).isoformat(),
            "MVN_PREARNGE_YM": "202812",
        })
    return rows


# ---------------------------------------------------------------------------
# 점검 항목
# ---------------------------------------------------------------------------

def run_checks() -> None:
    from .api import ApiError, OdcloudClient, normalize_service_key
    from .app import run
    from .blogpost import build_post
    from .collector import Collector
    from .config import Config
    from .models import HouseType, Notice, fmt_won, to_date, to_int
    from .regions import detect_region
    from .report import build_csv, build_summary
    from .search import search

    today = _dt.date.today()

    @check("날짜·숫자·금액 변환")
    def _():
        assert to_date("2025-11-04") == _dt.date(2025, 11, 4), "하이픈 날짜"
        assert to_date("20251104") == _dt.date(2025, 11, 4), "붙임 날짜"
        assert to_date("") is None, "빈 값은 None"
        assert to_date("없음") is None, "이상한 값은 None"
        assert to_int("1,234세대") == 1234, "쉼표/단위 제거"
        assert to_int(None) is None, "None"
        assert fmt_won(78000) == "7억 8,000만원", fmt_won(78000)
        assert fmt_won(90000) == "9억원", fmt_won(90000)
        assert fmt_won(500) == "500만원", fmt_won(500)

    @check("수도권(서울·경기·인천) 판별")
    def _():
        assert detect_region("서울", "서울특별시 서초구") == "서울"
        assert detect_region("", "경기도 성남시") == "경기"
        assert detect_region("인천", "") == "인천"
        assert detect_region("부산", "부산광역시 해운대구") is None, "비수도권은 걸러야 함"

    @check("인증키 형식 자동 처리 (Encoding/Decoding 둘 다)")
    def _():
        decoded = "abc+def/ghi=="
        encoded = "abc%2Bdef%2Fghi%3D%3D"
        assert normalize_service_key(decoded) == encoded, normalize_service_key(decoded)
        assert normalize_service_key(encoded) == encoded, "이미 인코딩된 키는 그대로"

    @check("공고 파싱 (알 수 없는 컬럼이 있어도 죽지 않음)")
    def _():
        notice = Notice.from_raw({
            "HOUSE_NM": "점검 아파트",
            "SUBSCRPT_AREA_CODE_NM": "서울",
            "HSSPLY_ADRES": "서울특별시 서초구 반포동",
            "TOT_SUPLY_HSHLDCO": "300",
            "GNRL_RNK1_CRSPAREA_RCPTDE": (today + _dt.timedelta(days=3)).isoformat(),
            "GNRL_RNK1_CRSPAREA_ENDDE": (today + _dt.timedelta(days=3)).isoformat(),
            "처음보는컬럼": "값",
        }, "APT")
        assert notice.region == "서울", notice.region
        assert notice.total_units == 300
        assert notice.status(today) == "접수예정", notice.status(today)
        assert notice.days_until_open(today) == 3
        assert "반포" in notice.hot_tags, notice.hot_tags
        assert notice.raw.get("처음보는컬럼") == "값", "원본은 그대로 보관"

    @check("주택형·분양가 파싱")
    def _():
        house_type = HouseType.from_raw({
            "HOUSE_TY": "084.9721A", "SUPLY_AR": "84.9721",
            "SUPLY_HSHLDCO": "108", "SPSPLY_HSHLDCO": "44",
            "LTTOT_TOP_AMOUNT": "224000",
        })
        assert house_type.supply_units == 108
        assert house_type.general_units == 64, house_type.general_units
        assert house_type.area_pyeong == "26평", house_type.area_pyeong

    @check("검색어 처리 ('반포 래미안 청약')")
    def _():
        make = lambda name, address: Notice.from_raw(
            {"HOUSE_NM": name, "HSSPLY_ADRES": address,
             "SUBSCRPT_AREA_CODE_NM": "서울", "RCRIT_PBLANC_DE": today.isoformat()}, "APT")
        pool = [
            make("래미안 원베일리", "서울특별시 서초구 반포동"),
            make("힐스테이트 마곡", "서울특별시 강서구 마곡동"),
            make("반포 자이 오피스텔", "서울특별시 서초구 반포동"),
        ]
        hits, loose = search(pool, "반포 래미안 청약")
        assert [n.name for n in hits] == ["래미안 원베일리"], [n.name for n in hits]
        assert not loose
        hits, _ = search(pool, "반포 -오피스텔")
        assert [n.name for n in hits] == ["래미안 원베일리"], [n.name for n in hits]
        hits, loose = search(pool, "래미안 마곡")
        assert loose and hits, "정확히 없으면 느슨한 검색으로 결과가 나와야 함"
        hits, _ = search(pool, "")
        assert len(hits) == 3, "검색어가 없으면 전체"

    @check("예시(데모) 데이터 불러오기")
    def _():
        result = Collector(None, Config(), today=today).collect_demo()
        assert len(result.notices) >= 5, len(result.notices)
        assert all(n.region in ("서울", "경기", "인천") for n in result.notices)
        assert any(n.house_types for n in result.notices), "주택형 정보가 있어야 함"
        assert any(n.competition for n in result.notices), "경쟁률 예시가 있어야 함"
        statuses = {n.status(today) for n in result.notices}
        assert len(statuses) >= 2, f"여러 상태가 섞여 있어야 함: {statuses}"

    @check("메모장 요약본 만들기")
    def _():
        result = Collector(None, Config(), today=today).collect_demo()
        text = build_summary(result, Config(), keyword="반포", today=today)
        for token in ("청약노트", "한눈에 보기", "청약 캘린더", "공고별 상세", "자료 출처"):
            assert token in text, f"'{token}' 이 요약본에 없습니다"
        assert "\x00" not in text

    @check("엑셀용 CSV 만들기")
    def _():
        import csv as _csv
        import io as _io

        result = Collector(None, Config(), today=today).collect_demo()
        text = build_csv(result.notices, today)
        rows = list(_csv.reader(_io.StringIO(text)))
        assert rows[0][0] == "상태", rows[0][:3]
        assert len(rows) == len(result.notices) + 1, f"{len(rows)} vs {len(result.notices)}"
        assert all(len(r) == len(rows[0]) for r in rows), "열 개수가 어긋납니다"

    @check("블로그 초안 만들기 (단지 1곳 / 여러 곳)")
    def _():
        result = Collector(None, Config(), today=today).collect_demo()
        hits, _ = search(result.notices, "반포 래미안")
        assert len(hits) == 1, len(hits)
        single = build_post(hits, keyword="반포 래미안", today=today)
        assert single.title and "래미안" in single.title, single.title
        for token in ("## 청약 일정", "## 청약 전 체크리스트", "|"):
            assert token in single.markdown, token
        assert "은(는)" not in single.markdown, "조사가 어색하게 남아 있습니다"
        assert "<table" in single.html and "<h2" in single.html
        assert len(single.tags) >= 5, single.tags

        roundup = build_post(result.notices, today=today, regions=["서울", "경기", "인천"])
        assert "총정리" in roundup.title, roundup.title
        assert roundup.markdown.count("###") >= 5, "단지별 소제목이 있어야 함"

    @check("결과 파일 저장 (txt/csv/md/html)")
    def _():
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            output = run(Config(), keyword="반포", log=lambda _m: None,
                         today=today, force_demo=True, out_dir=folder)
            names = sorted(p.name for p in output.files)
            assert len(names) == 4, names
            assert any(n.endswith(".txt") for n in names)
            assert any(n.endswith(".csv") for n in names)
            assert any(n.endswith(".md") for n in names)
            assert any(n.endswith(".html") for n in names)
            for path in output.files:
                assert path.exists() and path.stat().st_size > 0, path.name
            summary = output.summary_path
            assert summary is not None
            raw = summary.read_bytes()
            assert raw.startswith(b"\xef\xbb\xbf"), "메모장 호환 BOM 이 필요합니다"
            assert b"\r\n" in raw, "윈도우 줄바꿈이 필요합니다"

    @check("API 통신 - 페이지 자동 넘김")
    def _():
        rows = _fake_rows(250)
        with FakeServer(rows) as base_url:
            from .api import ENDPOINTS

            client = OdcloudClient("테스트키", base_url=base_url, per_page=100, timeout=5)
            fetched = client.fetch_rows(ENDPOINTS["APT"]["detail"])
            assert len(fetched) == 250, len(fetched)
            assert fetched[0]["HOUSE_MANAGE_NO"] == "90000000"
            limited = client.fetch_rows(ENDPOINTS["APT"]["detail"], max_records=30)
            assert len(limited) == 30, len(limited)
            ok, message = client.check_key()
            assert ok, message

    @check("API 통신 - 잘못된 인증키를 알아채기")
    def _():
        with FakeServer(_fake_rows(3), mode="badkey") as base_url:
            client = OdcloudClient("틀린키", base_url=base_url, retries=1, timeout=5)
            ok, message = client.check_key()
            assert not ok, "실패로 처리해야 합니다"
            assert "인증키" in message, message

    @check("API 통신 - 호출 한도 초과 안내")
    def _():
        with FakeServer(_fake_rows(3), mode="quota") as base_url:
            client = OdcloudClient("테스트키", base_url=base_url, retries=1, timeout=5)
            try:
                client.request("ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail", {"page": 1})
            except ApiError as exc:
                assert "호출" in exc.message, exc.message
            else:
                raise AssertionError("한도 초과를 잡아내지 못했습니다")

    @check("수집 전체 흐름 (수도권만 남고, 비수도권은 걸러짐)")
    def _():
        with FakeServer(_fake_rows(40)) as base_url:
            client = OdcloudClient("테스트키", base_url=base_url, per_page=25, timeout=5)
            config = Config(kinds=["APT"], fetch_house_types=False)
            result = Collector(client, config, today=today).collect()
            assert result.notices, "수집 결과가 비었습니다"
            assert all(n.region in ("서울", "경기", "인천") for n in result.notices), \
                "비수도권 공고가 섞였습니다"
            assert len(result.notices) == 30, f"40건 중 부산 10건이 빠져 30건이어야 합니다: {len(result.notices)}"

    @check("서버측 기간 필터를 못 쓰면 전체 조회로 자동 전환")
    def _():
        with FakeServer(_fake_rows(12), mode="nocond") as base_url:
            client = OdcloudClient("테스트키", base_url=base_url, per_page=50, timeout=5)
            config = Config(kinds=["APT"], fetch_house_types=False)
            result = Collector(client, config, today=today).collect()
            assert len(result.notices) == 9, f"부산 3건을 뺀 9건이어야 합니다: {len(result.notices)}"


def main() -> int:
    _results.clear()
    print(f"{__app_name__} v{__version__} 자체 점검을 시작합니다.\n")
    run_checks()

    from .textwidth import width as _w

    column = max(_w(label) for _ok, label, _detail in _results)
    for ok, label, detail in _results:
        mark = "통과" if ok else "실패"
        print(f"  [{mark}] {ljust(label, column)}")
        if not ok:
            for line in detail.splitlines():
                print(f"          {line}")

    passed = sum(1 for ok, _l, _d in _results if ok)
    total = len(_results)
    print()
    print("-" * 52)
    if passed == total:
        print(f"모두 정상입니다. ({passed}/{total})")
        print("인증키만 넣으면 실제 청약 공고를 수집할 수 있습니다.")
        return 0
    print(f"{total - passed}개 항목이 실패했습니다. ({passed}/{total})")
    return 1

"""청약 공고를 하나의 형태로 정규화하는 데이터 모델.

청약홈 오픈 API는 주택 유형(APT / 무순위 / 오피스텔 / 공공지원민간임대)마다
컬럼 이름이 조금씩 다르고, 운영 중에 필드가 추가되기도 합니다.
그래서 '논리적인 항목 하나 = 후보 컬럼 여러 개'로 두고 먼저 찾히는 값을 씁니다.
모르는 컬럼이 와도 프로그램이 죽지 않고, raw 에 원본을 그대로 보관합니다.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

# ---------------------------------------------------------------------------
# 값 정규화 도우미
# ---------------------------------------------------------------------------

_DATE_PATTERNS = ("%Y-%m-%d", "%Y%m%d", "%Y.%m.%d", "%Y/%m/%d")
_YM_PATTERNS = ("%Y-%m", "%Y%m", "%Y.%m")
_WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")


def pick(raw: dict, keys: Sequence[str], default: Any = "") -> Any:
    """후보 컬럼 이름들 중 값이 있는 첫 번째를 돌려준다 (대소문자 무시)."""
    for key in keys:
        if key in raw and _has_value(raw[key]):
            return raw[key]
    lowered = {str(k).lower(): v for k, v in raw.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if _has_value(value):
            return value
    return default


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    return text not in ("", "-", "null", "None", "N/A")


def to_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def to_int(value: Any) -> int | None:
    """'1,234' · '1234세대' · 1234 -> 1234. 숫자가 없으면 None."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    digits = re.sub(r"[^\d-]", "", str(value))
    if digits in ("", "-"):
        return None
    try:
        return int(digits)
    except ValueError:
        return None


def to_date(value: Any) -> _dt.date | None:
    """API가 주는 여러 날짜 표기를 date 로 바꾼다. 실패하면 None."""
    text = to_text(value)
    if not text:
        return None
    text = text.split("T")[0].split(" ")[0]
    for pattern in _DATE_PATTERNS:
        try:
            return _dt.datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    digits = re.sub(r"\D", "", text)
    if len(digits) == 8:
        try:
            return _dt.datetime.strptime(digits, "%Y%m%d").date()
        except ValueError:
            return None
    return None


def fmt_date(value: _dt.date | None, with_weekday: bool = True) -> str:
    """2025-11-04 -> '2025.11.04(화)'"""
    if value is None:
        return "-"
    text = f"{value.year}.{value.month:02d}.{value.day:02d}"
    if with_weekday:
        text += f"({_WEEKDAYS[value.weekday()]})"
    return text


def fmt_range(start: _dt.date | None, end: _dt.date | None) -> str:
    if start is None and end is None:
        return "-"
    if start is not None and end is not None:
        if start == end:
            return fmt_date(start)
        return f"{fmt_date(start)} ~ {fmt_date(end)}"
    return fmt_date(start or end)


def fmt_month(value: Any) -> str:
    """'202803' · '2028-03' -> '2028년 03월'"""
    text = to_text(value)
    if not text:
        return "-"
    for pattern in _YM_PATTERNS:
        try:
            parsed = _dt.datetime.strptime(text, pattern)
            return f"{parsed.year}년 {parsed.month:02d}월"
        except ValueError:
            continue
    digits = re.sub(r"\D", "", text)
    if len(digits) == 6:
        return f"{digits[:4]}년 {digits[4:]}월"
    return text


def fmt_won(man_won: int | None) -> str:
    """분양가는 '만원' 단위로 옵니다. 78,000 -> '7억 8,000만원'"""
    if man_won is None:
        return "-"
    if man_won <= 0:
        return "-"
    eok, remainder = divmod(man_won, 10000)
    if eok and remainder:
        return f"{eok}억 {remainder:,}만원"
    if eok:
        return f"{eok}억원"
    return f"{remainder:,}만원"


def yn(value: Any) -> str:
    text = to_text(value).upper()
    if text in ("Y", "YES", "TRUE", "1", "해당"):
        return "해당"
    if text in ("N", "NO", "FALSE", "0", "미해당"):
        return "미해당"
    return text or "-"


def is_yes(value: Any) -> bool:
    return to_text(value).upper() in ("Y", "YES", "TRUE", "1", "해당")


# ---------------------------------------------------------------------------
# 주택형(평형)별 공급 정보
# ---------------------------------------------------------------------------

@dataclass
class HouseType:
    """주택형(예: 084.9721A) 한 줄."""

    house_ty: str = ""
    supply_area: str = ""
    supply_units: int | None = None
    special_units: int | None = None
    general_units: int | None = None
    top_price_manwon: int | None = None
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_raw(cls, raw: dict) -> "HouseType":
        supply = to_int(pick(raw, ("SUPLY_HSHLDCO", "SUPLY_HSHLDC", "supplyHshldco")))
        special = to_int(pick(raw, ("SPSPLY_HSHLDCO", "SPSPLY_HSHLDC")))
        general = to_int(pick(raw, ("GNRL_HSHLDCO", "GENERAL_HSHLDCO")))
        if general is None and supply is not None and special is not None:
            general = max(supply - special, 0)
        return cls(
            house_ty=to_text(pick(raw, ("HOUSE_TY", "HOUSE_TYPE", "MODEL_NM"))),
            supply_area=to_text(pick(raw, ("SUPLY_AR", "SUPPLY_AR", "SUPLY_AREA"))),
            supply_units=supply,
            special_units=special,
            general_units=general,
            top_price_manwon=to_int(
                pick(raw, ("LTTOT_TOP_AMOUNT", "SUPLY_AMOUNT", "LTTOT_AMOUNT"))
            ),
            raw=dict(raw),
        )

    @property
    def area_pyeong(self) -> str:
        """공급면적(㎡)을 평으로 환산해 참고용으로 보여준다."""
        try:
            square_m = float(re.sub(r"[^\d.]", "", self.supply_area))
        except ValueError:
            return ""
        if square_m <= 0:
            return ""
        return f"{square_m / 3.3058:.0f}평"


# ---------------------------------------------------------------------------
# 청약 경쟁률 (접수 마감 후에만 값이 있습니다)
# ---------------------------------------------------------------------------

@dataclass
class CompetitionRow:
    """주택형 · 순위 · 거주지역별 접수건수와 경쟁률."""

    house_ty: str = ""
    rank: str = ""
    reside_area: str = ""
    supply_units: int | None = None
    request_count: int | None = None
    rate: str = ""
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_raw(cls, raw: dict) -> "CompetitionRow":
        return cls(
            house_ty=to_text(pick(raw, ("HOUSE_TY", "HOUSE_TYPE"))),
            rank=to_text(pick(raw, ("SUBSCRPT_RANK_CODE_NM", "SUBSCRPT_RANK_CODE", "RANK_NM"))),
            reside_area=to_text(pick(raw, ("RESIDE_SENM", "RESIDE_SECD_NM", "RESIDE_SECD"))),
            supply_units=to_int(pick(raw, ("SUPLY_HSHLDCO", "SUPLY_HSHLDC"))),
            request_count=to_int(pick(raw, ("REQ_CNT", "RCEPT_CNT", "REQST_CNT"))),
            rate=to_text(pick(raw, ("CMPET_RATE", "COMPET_RATE", "CMPET_RT"))),
            raw=dict(raw),
        )

    def __str__(self) -> str:  # pragma: no cover - 표시용
        parts = [p for p in (self.house_ty, self.rank, self.reside_area) if p]
        head = " / ".join(parts)
        tail = f"{self.request_count:,}건" if self.request_count is not None else "-"
        return f"{head}: {tail}, 경쟁률 {self.rate or '-'}"


# ---------------------------------------------------------------------------
# 공고
# ---------------------------------------------------------------------------

#: 공고 상태
STATUS_UPCOMING = "접수예정"
STATUS_OPEN = "접수중"
STATUS_WAITING_RESULT = "발표대기"
STATUS_CLOSED = "종료"
STATUS_UNKNOWN = "일정미정"


@dataclass
class Notice:
    """유형이 달라도 같은 모양으로 다루는 청약 공고 한 건."""

    house_manage_no: str = ""
    pblanc_no: str = ""
    name: str = ""
    kind: str = ""                # 수집기가 붙이는 유형 이름 (APT / 무순위 ...)
    house_secd_nm: str = ""       # 주택구분 (APT, 오피스텔 ...)
    house_dtl_secd_nm: str = ""   # 민영 / 국민
    rent_secd_nm: str = ""        # 분양 / 임대
    area_name: str = ""           # 공급지역명 (서울, 경기 ...)
    region: str | None = None     # 정규화한 지역 키
    address: str = ""
    total_units: int | None = None
    notice_date: _dt.date | None = None
    special_start: _dt.date | None = None
    special_end: _dt.date | None = None
    rank1_start: _dt.date | None = None
    rank1_end: _dt.date | None = None
    rank1_etc_start: _dt.date | None = None
    rank1_etc_end: _dt.date | None = None
    rank2_start: _dt.date | None = None
    rank2_end: _dt.date | None = None
    receipt_start: _dt.date | None = None
    receipt_end: _dt.date | None = None
    winner_date: _dt.date | None = None
    contract_start: _dt.date | None = None
    contract_end: _dt.date | None = None
    move_in: str = ""
    builder: str = ""
    developer: str = ""
    phone: str = ""
    homepage: str = ""
    notice_url: str = ""
    speculation_zone: str = ""    # 투기과열지구
    adjusted_zone: str = ""       # 조정대상지역
    price_cap: str = ""           # 분양가상한제
    house_types: list[HouseType] = field(default_factory=list)
    competition: list[CompetitionRow] = field(default_factory=list)
    hot_tags: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    # -- 생성 ---------------------------------------------------------------

    @classmethod
    def from_raw(cls, raw: dict, kind: str = "") -> "Notice":
        from .regions import detect_region, hot_area_tags

        area_name = to_text(pick(raw, ("SUBSCRPT_AREA_CODE_NM", "AREA_NM", "SUBSCRPT_AREA_NM")))
        address = to_text(pick(raw, ("HSSPLY_ADRES", "SUPLY_ADRES", "ADRES")))
        name = to_text(pick(raw, ("HOUSE_NM", "HOUSE_NAME", "BSNS_NM")))
        region = detect_region(area_name, address)

        notice = cls(
            house_manage_no=to_text(pick(raw, ("HOUSE_MANAGE_NO", "HOUSE_MANAGE_NUMBER"))),
            pblanc_no=to_text(pick(raw, ("PBLANC_NO", "PBLANC_NUMBER"))),
            name=name,
            kind=kind,
            house_secd_nm=to_text(pick(raw, ("HOUSE_SECD_NM", "HOUSE_SECD_NAME"))),
            house_dtl_secd_nm=to_text(pick(raw, ("HOUSE_DTL_SECD_NM",))),
            rent_secd_nm=to_text(pick(raw, ("RENT_SECD_NM", "RENT_SECD_NAME"))),
            area_name=area_name,
            region=region,
            address=address,
            total_units=to_int(pick(raw, ("TOT_SUPLY_HSHLDCO", "TOT_SUPLY_HSHLDC", "SUPLY_HSHLDCO"))),
            notice_date=to_date(pick(raw, ("RCRIT_PBLANC_DE", "RCRIT_PBLANC_DATE"))),
            special_start=to_date(pick(raw, ("SPSPLY_RCEPT_BGNDE", "SPSPLY_RCEPT_BGN_DE"))),
            special_end=to_date(pick(raw, ("SPSPLY_RCEPT_ENDDE", "SPSPLY_RCEPT_END_DE"))),
            rank1_start=to_date(pick(raw, ("GNRL_RNK1_CRSPAREA_RCPTDE", "GNRL_RNK1_CRSPAREA_RCPT_DE"))),
            rank1_end=to_date(pick(raw, ("GNRL_RNK1_CRSPAREA_ENDDE", "GNRL_RNK1_CRSPAREA_END_DE"))),
            rank1_etc_start=to_date(
                pick(raw, ("GNRL_RNK1_ETC_GG_RCPTDE", "GNRL_RNK1_ETC_AREA_RCPTDE"))
            ),
            rank1_etc_end=to_date(
                pick(raw, ("GNRL_RNK1_ETC_GG_ENDDE", "GNRL_RNK1_ETC_AREA_ENDDE"))
            ),
            rank2_start=to_date(
                pick(raw, ("GNRL_RNK2_CRSPAREA_RCPTDE", "GNRL_RNK2_ETC_GG_RCPTDE", "GNRL_RNK2_ETC_AREA_RCPTDE"))
            ),
            rank2_end=to_date(
                pick(raw, ("GNRL_RNK2_CRSPAREA_ENDDE", "GNRL_RNK2_ETC_GG_ENDDE", "GNRL_RNK2_ETC_AREA_ENDDE"))
            ),
            receipt_start=to_date(
                pick(raw, ("RCEPT_BGNDE", "SUBSCRPT_RCEPT_BGNDE", "RCEPT_BGN_DE"))
            ),
            receipt_end=to_date(
                pick(raw, ("RCEPT_ENDDE", "SUBSCRPT_RCEPT_ENDDE", "RCEPT_END_DE"))
            ),
            winner_date=to_date(pick(raw, ("PRZWNER_PRESNATN_DE", "PRZWNER_PRESNATN_DATE"))),
            contract_start=to_date(pick(raw, ("CNTRCT_CNCLS_BGNDE",))),
            contract_end=to_date(pick(raw, ("CNTRCT_CNCLS_ENDDE",))),
            move_in=to_text(pick(raw, ("MVN_PREARNGE_YM", "MVN_PREARNGE_YEAR_MONTH"))),
            builder=to_text(pick(raw, ("CNSTRCT_ENTRPS_NM", "CNSTRCT_ENTRPS_NAME"))),
            developer=to_text(pick(raw, ("BSNS_MBY_NM", "BSNS_MBY_NAME"))),
            phone=to_text(pick(raw, ("MDHS_TELNO", "TELNO"))),
            homepage=to_text(pick(raw, ("HMPG_ADRES", "HOMEPAGE"))),
            notice_url=to_text(pick(raw, ("PBLANC_URL", "PBLANC_ADRES"))),
            speculation_zone=yn(pick(raw, ("SPECLT_RDN_EARTH_AT",))),
            adjusted_zone=yn(pick(raw, ("MDAT_TRGET_AREA_SECD",))),
            price_cap=yn(pick(raw, ("PARCPRC_ULS_AT",))),
            raw=dict(raw),
        )
        notice.hot_tags = hot_area_tags(region, name, address)
        return notice

    # -- 파생값 -------------------------------------------------------------

    @property
    def key(self) -> str:
        """중복 제거용 고유 키."""
        base = f"{self.house_manage_no}|{self.pblanc_no}".strip("|")
        return base or f"{self.name}|{self.notice_date}"

    @property
    def all_receipt_dates(self) -> list[_dt.date]:
        candidates = [
            self.special_start, self.special_end,
            self.rank1_start, self.rank1_end,
            self.rank1_etc_start, self.rank1_etc_end,
            self.rank2_start, self.rank2_end,
            self.receipt_start, self.receipt_end,
        ]
        return sorted(d for d in candidates if d is not None)

    @property
    def first_receipt(self) -> _dt.date | None:
        dates = self.all_receipt_dates
        return dates[0] if dates else None

    @property
    def last_receipt(self) -> _dt.date | None:
        dates = self.all_receipt_dates
        return dates[-1] if dates else None

    def status(self, today: _dt.date | None = None) -> str:
        today = today or _dt.date.today()
        start, end = self.first_receipt, self.last_receipt
        if start is None or end is None:
            return STATUS_UNKNOWN
        if today < start:
            return STATUS_UPCOMING
        if start <= today <= end:
            return STATUS_OPEN
        if self.winner_date and today <= self.winner_date:
            return STATUS_WAITING_RESULT
        return STATUS_CLOSED

    def days_until_open(self, today: _dt.date | None = None) -> int | None:
        today = today or _dt.date.today()
        start = self.first_receipt
        return None if start is None else (start - today).days

    @property
    def price_range(self) -> tuple[int | None, int | None]:
        """주택형별 최고분양가의 최소/최대 (만원)."""
        prices = [t.top_price_manwon for t in self.house_types if t.top_price_manwon]
        if not prices:
            return (None, None)
        return (min(prices), max(prices))

    @property
    def price_text(self) -> str:
        low, high = self.price_range
        if low is None:
            return "-"
        if low == high:
            return fmt_won(low)
        return f"{fmt_won(low)} ~ {fmt_won(high)}"

    @property
    def area_summary(self) -> str:
        """'59㎡, 84㎡' 처럼 주택형을 짧게 요약."""
        seen: list[str] = []
        for house_type in self.house_types:
            label = house_type.house_ty.split(".")[0].lstrip("0") or house_type.house_ty
            if label and label not in seen:
                seen.append(label)
        seen.sort(key=lambda s: (to_int(s) is None, to_int(s) or 0))
        return ", ".join(f"{s}㎡" for s in seen) if seen else "-"

    def search_text(self) -> str:
        """키워드 검색이 훑는 문자열."""
        parts: Iterable[object] = (
            self.name, self.address, self.area_name, self.builder, self.developer,
            self.house_secd_nm, self.house_dtl_secd_nm, self.kind,
            " ".join(self.hot_tags),
        )
        return " ".join(to_text(p) for p in parts if to_text(p))

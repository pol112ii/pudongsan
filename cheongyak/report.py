"""메모장에서 바로 읽는 요약본(TXT)과 엑셀용 CSV 만들기."""

from __future__ import annotations

import csv
import datetime as _dt
import io

from . import __app_name__, __version__
from .collector import CollectResult
from .config import Config
from .textwidth import ljust, rjust, truncate
from .models import (
    STATUS_CLOSED,
    STATUS_OPEN,
    STATUS_UNKNOWN,
    STATUS_UPCOMING,
    STATUS_WAITING_RESULT,
    Notice,
    fmt_date,
    fmt_month,
    fmt_range,
    fmt_won,
)

LINE = "=" * 62
THIN = "-" * 62

STATUS_MARK = {
    STATUS_OPEN: "[접수중]",
    STATUS_UPCOMING: "[접수예정]",
    STATUS_WAITING_RESULT: "[발표대기]",
    STATUS_CLOSED: "[종료]",
    STATUS_UNKNOWN: "[일정미정]",
}


def dday_text(notice: Notice, today: _dt.date) -> str:
    days = notice.days_until_open(today)
    if days is None:
        return ""
    if days > 0:
        return f"D-{days}"
    if days == 0:
        return "D-DAY"
    end = notice.last_receipt
    if end and today <= end:
        return "접수중"
    return f"D+{abs(days)}"


# ---------------------------------------------------------------------------
# 메모장용 요약본
# ---------------------------------------------------------------------------

def build_summary(
    result: CollectResult,
    config: Config,
    *,
    keyword: str = "",
    loose_search: bool = False,
    today: _dt.date | None = None,
) -> str:
    today = today or _dt.date.today()
    now = _dt.datetime.now()
    out: list[str] = []
    add = out.append

    add(LINE)
    add(f"  {__app_name__} - 수도권 청약 정보 요약")
    add(f"  생성: {now:%Y-%m-%d %H:%M}   |   기준일: {fmt_date(today)}")
    add(LINE)
    add("")
    add(f"수집지역 : {', '.join(config.regions)}")
    add(f"공고유형 : {', '.join(config.kinds)}")
    add(f"수집범위 : 최근 {config.since_days}일 공고 + 앞으로 접수하는 공고")
    if keyword:
        add(f"검색어   : {keyword}" + ("   (정확히 일치하는 공고가 없어 느슨하게 검색)" if loose_search else ""))
    add("")

    if result.demo:
        add("※ 예시(데모) 데이터입니다. 실제 공고가 아닙니다.")
        add("")

    notices = result.notices
    if not notices:
        add(THIN)
        add("조건에 맞는 공고가 없습니다.")
        add("")
        add("이럴 때 확인해 보세요:")
        add("  - 검색어를 줄여 보세요 (예: '반포 래미안' -> '반포')")
        add("  - '수집 범위' 일수를 늘려 보세요 (예: 120 -> 365)")
        add("  - 지역/유형 선택을 늘려 보세요")
        add("")
        _append_footer(add, result)
        return "\n".join(out) + "\n"

    # -- 한눈에 보기 --------------------------------------------------------
    counts: dict[str, int] = {}
    for notice in notices:
        counts[notice.status(today)] = counts.get(notice.status(today), 0) + 1
    summary_bits = [f"{status} {count}건" for status, count in counts.items()]
    add(THIN)
    add(f"■ 한눈에 보기 : 총 {len(notices)}건  ({', '.join(summary_bits)})")
    add(THIN)
    add("")
    for index, notice in enumerate(notices, 1):
        status = notice.status(today)
        mark = STATUS_MARK.get(status, "")
        dday = dday_text(notice, today)
        if dday == status:
            dday = ""
        head = f"{index:2d}. {mark}{(' ' + dday) if dday else ''} {notice.name}"
        add(head)
        add(f"      {notice.region} · {_short_address(notice.address)}"
            f" · {_units_text(notice.total_units)}")
        add(f"      접수 {fmt_range(notice.first_receipt, notice.last_receipt)}"
            f" / 발표 {fmt_date(notice.winner_date)}")
        if notice.hot_tags:
            add(f"      관심지역: {', '.join(notice.hot_tags[:4])}")
        add("")

    # -- 청약 캘린더 --------------------------------------------------------
    calendar = _build_calendar(notices, today)
    if calendar:
        add(THIN)
        add("■ 앞으로 30일 청약 캘린더")
        add(THIN)
        for line in calendar:
            add(line)
        add("")

    # -- 공고별 상세 --------------------------------------------------------
    add(THIN)
    add("■ 공고별 상세")
    add(THIN)
    add("")
    for index, notice in enumerate(notices, 1):
        for line in _detail_block(index, notice, today):
            add(line)
        add("")

    _append_footer(add, result)
    return "\n".join(out) + "\n"


def _short_address(address: str) -> str:
    return truncate(address, 44) if address else "-"


def _kind_text(notice: Notice) -> str:
    """'APT / APT / 민영' 처럼 같은 말이 겹치지 않게 정리."""
    parts: list[str] = []
    for value in (notice.kind, notice.house_secd_nm, notice.house_dtl_secd_nm, notice.rent_secd_nm):
        value = (value or "").strip()
        if value and value not in parts:
            parts.append(value)
    return " / ".join(parts) if parts else "-"


def _units_text(total: int | None) -> str:
    return f"{total:,}세대" if total else "세대수 미확인"


def _build_calendar(notices: list[Notice], today: _dt.date) -> list[str]:
    events: list[tuple[_dt.date, str]] = []
    horizon = today + _dt.timedelta(days=30)
    for notice in notices:
        for label, date in (
            ("특별공급", notice.special_start),
            ("1순위", notice.rank1_start),
            ("2순위", notice.rank2_start),
            ("접수", notice.receipt_start),
            ("당첨자발표", notice.winner_date),
        ):
            if date and today <= date <= horizon:
                events.append((date, f"{label} · {notice.name}"))
    if not events:
        return []
    events.sort(key=lambda item: (item[0], item[1]))
    lines: list[str] = []
    current: _dt.date | None = None
    for date, text in events:
        if date != current:
            current = date
            days = (date - today).days
            tag = "오늘" if days == 0 else f"D-{days}"
            lines.append(f"  {fmt_date(date)}  ({tag})")
        lines.append(f"      · {text}")
    return lines


def _detail_block(index: int, notice: Notice, today: _dt.date) -> list[str]:
    mark = STATUS_MARK.get(notice.status(today), "")
    lines = [
        f"[{index}] {notice.name}  {mark}",
        f"  유형     : {_kind_text(notice)}",
        f"  위치     : {notice.address or '-'}",
        f"  공급규모 : {_units_text(notice.total_units)}",
        f"  모집공고 : {fmt_date(notice.notice_date)}",
    ]
    schedule = _schedule_lines(notice)
    lines.append("  청약일정 :")
    lines.extend(f"      {line}" for line in schedule)
    lines.append(f"  당첨발표 : {fmt_date(notice.winner_date)}")
    if notice.contract_start or notice.contract_end:
        lines.append(f"  계약기간 : {fmt_range(notice.contract_start, notice.contract_end)}")
    lines.append(f"  입주예정 : {fmt_month(notice.move_in)}")

    if notice.house_types:
        lines.append("  주택형별 :")
        for house_type in _sorted_types(notice):
            pyeong = house_type.area_pyeong
            area = f"{house_type.supply_area}㎡" + (f"({pyeong})" if pyeong else "")
            units = f"{house_type.supply_units:,}세대" if house_type.supply_units else "-"
            price = fmt_won(house_type.top_price_manwon)
            lines.append(
                f"      {ljust(house_type.house_ty, 12)} {ljust(area, 20)}"
                f" {rjust(units, 10)}   {price}"
            )
    if notice.competition:
        lines.append("  경쟁률   :")
        for row in notice.competition[:12]:
            lines.append(f"      {row}")
        if len(notice.competition) > 12:
            lines.append(f"      … 외 {len(notice.competition) - 12}건")

    regulations = [
        label for label, value in (
            ("투기과열지구", notice.speculation_zone),
            ("조정대상지역", notice.adjusted_zone),
            ("분양가상한제", notice.price_cap),
        ) if value == "해당"
    ]
    if regulations:
        lines.append(f"  규제      : {', '.join(regulations)}")
    if notice.builder or notice.developer:
        lines.append(f"  시공/시행 : {notice.builder or '-'} / {notice.developer or '-'}")
    if notice.phone:
        lines.append(f"  문의      : {notice.phone}")
    if notice.notice_url or notice.homepage:
        lines.append(f"  링크      : {notice.notice_url or notice.homepage}")
    return lines


def _schedule_lines(notice: Notice) -> list[str]:
    rows = [
        ("특별공급", notice.special_start, notice.special_end),
        ("1순위(해당지역)", notice.rank1_start, notice.rank1_end),
        ("1순위(기타지역)", notice.rank1_etc_start, notice.rank1_etc_end),
        ("2순위", notice.rank2_start, notice.rank2_end),
        ("접수", notice.receipt_start, notice.receipt_end),
    ]
    lines = [
        f"{ljust(label, 18)}{fmt_range(start, end)}"
        for label, start, end in rows
        if start or end
    ]
    return lines or ["일정이 공개되지 않았습니다."]


def _sorted_types(notice: Notice):
    from .models import to_int

    return sorted(
        notice.house_types,
        key=lambda t: (to_int(t.house_ty.split(".")[0]) or 0, t.house_ty),
    )


def _append_footer(add, result: CollectResult) -> None:
    if result.warnings:
        add(THIN)
        add("■ 참고 / 경고")
        add(THIN)
        for warning in result.warnings:
            add(f"  · {warning}")
        add("")
    add(THIN)
    add("자료 출처 : 공공데이터포털(data.go.kr) 한국부동산원 청약홈 오픈 API")
    add("정확한 내용은 반드시 청약홈(applyhome.co.kr)의 모집공고문을 확인하세요.")
    add(f"만든 도구 : {__app_name__} v{__version__}")
    add(THIN)


# ---------------------------------------------------------------------------
# 엑셀용 CSV
# ---------------------------------------------------------------------------

CSV_HEADER = [
    "상태", "D-day", "지역", "단지명", "유형", "주소", "총세대수",
    "모집공고일", "특별공급", "1순위", "2순위", "접수", "당첨자발표",
    "계약기간", "입주예정", "주택형", "분양가(최저)", "분양가(최고)",
    "시공사", "시행사", "문의처", "관심지역", "공고링크",
]


def build_csv(notices: list[Notice], today: _dt.date | None = None) -> str:
    today = today or _dt.date.today()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_HEADER)
    for notice in notices:
        low, high = notice.price_range
        writer.writerow([
            notice.status(today),
            dday_text(notice, today),
            notice.region or "",
            notice.name,
            notice.kind,
            notice.address,
            notice.total_units or "",
            fmt_date(notice.notice_date, with_weekday=False),
            fmt_range(notice.special_start, notice.special_end),
            fmt_range(notice.rank1_start, notice.rank1_end),
            fmt_range(notice.rank2_start, notice.rank2_end),
            fmt_range(notice.receipt_start, notice.receipt_end),
            fmt_date(notice.winner_date, with_weekday=False),
            fmt_range(notice.contract_start, notice.contract_end),
            fmt_month(notice.move_in),
            notice.area_summary,
            low or "",
            high or "",
            notice.builder,
            notice.developer,
            notice.phone,
            ", ".join(notice.hot_tags),
            notice.notice_url or notice.homepage,
        ])
    return buffer.getvalue()

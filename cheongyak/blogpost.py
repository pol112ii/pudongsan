"""블로그에 바로 붙여넣는 포스팅 초안 만들기 (Markdown + HTML).

- 검색 결과가 한 단지면 '단지 집중 분석' 글,
- 여러 건이면 '이번 주 수도권 청약 총정리' 글로 만듭니다.
- HTML 은 네이버 블로그/티스토리 편집기에 그대로 붙여넣을 수 있게
  인라인 스타일만 사용합니다.
"""

from __future__ import annotations

import datetime as _dt
import html
import re
from dataclasses import dataclass, field

from .models import (
    STATUS_CLOSED,
    STATUS_OPEN,
    STATUS_UPCOMING,
    STATUS_WAITING_RESULT,
    Notice,
    fmt_date,
    fmt_month,
    fmt_range,
    fmt_won,
    to_int,
)
from .korean import with_josa
from .report import dday_text

DISCLAIMER = (
    "본 글은 공공데이터포털(data.go.kr)에 공개된 한국부동산원 청약홈 자료를 정리한 것으로, "
    "실제 청약 시에는 반드시 청약홈(applyhome.co.kr)의 입주자모집공고문 원문을 확인하시기 바랍니다. "
    "일정과 분양가는 공고 변경에 따라 달라질 수 있습니다."
)


@dataclass
class BlogPost:
    title: str
    markdown: str
    html: str
    titles: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    filename_stem: str = "블로그초안"


# ---------------------------------------------------------------------------
# 공개 함수
# ---------------------------------------------------------------------------

def build_post(
    notices: list[Notice],
    *,
    keyword: str = "",
    today: _dt.date | None = None,
    regions: list[str] | None = None,
) -> BlogPost:
    today = today or _dt.date.today()
    if not notices:
        return _empty_post(keyword, today)
    if len(notices) == 1:
        return _single_post(notices[0], today, keyword)
    return _roundup_post(notices, today, keyword, regions or [])


# ---------------------------------------------------------------------------
# 단지 하나 집중 분석
# ---------------------------------------------------------------------------

def _single_post(notice: Notice, today: _dt.date, keyword: str) -> BlogPost:
    status = notice.status(today)
    dday = dday_text(notice, today)
    place = notice.hot_tags[0] if notice.hot_tags else (notice.region or "수도권")
    titles = [
        f"{notice.name} 청약 총정리 | 일정·분양가·자격 한눈에",
        f"{place} {notice.name} 청약 일정과 분양가 정리 ({fmt_date(notice.first_receipt, False)} 접수)",
        f"[{notice.region}] {notice.name} {_kind_word(notice)} 정리 - 놓치면 후회하는 포인트",
    ]
    if status == STATUS_UPCOMING and dday.startswith("D-"):
        titles.insert(0, f"{notice.name} 청약 {dday} | 일정·분양가·특별공급 정리")

    md: list[str] = []
    add = md.append
    add(f"# {titles[0]}")
    add("")
    add(_lead_paragraph(notice, today, status, dday))
    add("")

    add("## 한눈에 보는 핵심 요약")
    add("")
    add("| 구분 | 내용 |")
    add("| --- | --- |")
    for label, value in _summary_rows(notice, today):
        add(f"| {label} | {value} |")
    add("")

    add("## 청약 일정")
    add("")
    add("| 일정 | 날짜 |")
    add("| --- | --- |")
    for label, value in _schedule_rows(notice):
        add(f"| {label} | {value} |")
    add("")

    if notice.house_types:
        add("## 주택형별 공급 세대수와 분양가")
        add("")
        add("| 주택형 | 공급면적 | 공급세대 | 특별공급 | 분양가(최고) |")
        add("| --- | --- | --- | --- | --- |")
        for house_type in _sorted_types(notice):
            pyeong = house_type.area_pyeong
            add(
                f"| {house_type.house_ty} "
                f"| {house_type.supply_area}㎡{f' ({pyeong})' if pyeong else ''} "
                f"| {_units(house_type.supply_units)} "
                f"| {_units(house_type.special_units)} "
                f"| {fmt_won(house_type.top_price_manwon)} |"
            )
        add("")
        add(_price_comment(notice))
        add("")

    if notice.competition:
        add("## 청약 경쟁률")
        add("")
        add("| 주택형 | 순위 | 거주지역 | 공급 | 접수 | 경쟁률 |")
        add("| --- | --- | --- | --- | --- | --- |")
        for row in notice.competition[:20]:
            add(
                f"| {row.house_ty} | {row.rank} | {row.reside_area} "
                f"| {_units(row.supply_units)} "
                f"| {f'{row.request_count:,}건' if row.request_count is not None else '-'} "
                f"| {row.rate or '-'} |"
            )
        add("")

    add("## 청약 전 체크리스트")
    add("")
    for item in _checklist(notice):
        add(f"- [ ] {item}")
    add("")

    add("## 이런 분께 추천")
    add("")
    for line in _recommendation(notice):
        add(f"- {line}")
    add("")

    add("## 마무리")
    add("")
    add(_closing(notice, today, status, dday))
    add("")
    add("> " + DISCLAIMER)
    add("")

    tags = _tags(notice)
    add(" ".join(f"#{tag}" for tag in tags))
    add("")

    markdown = "\n".join(md)
    return BlogPost(
        title=titles[0],
        markdown=markdown,
        html=_markdown_to_html(markdown, titles[0]),
        titles=titles,
        tags=tags,
        filename_stem=_safe_name(f"블로그_{notice.name}"),
    )


# ---------------------------------------------------------------------------
# 여러 건 총정리
# ---------------------------------------------------------------------------

def _roundup_post(
    notices: list[Notice], today: _dt.date, keyword: str, regions: list[str]
) -> BlogPost:
    region_text = "·".join(regions) if regions else "수도권"
    focus = keyword.strip() or f"{region_text} 청약"
    titles = [
        f"{today:%Y년 %m월} {region_text} 청약 일정 총정리 ({len(notices)}곳)",
        f"이번 달 {region_text} 분양 일정 한눈에 | 분양가·세대수 정리",
        f"{focus} 정리 - 접수일·당첨자발표일 모아보기",
    ]
    open_now = [n for n in notices if n.status(today) == STATUS_OPEN]
    upcoming = [n for n in notices if n.status(today) == STATUS_UPCOMING]

    md: list[str] = []
    add = md.append
    add(f"# {titles[0]}")
    add("")
    lead = (
        f"{fmt_date(today)} 기준으로 {region_text}에서 청약을 진행하거나 곧 시작하는 단지를 정리했습니다. "
        f"모두 **{len(notices)}곳**이고, 이 중 지금 접수 중인 곳이 {len(open_now)}곳, "
        f"접수를 앞둔 곳이 {len(upcoming)}곳입니다. "
        "일정·분양가·세대수를 표로 모았으니 관심 단지부터 확인해 보세요."
    )
    add(lead)
    add("")

    add("## 전체 일정 한눈에 보기")
    add("")
    add("| 상태 | 단지명 | 지역 | 접수기간 | 당첨자발표 | 세대수 | 분양가 |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    for notice in notices:
        status = notice.status(today)
        dday = dday_text(notice, today)
        badge = status if dday in ("", status) else f"{status} {dday}"
        add(
            f"| {badge} | **{notice.name}** | {notice.region} "
            f"| {fmt_range(notice.first_receipt, notice.last_receipt)} "
            f"| {fmt_date(notice.winner_date)} "
            f"| {_units(notice.total_units)} | {notice.price_text} |"
        )
    add("")

    add("## 단지별 상세")
    add("")
    for index, notice in enumerate(notices, 1):
        add(f"### {index}. {notice.name} ({notice.region})")
        add("")
        add("| 구분 | 내용 |")
        add("| --- | --- |")
        for label, value in _summary_rows(notice, today):
            add(f"| {label} | {value} |")
        add("")
        if notice.house_types:
            add("| 주택형 | 공급세대 | 분양가(최고) |")
            add("| --- | --- | --- |")
            for house_type in _sorted_types(notice):
                add(
                    f"| {house_type.house_ty} | {_units(house_type.supply_units)} "
                    f"| {fmt_won(house_type.top_price_manwon)} |"
                )
            add("")
        add(_one_liner(notice, today))
        add("")

    add("## 청약 전 꼭 확인할 것")
    add("")
    for item in _general_checklist():
        add(f"- [ ] {item}")
    add("")
    add("> " + DISCLAIMER)
    add("")

    tags = _roundup_tags(notices, regions, today)
    add(" ".join(f"#{tag}" for tag in tags))
    add("")

    markdown = "\n".join(md)
    return BlogPost(
        title=titles[0],
        markdown=markdown,
        html=_markdown_to_html(markdown, titles[0]),
        titles=titles,
        tags=tags,
        filename_stem=_safe_name(f"블로그_{region_text}청약"),
    )


def _empty_post(keyword: str, today: _dt.date) -> BlogPost:
    title = f"{keyword or '수도권'} 청약 정보"
    markdown = (
        f"# {title}\n\n"
        f"{fmt_date(today)} 기준으로 조건에 맞는 공고를 찾지 못했습니다.\n\n"
        "- 검색어를 줄여 보세요 (예: '반포 래미안' → '반포')\n"
        "- 수집 범위(일수)를 늘려 보세요\n"
        "- 지역·유형 선택을 넓혀 보세요\n\n"
        f"> {DISCLAIMER}\n"
    )
    return BlogPost(
        title=title,
        markdown=markdown,
        html=_markdown_to_html(markdown, title),
        titles=[title],
        filename_stem=_safe_name(f"블로그_{title}"),
    )


# ---------------------------------------------------------------------------
# 문장 만들기
# ---------------------------------------------------------------------------

def _kind_word(notice: Notice) -> str:
    if notice.kind == "무순위":
        return "무순위 청약(줍줍)"
    if notice.kind == "오피스텔":
        return "오피스텔 청약"
    if notice.kind == "공공지원민간임대":
        return "공공지원 민간임대 청약"
    return "청약"


def _lead_paragraph(notice: Notice, today: _dt.date, status: str, dday: str) -> str:
    place = notice.hot_tags[0] if notice.hot_tags else (notice.address.split()[1] if len(notice.address.split()) > 1 else notice.region)
    units = _units(notice.total_units)
    schedule = fmt_range(notice.first_receipt, notice.last_receipt)
    parts = [
        f"{notice.region} {place}에 공급되는 **{notice.name}** {_kind_word(notice)} 정보를 정리했습니다."
    ]
    if notice.total_units:
        parts.append(f"총 {units} 규모이며, 접수는 {schedule}에 진행됩니다.")
    else:
        parts.append(f"접수는 {schedule}에 진행됩니다.")
    if status == STATUS_OPEN:
        parts.append("**지금 접수가 진행 중**이니 마감일을 꼭 확인하세요.")
    elif status == STATUS_UPCOMING and dday:
        parts.append(f"접수 시작까지 **{dday}** 남았습니다.")
    elif status == STATUS_WAITING_RESULT:
        parts.append(f"접수는 끝났고 당첨자 발표는 {fmt_date(notice.winner_date)}입니다.")
    elif status == STATUS_CLOSED:
        parts.append("접수는 마감된 공고로, 기록 정리용으로 참고하세요.")
    low, _high = notice.price_range
    if low:
        parts.append(f"분양가는 {notice.price_text} 수준입니다.")
    return " ".join(parts)


def _summary_rows(notice: Notice, today: _dt.date) -> list[tuple[str, str]]:
    status = notice.status(today)
    dday = dday_text(notice, today)
    rows = [
        ("단지명", notice.name),
        ("위치", notice.address or "-"),
        ("공급유형", _kind_text(notice)),
        ("공급규모", _units(notice.total_units)),
        ("주택형", notice.area_summary),
        ("분양가", notice.price_text),
        ("모집공고일", fmt_date(notice.notice_date)),
        ("접수기간", fmt_range(notice.first_receipt, notice.last_receipt)),
        ("당첨자발표", fmt_date(notice.winner_date)),
        ("계약기간", fmt_range(notice.contract_start, notice.contract_end)),
        ("입주예정", fmt_month(notice.move_in)),
        ("현재 상태", f"{status}{f' ({dday})' if dday and dday != status else ''}"),
    ]
    if notice.builder:
        rows.append(("시공사", notice.builder))
    if notice.developer:
        rows.append(("사업주체", notice.developer))
    regulations = [
        label for label, value in (
            ("투기과열지구", notice.speculation_zone),
            ("조정대상지역", notice.adjusted_zone),
            ("분양가상한제", notice.price_cap),
        ) if value == "해당"
    ]
    if regulations:
        rows.append(("규제 지역", ", ".join(regulations)))
    if notice.phone:
        rows.append(("문의처", notice.phone))
    return rows


def _kind_text(notice: Notice) -> str:
    parts: list[str] = []
    for value in (notice.house_secd_nm, notice.house_dtl_secd_nm, notice.rent_secd_nm, notice.kind):
        value = (value or "").strip()
        if value and value not in parts:
            parts.append(value)
    return " · ".join(parts) if parts else "-"


def _schedule_rows(notice: Notice) -> list[tuple[str, str]]:
    rows = [
        ("모집공고일", fmt_date(notice.notice_date)),
        ("특별공급 접수", fmt_range(notice.special_start, notice.special_end)),
        ("1순위 (해당지역)", fmt_range(notice.rank1_start, notice.rank1_end)),
        ("1순위 (기타지역)", fmt_range(notice.rank1_etc_start, notice.rank1_etc_end)),
        ("2순위", fmt_range(notice.rank2_start, notice.rank2_end)),
        ("접수", fmt_range(notice.receipt_start, notice.receipt_end)),
        ("당첨자 발표", fmt_date(notice.winner_date)),
        ("계약", fmt_range(notice.contract_start, notice.contract_end)),
        ("입주 예정", fmt_month(notice.move_in)),
    ]
    return [(label, value) for label, value in rows if value not in ("-", "")]


def _price_comment(notice: Notice) -> str:
    low, high = notice.price_range
    if low is None:
        return ""
    bits = [f"분양가는 최저 {fmt_won(low)}, 최고 {fmt_won(high)}입니다."]
    if notice.price_cap == "해당":
        bits.append("분양가상한제 적용 단지라 주변 시세 대비 가격 경쟁력을 따져볼 만합니다.")
    smallest = min(
        (t for t in notice.house_types if t.top_price_manwon),
        key=lambda t: to_int(t.house_ty.split(".")[0]) or 0,
        default=None,
    )
    if smallest is not None:
        bits.append(
            f"가장 작은 {smallest.house_ty} 기준으로도 {fmt_won(smallest.top_price_manwon)}이므로, "
            "계약금·중도금 일정과 대출 가능 금액을 미리 계산해 두는 것이 좋습니다."
        )
    return " ".join(bits)


def _checklist(notice: Notice) -> list[str]:
    items = [
        "청약통장 가입 기간과 예치금 기준을 충족하는지 확인",
        "해당지역 거주 요건(거주 기간)을 만족하는지 확인",
        "무주택 세대구성원 여부와 세대원 전원의 주택 소유 이력 확인",
        "특별공급 대상(신혼부부·생애최초·다자녀·노부모부양·기관추천)에 해당하는지 확인",
    ]
    if notice.kind == "무순위":
        items = [
            "무순위(줍줍)는 청약통장이 필요 없는 경우가 많으니 공고문의 자격 조건 확인",
            "거주지역 제한(해당 시·도 거주 등)이 있는지 확인",
            "잔금 일정이 짧을 수 있으니 자금 계획을 먼저 세우기",
            "당첨 시 재당첨 제한이 적용되는지 확인",
        ]
    if notice.speculation_zone == "해당" or notice.adjusted_zone == "해당":
        items.append("규제지역이므로 대출 한도(LTV)와 전매제한·실거주 의무 확인")
    if notice.price_cap == "해당":
        items.append("분양가상한제 적용 단지의 전매제한 기간과 실거주 의무 확인")
    items.append(f"모집공고문 원문 확인 (문의: {notice.phone or '청약홈'})")
    items.append("계약금·중도금 납부 일정과 중도금 대출 가능 여부 확인")
    return items


def _general_checklist() -> list[str]:
    return [
        "청약통장 가입기간·예치금 기준 충족 여부",
        "해당지역 거주 요건과 거주 기간",
        "무주택 여부 및 세대원 주택 소유 이력",
        "특별공급 해당 유형 확인 (신혼·생애최초·다자녀·노부모·기관추천)",
        "규제지역 여부에 따른 대출 한도와 전매제한·실거주 의무",
        "계약금·중도금 일정과 자금 조달 계획",
        "청약홈 모집공고문 원문 재확인",
    ]


def _recommendation(notice: Notice) -> list[str]:
    lines: list[str] = []
    low, _ = notice.price_range
    if notice.kind == "무순위":
        lines.append("청약통장 없이도 도전해 보고 싶은 분")
        lines.append("자금이 준비되어 있어 짧은 계약 일정도 소화할 수 있는 분")
    if notice.house_types:
        small = [t for t in notice.house_types if (to_int(t.house_ty.split(".")[0]) or 0) <= 60]
        if small:
            lines.append("59㎡ 이하 소형 평형을 찾는 1~2인 가구 및 신혼부부")
        large = [t for t in notice.house_types if (to_int(t.house_ty.split(".")[0]) or 0) >= 100]
        if large:
            lines.append("100㎡ 이상 중대형이 필요한 다자녀·확장 가구")
    if notice.hot_tags:
        lines.append(f"{', '.join(notice.hot_tags[:3])} 생활권을 선호하는 실수요자")
    if low and low <= 60000:
        lines.append("초기 자금 부담을 줄이고 싶은 실수요자")
    if notice.house_dtl_secd_nm == "국민":
        lines.append("국민주택(공공분양) 자격 요건을 갖춘 무주택 실수요자")
    if not lines:
        lines.append(f"{notice.region} 지역 내 신축 아파트를 찾는 실수요자")
    return lines


def _closing(notice: Notice, today: _dt.date, status: str, dday: str) -> str:
    where = ", ".join(notice.hot_tags[:2]) or notice.region or "수도권"
    parts = [f"{with_josa(notice.name, '은')} {notice.region} {where} 생활권의 신규 공급 단지입니다."]
    if status == STATUS_UPCOMING:
        parts.append(
            f"접수 시작일({fmt_date(notice.first_receipt)})까지 {dday} 남았으니, "
            "청약통장 예치금과 거주 요건을 미리 점검해 두세요."
        )
    elif status == STATUS_OPEN:
        parts.append(f"마감일({fmt_date(notice.last_receipt)})을 넘기지 않도록 서둘러 접수하세요.")
    elif status == STATUS_WAITING_RESULT:
        parts.append(f"{fmt_date(notice.winner_date)} 당첨자 발표 결과를 기다려 보겠습니다.")
    parts.append("다음 글에서는 인근 단지 시세와 비교해 보겠습니다.")
    return " ".join(parts)


def _one_liner(notice: Notice, today: _dt.date) -> str:
    status = notice.status(today)
    dday = dday_text(notice, today)
    bits = [f"👉 {notice.address or notice.region}"]
    if notice.total_units:
        bits.append(f"총 {_units(notice.total_units)}")
    if notice.price_text != "-":
        bits.append(f"분양가 {notice.price_text}")
    if status == STATUS_UPCOMING and dday:
        bits.append(f"접수까지 {dday}")
    elif status == STATUS_OPEN:
        bits.append("접수 진행 중")
    return " · ".join(bits)


def _tags(notice: Notice) -> list[str]:
    tags = ["청약", "청약일정", "분양정보"]
    tags.append(_safe_tag(notice.name))
    if notice.region:
        tags.append(f"{notice.region}청약")
    for hot in notice.hot_tags[:3]:
        tags.append(f"{hot}청약")
    if notice.builder:
        tags.append(_safe_tag(notice.builder))
    if notice.kind == "무순위":
        tags += ["무순위청약", "줍줍"]
    if notice.kind == "오피스텔":
        tags.append("오피스텔청약")
    tags.append("아파트분양")
    seen: list[str] = []
    for tag in tags:
        if tag and tag not in seen:
            seen.append(tag)
    return seen[:15]


def _roundup_tags(notices: list[Notice], regions: list[str], today: _dt.date) -> list[str]:
    tags = ["청약", "청약일정", "분양정보", "수도권청약", f"{today:%Y년%m월}청약"]
    for region in regions:
        tags.append(f"{region}청약")
    for notice in notices[:6]:
        for hot in notice.hot_tags[:1]:
            tags.append(f"{hot}청약")
    tags.append("아파트분양")
    seen: list[str] = []
    for tag in tags:
        if tag and tag not in seen:
            seen.append(tag)
    return seen[:15]


def _units(value: int | None) -> str:
    return f"{value:,}세대" if value else "-"


def _sorted_types(notice: Notice):
    return sorted(
        notice.house_types,
        key=lambda t: (to_int(t.house_ty.split(".")[0]) or 0, t.house_ty),
    )


def _safe_tag(text: str) -> str:
    return re.sub(r"[^\w가-힣]", "", text or "")


def _safe_name(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]', "_", text or "").strip()
    return (cleaned or "블로그초안")[:80]


# ---------------------------------------------------------------------------
# Markdown -> 붙여넣기용 HTML
# ---------------------------------------------------------------------------

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")

_HTML_HEAD = """<div style="max-width:760px;margin:0 auto;font-family:'Malgun Gothic','맑은 고딕',AppleSDGothicNeo,sans-serif;font-size:15px;line-height:1.75;color:#222;">
"""
_HTML_TAIL = "</div>\n"

_TABLE_STYLE = (
    'style="border-collapse:collapse;width:100%;margin:12px 0;font-size:14px;"'
)
_TH_STYLE = (
    'style="border:1px solid #d6d9de;padding:8px 10px;background:#f4f6f8;'
    'text-align:left;font-weight:700;white-space:nowrap;"'
)
_TD_STYLE = 'style="border:1px solid #d6d9de;padding:8px 10px;"'


def _inline(text: str) -> str:
    escaped = html.escape(text)
    return _BOLD_RE.sub(r"<strong>\1</strong>", escaped)


def _markdown_to_html(markdown: str, title: str) -> str:
    """이 프로그램이 만든 Markdown 만 다루는 작은 변환기."""
    out: list[str] = [_HTML_HEAD]
    lines = markdown.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        if stripped.startswith("|"):
            table, index = _consume_table(lines, index)
            out.append(table)
            continue

        if stripped.startswith("### "):
            out.append(
                f'<h3 style="margin:26px 0 10px;font-size:19px;">{_inline(stripped[4:])}</h3>'
            )
        elif stripped.startswith("## "):
            out.append(
                '<h2 style="margin:32px 0 12px;padding-bottom:6px;'
                'border-bottom:2px solid #2f6fed;font-size:22px;">'
                f"{_inline(stripped[3:])}</h2>"
            )
        elif stripped.startswith("# "):
            out.append(
                f'<h1 style="margin:0 0 18px;font-size:26px;line-height:1.4;">{_inline(stripped[2:])}</h1>'
            )
        elif stripped.startswith("> "):
            out.append(
                '<blockquote style="margin:20px 0;padding:12px 16px;background:#f7f8fa;'
                'border-left:4px solid #2f6fed;color:#555;font-size:13px;">'
                f"{_inline(stripped[2:])}</blockquote>"
            )
        elif stripped.startswith("- ") or stripped.startswith("* "):
            items, index = _consume_list(lines, index)
            out.append(items)
            continue
        elif stripped.startswith("#"):
            out.append(f'<p style="margin:16px 0;color:#2f6fed;">{_inline(stripped)}</p>')
        else:
            out.append(f'<p style="margin:14px 0;">{_inline(stripped)}</p>')
        index += 1

    out.append(_HTML_TAIL)
    return "".join(out)


def _consume_table(lines: list[str], index: int) -> tuple[str, int]:
    rows: list[list[str]] = []
    while index < len(lines) and lines[index].strip().startswith("|"):
        cells = [c.strip() for c in lines[index].strip().strip("|").split("|")]
        if not all(set(c) <= set("-: ") and c for c in cells):
            rows.append(cells)
        index += 1
    if not rows:
        return "", index
    head, *body = rows
    parts = [f"<table {_TABLE_STYLE}><thead><tr>"]
    parts += [f"<th {_TH_STYLE}>{_inline(c)}</th>" for c in head]
    parts.append("</tr></thead><tbody>")
    for row in body:
        parts.append("<tr>")
        parts += [f"<td {_TD_STYLE}>{_inline(c)}</td>" for c in row]
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "".join(parts), index


def _consume_list(lines: list[str], index: int) -> tuple[str, int]:
    items: list[str] = []
    while index < len(lines):
        stripped = lines[index].strip()
        if not (stripped.startswith("- ") or stripped.startswith("* ")):
            break
        text = stripped[2:]
        if text.startswith("[ ] "):
            text = "☐ " + text[4:]
        elif text.startswith("[x] "):
            text = "☑ " + text[4:]
        items.append(f'<li style="margin:6px 0;">{_inline(text)}</li>')
        index += 1
    return (
        '<ul style="margin:12px 0;padding-left:22px;">' + "".join(items) + "</ul>",
        index,
    )

"""수도권(서울·경기·인천) 판별과 '유명지역' 태깅.

공고 데이터의 공급지역명(SUBSCRPT_AREA_CODE_NM)은 '서울', '경기', '인천'처럼
짧게 오는 경우가 많지만, 값이 비어 있거나 표기가 흔들리는 공고도 있어
공급위치 주소(HSSPLY_ADRES)로도 한 번 더 판별합니다.
"""

from __future__ import annotations

# 지역 키 -> (표시 이름, 지역명/주소에서 찾을 표기들)
CAPITAL_AREA: dict[str, tuple[str, tuple[str, ...]]] = {
    "서울": ("서울", ("서울특별시", "서울시", "서울")),
    "경기": ("경기", ("경기도", "경기")),
    "인천": ("인천", ("인천광역시", "인천시", "인천")),
}

#: 기본 수집 대상. 사용자가 GUI/설정에서 바꿀 수 있습니다.
DEFAULT_REGIONS: tuple[str, ...] = ("서울", "경기", "인천")

#: 블로그 조회수가 잘 나오는 '관심지역' 키워드.
#: 공고의 주소·단지명에 아래 단어가 있으면 리포트에 [관심지역] 표시를 붙입니다.
HOT_AREAS: dict[str, tuple[str, ...]] = {
    "서울": (
        "반포", "잠원", "서초", "방배", "압구정", "청담", "삼성동", "대치", "도곡",
        "개포", "일원", "수서", "잠실", "송파", "가락", "문정", "둔촌", "고덕",
        "상일", "흑석", "노량진", "여의도", "목동", "마곡", "상암", "아현",
        "북아현", "홍제", "은평", "장위", "이문", "휘경", "청량리", "전농", "제기동",
        "용산", "한남", "성수", "왕십리", "행당", "노원", "상계", "중계",
    ),
    "경기": (
        "판교", "분당", "정자", "수내", "위례", "과천", "광명", "철산", "하안",
        "안양", "평촌", "산본", "의왕", "군포", "하남", "미사", "감일", "교산",
        "동탄", "영통", "광교", "매교", "권선", "고양", "일산", "덕이", "삼송",
        "지축", "향동", "원흥", "다산", "별내", "구리", "김포", "한강신도시",
        "용인", "수지", "기흥", "성복", "안산", "부천", "중동", "시흥", "배곧",
        "평택", "고덕국제", "화성", "오산", "남양주", "왕숙",
    ),
    "인천": (
        "송도", "청라", "영종", "검단", "루원", "구월", "부평", "산곡",
        "계양", "작전", "미추홀", "주안", "동암", "서창",
    ),
}


def _haystack(*values: object) -> str:
    return " ".join(str(v) for v in values if v)


def detect_region(area_name: object, address: object = "") -> str | None:
    """공급지역명/주소로 '서울'·'경기'·'인천' 중 하나를 판별. 아니면 None."""
    text = _haystack(area_name, address)
    if not text.strip():
        return None
    # '서울'이 '서울특별시'에도 들어 있으므로 긴 표기부터 검사할 필요는 없지만,
    # 인천/경기 지명이 서울 주소에 섞이는 경우를 막으려고 지역명을 먼저 본다.
    for key, (_label, tokens) in CAPITAL_AREA.items():
        for token in tokens:
            if token in str(area_name or ""):
                return key
    for key, (_label, tokens) in CAPITAL_AREA.items():
        for token in tokens:
            if str(address or "").startswith(token):
                return key
    for key, (_label, tokens) in CAPITAL_AREA.items():
        for token in tokens:
            if token in text:
                return key
    return None


def is_capital_area(area_name: object, address: object = "") -> bool:
    """수도권(서울/경기/인천) 공고인지."""
    return detect_region(area_name, address) is not None


def hot_area_tags(region: str | None, *texts: object) -> list[str]:
    """단지명·주소에서 발견한 '관심지역' 키워드 목록."""
    text = _haystack(*texts)
    if not text:
        return []
    pools: list[tuple[str, ...]] = []
    if region and region in HOT_AREAS:
        pools.append(HOT_AREAS[region])
    else:
        pools.extend(HOT_AREAS.values())
    found: list[str] = []
    for pool in pools:
        for word in pool:
            if word in text and word not in found:
                found.append(word)
    return found

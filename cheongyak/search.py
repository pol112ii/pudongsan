"""'반포 래미안' 같은 블로그 제목 형태의 검색어 처리.

- 띄어쓰기로 나눈 단어를 모두 포함(AND)하는 공고를 먼저 찾고,
- 하나도 없으면 하나라도 포함(OR)하는 공고를 '느슨한 검색' 결과로 돌려줍니다.
- 앞에 '-'를 붙인 단어는 제외 조건입니다. (예: "반포 -오피스텔")
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Notice

#: 검색어에서 떼어내도 되는 흔한 꼬리말
_STOPWORDS = {"청약", "분양", "정보", "일정", "모집공고", "공고", "아파트"}

_TOKEN_RE = re.compile(r'"[^"]+"|\S+')


@dataclass
class Query:
    include: list[str]
    exclude: list[str]
    raw: str = ""

    @property
    def is_empty(self) -> bool:
        return not self.include and not self.exclude


def parse_query(text: str) -> Query:
    include: list[str] = []
    exclude: list[str] = []
    for match in _TOKEN_RE.findall(text or ""):
        token = match.strip().strip('"')
        if not token:
            continue
        if token.startswith("-") and len(token) > 1:
            exclude.append(token[1:].lower())
        else:
            include.append(token.lower())

    # '반포 래미안 청약' 처럼 꼬리말이 붙어도 검색되도록, 꼬리말만 남지 않는 선에서 제거
    trimmed = [t for t in include if t not in _STOPWORDS]
    if trimmed:
        include = trimmed
    return Query(include=include, exclude=exclude, raw=(text or "").strip())


def score(notice: Notice, query: Query) -> int:
    """검색어가 어디에 걸렸는지에 따라 가중치를 준다. 0이면 미매치."""
    name = notice.name.lower()
    address = notice.address.lower()
    haystack = notice.search_text().lower()

    for token in query.exclude:
        if token in haystack:
            return 0

    if not query.include:
        return 1

    total = 0
    for token in query.include:
        if token in name:
            total += 5
        elif token in address:
            total += 3
        elif token in haystack:
            total += 1
    return total


def matches_all(notice: Notice, query: Query) -> bool:
    haystack = notice.search_text().lower()
    for token in query.exclude:
        if token in haystack:
            return False
    return all(token in haystack for token in query.include)


def search(notices: list[Notice], text: str) -> tuple[list[Notice], bool]:
    """(결과, 느슨한 검색이었는지) 를 돌려준다."""
    query = parse_query(text)
    if query.is_empty:
        return list(notices), False

    strict = [n for n in notices if matches_all(n, query)]
    loose = False
    if not strict:
        strict = [n for n in notices if score(n, query) > 0]
        loose = bool(strict)

    strict.sort(key=lambda n: (-score(n, query), _recency_key(n)))
    return strict, loose


def _recency_key(notice: Notice):
    """최신 공고가 위로 오도록 (날짜 없는 건 맨 뒤)."""
    date = notice.notice_date or notice.first_receipt
    return (date is None, -(date.toordinal() if date else 0))

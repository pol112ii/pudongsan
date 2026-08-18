"""메모장(고정폭 글꼴)에서 표가 반듯하게 보이도록 하는 폭 계산.

한글·한자는 영문 글자 2칸을 차지하므로 len() 으로 자리를 맞추면 어긋납니다.
"""

from __future__ import annotations

import unicodedata


def width(text: str) -> int:
    """화면에서 차지하는 칸 수."""
    total = 0
    for char in str(text):
        if unicodedata.combining(char):
            continue
        total += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return total


def ljust(text: str, size: int, fill: str = " ") -> str:
    text = str(text)
    return text + fill * max(size - width(text), 0)


def rjust(text: str, size: int, fill: str = " ") -> str:
    text = str(text)
    return fill * max(size - width(text), 0) + text


def truncate(text: str, size: int, ellipsis: str = "…") -> str:
    """폭 기준으로 자른다."""
    text = str(text)
    if width(text) <= size:
        return text
    limit = size - width(ellipsis)
    out: list[str] = []
    used = 0
    for char in text:
        char_width = width(char)
        if used + char_width > limit:
            break
        out.append(char)
        used += char_width
    return "".join(out) + ellipsis

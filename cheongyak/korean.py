"""한국어 조사(은/는, 이/가, 을/를 …) 자동 선택.

'래미안 원베일리 3차은(는)' 같은 어색한 문장을 막기 위한 도우미입니다.
"""

from __future__ import annotations

_PAIRS = {
    "은": ("은", "는"),
    "는": ("은", "는"),
    "이": ("이", "가"),
    "가": ("이", "가"),
    "을": ("을", "를"),
    "를": ("을", "를"),
    "과": ("과", "와"),
    "와": ("과", "와"),
    "으로": ("으로", "로"),
    "로": ("으로", "로"),
}

#: 숫자로 끝날 때의 받침 유무 (0,1,3,6,7,8 -> 받침 있음)
_DIGIT_BATCHIM = {
    "0": True, "1": True, "2": False, "3": True, "4": False,
    "5": False, "6": True, "7": True, "8": True, "9": False,
}

#: 영문 알파벳으로 끝날 때 (읽는 소리 기준)
_ALPHA_BATCHIM = set("lmnrLMNR")


def has_batchim(word: str, *, for_ro: bool = False) -> bool:
    """마지막 글자에 받침이 있는지. for_ro=True 면 'ㄹ' 받침을 없는 것으로 본다."""
    word = (word or "").strip()
    if not word:
        return False
    last = word[-1]
    code = ord(last)
    if 0xAC00 <= code <= 0xD7A3:
        jong = (code - 0xAC00) % 28
        if jong == 0:
            return False
        if for_ro and jong == 8:  # 'ㄹ' 받침은 '로'를 쓴다
            return False
        return True
    if last.isdigit():
        batchim = _DIGIT_BATCHIM[last]
        if for_ro and last in ("1", "7", "8", "0"):
            # 일/칠/팔/영 중 'ㄹ' 받침인 1 만 예외
            return last != "1"
        return batchim
    if last.isalpha():
        if for_ro and last in "lL":
            return False
        return last in _ALPHA_BATCHIM
    return False


def josa(word: str, particle: str) -> str:
    """단어에 맞는 조사를 돌려준다. josa('원베일리', '은') -> '는'"""
    pair = _PAIRS.get(particle)
    if pair is None:
        return particle
    with_batchim, without_batchim = pair
    for_ro = particle in ("으로", "로")
    return with_batchim if has_batchim(word, for_ro=for_ro) else without_batchim


def with_josa(word: str, particle: str) -> str:
    """'원베일리' + '은' -> '원베일리는'"""
    return f"{word}{josa(word, particle)}"

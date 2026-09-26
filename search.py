"""비슷한 사이트 이름 찾기.

- 대소문자, 띄어쓰기, 기호는 무시한다. ("Naver", "naver .com" -> "navercom")
- 한글은 자모로 풀어서 비교하므로 "네이바" 처럼 한 글자 오타도 잡힌다.
- 한 사이트에 여러 이름(별칭)을 달아두면 그중 가장 비슷한 것으로 점수를 매긴다.
"""

import re
import unicodedata
from difflib import SequenceMatcher

from storage import Entry

MIN_SCORE = 0.6


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"^(https?://)?(www\.)?", "", text)
    return re.sub(r"[^0-9a-z가-힣]", "", text)


def _jamo(text: str) -> str:
    # NFD 는 한글 음절을 초성/중성/종성 자모로 분해한다
    return unicodedata.normalize("NFD", text)


def score(query: str, name: str) -> float:
    q, n = normalize(query), normalize(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    if min(len(q), len(n)) >= 2 and (q in n or n in q):
        return 0.9
    return SequenceMatcher(None, _jamo(q), _jamo(n)).ratio()


def find(query: str, entries: list[Entry], limit: int = 5) -> list[tuple[float, Entry]]:
    """점수가 높은 순으로 (점수, 항목) 목록을 돌려준다."""
    scored = []
    for e in entries:
        best = max((score(query, alias) for alias in e.aliases), default=0.0)
        if best >= MIN_SCORE:
            scored.append((best, e))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:limit]


def is_confident(results: list[tuple[float, Entry]]) -> bool:
    """결과가 하나로 확실하면 바로 보여주고, 애매하면 고르게 한다."""
    if not results:
        return False
    if len(results) == 1:
        return True
    top, second = results[0][0], results[1][0]
    return top == 1.0 and second < 1.0 or top - second >= 0.15

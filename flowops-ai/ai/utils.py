"""Tien ich dung chung: chuan hoa tieng Viet, tach token, doc ngay thang."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Optional, Tuple


def nfkc(s: Optional[str]) -> str:
    return unicodedata.normalize("NFKC", s or "")


def unaccent(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


_STOP_RAW = """
và của là có cho các một những được đã sẽ đang để này đó khi thì mà cũng rất với trong ra vào
nhé nha ạ nhỉ thêm giúp mình tôi em anh chị ở từ tại về như hay hoặc nên cần phải bị lại cái
the a of to
"""
STOPWORDS = {unaccent(w) for w in _STOP_RAW.split()}


def tokens(s: str) -> list:
    out = []
    for t in re.findall(r"\w+", unaccent(nfkc(s)).lower()):
        if t in STOPWORDS:
            continue
        if len(t) > 1 or t.isdigit():
            out.append(t)
    return out


def dice(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return 2 * len(a & b) / (len(a) + len(b))


def to_date(value) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def split_sentences(text: str) -> list:
    parts = re.split(r"(?<=[.!?;])\s+|\n+", nfkc(text))
    return [p.strip(" \t.;") for p in parts if p and p.strip(" \t.;")]


# ---------------------------------------------------------------- ngay thang
_WEEKDAYS = {"hai": 0, "ba": 1, "tư": 2, "năm": 3, "sáu": 4, "bảy": 5, "2": 0, "3": 1, "4": 2, "5": 3, "6": 4, "7": 5}
_EN_WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_VAGUE = re.compile(
    r"(sớm nhất|càng sớm càng tốt|khi nào rảnh|lúc nào rảnh|khi nào có thời gian|"
    r"\bsớm\b|tuần sau|tháng sau|cuối tuần|tuần tới|tháng tới|dịp khác|\b(?:next meeting|next week|next month|asap|soon|later|end of (?:the )?week)\b)"
)


def _mk(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date_phrase(text: str, ref: date) -> Tuple[Optional[str], str]:
    """Tra ve (YYYY-MM-DD hoac None, status). status: ok | vague | none."""
    t = nfkc(text).lower()

    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        d = _mk(int(m[1]), int(m[2]), int(m[3]))
        if d:
            return d.isoformat(), "ok"

    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b", t)
    if m:
        y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        d = _mk(y, int(m[2]), int(m[1]))
        if d:
            return d.isoformat(), "ok"

    m = re.search(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])", t) or re.search(
        r"ngày\s*(\d{1,2})\s*tháng\s*(\d{1,2})", t
    )
    if m:
        d = _mk(ref.year, int(m[2]), int(m[1]))
        if d and d < ref - timedelta(days=60):
            d = _mk(ref.year + 1, int(m[2]), int(m[1]))
        if d:
            return d.isoformat(), "ok"

    if re.search(r"ngày kia|ngày mốt", t):
        return (ref + timedelta(days=2)).isoformat(), "ok"
    if re.search(r"ngày mai|hôm sau", t):
        return (ref + timedelta(days=1)).isoformat(), "ok"
    if re.search(r"hôm nay|trong hôm nay|ngay hôm nay", t):
        return ref.isoformat(), "ok"
    m = re.search(r"trong\s*(?:vòng\s*)?(\d{1,3})\s*ngày", t)
    if m:
        return (ref + timedelta(days=int(m[1]))).isoformat(), "ok"

    if re.search(r"chủ nhật", t):
        delta = (6 - ref.weekday()) % 7 or 7
        return (ref + timedelta(days=delta)).isoformat(), "ok"
    m = re.search(r"thứ\s+(hai|ba|tư|năm|sáu|bảy)\b", t)
    m = re.search(r"thứ\s+(hai|ba|tư|năm|sáu|bảy|[2-7])\b", t)
    if m:
        delta = (_WEEKDAYS[m[1]] - ref.weekday()) % 7 or 7
        return (ref + timedelta(days=delta)).isoformat(), "ok"

    if re.search(r"\bday after tomorrow\b", t):
        return (ref + timedelta(days=2)).isoformat(), "ok"
    if re.search(r"\btomorrow\b", t):
        return (ref + timedelta(days=1)).isoformat(), "ok"
    if re.search(r"\btoday\b", t):
        return ref.isoformat(), "ok"
    m = re.search(r"\b(?:within|in)\s+(\d{1,3})\s+days?\b", t)
    if m:
        return (ref + timedelta(days=int(m[1]))).isoformat(), "ok"
    m = re.search(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", t)
    if m:
        delta = (_EN_WEEKDAYS[m[1]] - ref.weekday()) % 7 or 7
        return (ref + timedelta(days=delta)).isoformat(), "ok"

    if _VAGUE.search(t):
        return None, "vague"
    return None, "none"

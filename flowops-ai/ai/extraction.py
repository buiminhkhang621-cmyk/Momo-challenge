"""D2 (hieu phan anh -> Case JSON) va D3 (tach cong viec -> Task JSON).

Moi ham: thu Gemini neu duoc truyen `llm`; loi/het quota -> roi ve heuristic offline.
Sau cung luon chay hau kiem chong hallucination (assignee/ma lo/so luong phai co trong van ban goc).
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional

from ai.llm_client import try_llm
from ai.utils import nfkc, parse_date_phrase, split_sentences, to_date

CATEGORIES = ("PACKAGING_DEFECT", "QUALITY_ISSUE", "EQUIPMENT_FAULT",
              "DELIVERY_ISSUE", "SAFETY_INCIDENT", "GENERAL")
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")

VERBS = [
    "kiểm tra", "kiểm định", "xác minh", "xác nhận", "sửa chữa", "sửa", "thay thế", "thay",
    "chụp", "gửi", "liên hệ", "gọi", "báo cáo", "hiệu chỉnh", "hiệu chuẩn", "đặt", "mua",
    "cập nhật", "chuẩn bị", "làm", "xử lý", "bảo trì", "vệ sinh", "phản hồi", "lắp", "tháo",
    "đo", "chạy thử", "kiểm kê", "thông báo", "ghi nhận", "lập", "soạn", "duyệt", "bổ sung",
    "hoàn tiền", "bồi thường", "rà soát", "theo dõi", "điều tra", "đánh giá", "kiểm soát",
    "tìm", "tìm lại", "tìm kiếm", "tra cứu", "tổng hợp", "tóm tắt", "liệt kê",
]
_VERB_RE = re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, VERBS), key=len, reverse=True)) + r")\b")
MODALS = ("sẽ", "cần", "phải", "đã", "vừa", "đang", "hãy", "nhớ")
TITLES = ("anh", "chị", "em", "cô", "chú", "bác", "thầy", "bạn")
STOP_CAPS = {
    "kiểm", "sửa", "thay", "chụp", "gửi", "liên", "báo", "máy", "lô", "khách", "cần", "phải", "nhớ",
    "tôi", "em", "mình", "anh", "chị", "hôm", "ngày", "thứ", "sau", "trước", "và", "nhưng", "ok",
    "dạ", "vâng", "được", "đã", "sẽ", "nếu", "vì", "do", "các", "mọi", "nhờ", "giao", "chuyển",
    "để", "theo", "về", "còn", "với", "bên", "team", "đội", "bộ", "phòng", "chúng", "đơn", "sản",
    "băng", "thiết", "xử", "đặt", "mua", "cập", "chuẩn", "làm", "bảo", "vệ", "phản", "lắp", "tháo",
    "đo", "lập", "soạn", "duyệt", "bổ", "hoàn", "rà", "theo", "điều", "đánh", "xác", "hiệu", "cho",
}
_TRIGGERS = ("giao cho", "chuyển cho", "phân công cho", "nhờ", "giao", "để")
_HEDGE = re.compile(r"(có thể|nên xem xét|xem xét|cân nhắc|thảo luận|chưa chốt|chưa rõ|chưa quyết|có nên|liệu)")
_BATCH = re.compile(r"\b([A-Z]{2,5}-\d{1,6})\b")
_QTY = re.compile(r"(\d{1,6})\s*(sản phẩm|sp|cái|chiếc|thùng|hộp|kiện|đơn vị|bộ|gói|pcs|chai|lon|túi)\b", re.I)

_SAFETY = ("cháy", "khét", "quá nhiệt", "chập điện", "nổ", "điện giật", "rò rỉ", "tai nạn", "nguy hiểm")
_DELIVERY = ("giao hàng", "giao trễ", "giao chậm", "vận chuyển", "thất lạc", "giao sai")
_PACKAGING = ("đóng gói", "bao bì", "packaging", "seal", "hàn nhiệt", "nhãn", "tem ")
_EQUIPMENT = ("máy", "thiết bị", "băng chuyền", "cảm biến", "động cơ", "dây chuyền")
_QUALITY = ("lỗi", "chất lượng", "hỏng", "nứt", "vỡ", "trầy", "móp", "méo", "bẩn", "sai quy cách")


# ------------------------------------------------------------------ helpers
def _ref(reference_date) -> date:
    return to_date(reference_date) or date.today()


def _words(clause: str) -> List[str]:
    return clause.replace(",", " ").split()


def _cap_name_tokens(words: List[str]) -> int:
    """So token ten rieng (viet hoa) lien tiep o dau danh sach (toi da 2)."""
    n = 0
    for w in words[:2]:
        if w[:1].isupper() and not w.isupper() and w.lower() not in STOP_CAPS and w.isalpha():
            n += 1
        else:
            break
    return n


def _starts_with_verb(words: List[str]) -> bool:
    rest = " ".join(words).lower()
    for m in MODALS:
        if rest.startswith(m + " "):
            rest = rest[len(m) + 1:]
            break
    return bool(_VERB_RE.match(rest))


def initial_name(clause: str) -> Optional[str]:
    """Ten nguoi o dau cau, ngay truoc dong tu ('Lan kiem tra may A' -> 'Lan')."""
    w = _words(nfkc(clause))
    if w and w[0].lower() in TITLES and len(w) > 1:
        w = w[1:]
    n = _cap_name_tokens(w)
    if n and _starts_with_verb(w[n:]):
        return " ".join(w[:n])
    return None


def find_assignee(clause: str, speaker: Optional[str] = None) -> Optional[str]:
    c = nfkc(clause)
    low = c.lower()
    for trig in _TRIGGERS:
        for m in re.finditer(r"(?<!\w)" + re.escape(trig) + r"\s+", low):
            w = _words(c[m.end():])
            if w and w[0].lower() in TITLES:
                w = w[1:]
            n = _cap_name_tokens(w)
            if n:
                return " ".join(w[:n])
    name = initial_name(c)
    if name:
        return name
    if speaker and re.search(r"(?<!\w)(tôi|em|mình)\s+(sẽ|xin|đảm nhận)|(?<!\w)để\s+(tôi|em|mình)\b", low):
        return speaker
    return None


def _clean_title(clause: str, assignee: Optional[str]) -> str:
    t = nfkc(clause).strip()
    date_pat = (r"(?:(?:trước|vào|đến|chậm nhất|xong trước|trong vòng|trong)\s+)?"
                r"(?:ngày\s+)?(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?|ngày mai|ngày kia|ngày mốt|hôm nay|"
                r"thứ\s+(?:hai|ba|tư|năm|sáu|bảy)|chủ nhật|\d{1,3}\s*ngày)")
    t = re.sub(date_pat, "", t, flags=re.I)
    t = re.sub(r"\b(khi nào rảnh|lúc nào rảnh|càng sớm càng tốt|sớm nhất|sớm)\b", "", t, flags=re.I)
    if assignee:
        who = r"(?:anh|chị|em|cô|chú|bác|thầy|bạn)?\s*" + re.escape(assignee)
        t = re.sub(r"^(?:giao cho|giao|chuyển cho|phân công cho|nhờ|để)\s+" + who + r"\s+(?:sẽ\s+|cần\s+|phải\s+)?", "", t, flags=re.I)
        t = re.sub(r"^" + who + r"\s+(?:sẽ\s+|cần\s+|phải\s+)?", "", t, flags=re.I)
    t = re.sub(r"^(?:tôi|em|mình)\s+(?:sẽ\s+)?", "", t, flags=re.I)
    t = re.sub(r"\b(nhé|nha|ạ|nhỉ|nhá)\b[.!]*$", "", t.strip(), flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.;")
    return (t[:1].upper() + t[1:]) if t else nfkc(clause).strip()[:80]


# ---------------------------------------------------------------- validate
def validate_case(case: Dict[str, Any], source_text: str = "", reference_date=None) -> Dict[str, Any]:
    """Chuan hoa enum + hau kiem chong hallucination. Tra ve ban sao da lam sach."""
    ref = _ref(reference_date)
    c = dict(case)
    warnings = list(c.get("warnings") or [])
    missing = list(c.get("missing_information") or [])
    src = nfkc(source_text)
    src_low = src.lower()

    c["category"] = str(c.get("category", "")).upper() if str(c.get("category", "")).upper() in CATEGORIES else "GENERAL"
    c["priority"] = str(c.get("priority", "")).upper() if str(c.get("priority", "")).upper() in PRIORITIES else "MEDIUM"

    title = nfkc(str(c.get("title") or "")).strip() or src.strip().split("\n")[0]
    c["title"] = title[:197] + "..." if len(title) > 200 else title
    c["description"] = nfkc(str(c.get("description") or src)).strip() or c["title"]
    c["issue"] = nfkc(str(c.get("issue") or c["title"])).strip()

    batch = c.get("batch_or_product")
    if batch and src and str(batch).lower() not in src_low:
        warnings.append(f"hallucination_guard: đã bỏ mã lô/sản phẩm '{batch}' vì không có trong văn bản gốc.")
        batch = None
    c["batch_or_product"] = batch or None

    qty = c.get("quantity")
    try:
        qty = int(qty) if qty not in (None, "") else None
    except (TypeError, ValueError):
        qty = None
    if qty is not None and (qty <= 0 or (src and str(qty) not in re.findall(r"\d+", src))):
        warnings.append(f"hallucination_guard: đã bỏ số lượng '{qty}' vì không có trong văn bản gốc.")
        qty = None
    c["quantity"] = qty

    dl = to_date(c.get("deadline"))
    c["deadline"] = dl.isoformat() if dl else None
    if dl and dl < ref:
        warnings.append(f"Hạn chót {dl.isoformat()} nằm trong quá khứ so với ngày tham chiếu {ref.isoformat()}, cần kiểm tra lại.")

    quotes = []
    norm_src = re.sub(r"\s+", " ", src_low)
    for q in c.get("evidence_quotes") or []:
        if re.sub(r"\s+", " ", nfkc(str(q)).lower()).strip() in norm_src:
            quotes.append(str(q))
        else:
            warnings.append("hallucination_guard: đã bỏ 1 evidence_quote không khớp văn bản gốc.")
    c["evidence_quotes"] = quotes

    tasks = []
    for t in c.get("proposed_tasks") or []:
        t = dict(t)
        a = t.get("assignee")
        if a and src and nfkc(str(a)).lower() not in src_low:
            warnings.append(f"hallucination_guard: đã bỏ assignee '{a}' vì không có trong văn bản gốc.")
            t["assignee"] = None
        d = to_date(t.get("due_date"))
        t["due_date"] = d.isoformat() if d else None
        t.setdefault("source_excerpt", None)
        tasks.append(t)
    c["proposed_tasks"] = tasks

    for key, label in (("deadline", "deadline"), ("batch_or_product", "batch_or_product"), ("quantity", "quantity")):
        if c.get(key) is None and label not in missing:
            missing.append(label)
    if "assignee" not in missing and not any(t.get("assignee") for t in tasks):
        missing.append("assignee")
    c["missing_information"] = list(dict.fromkeys(missing))
    c["warnings"] = list(dict.fromkeys(warnings))
    try:
        c["confidence_hint"] = max(0.0, min(1.0, float(c.get("confidence_hint", 0.6))))
    except (TypeError, ValueError):
        c["confidence_hint"] = 0.6
    return c


# ---------------------------------------------------------------- D2 offline
def _classify_category(low: str) -> str:
    if any(k in low for k in _SAFETY):
        return "SAFETY_INCIDENT"
    if any(k in low for k in _DELIVERY):
        return "DELIVERY_ISSUE"
    if any(k in low for k in _PACKAGING):
        return "PACKAGING_DEFECT"
    if any(k in low for k in _EQUIPMENT):
        return "EQUIPMENT_FAULT"
    if any(k in low for k in _QUALITY):
        return "QUALITY_ISSUE"
    return "GENERAL"


def _classify_priority(low: str) -> str:
    if any(k in low for k in ("khẩn cấp", "nguy hiểm", "cháy", "khét", "dừng chuyền", "chập điện", "điện giật")):
        return "CRITICAL"
    if any(k in low for k in ("khiếu nại", "hoàn tiền", "bồi thường", "thiệt hại", "gấp", "lỗi", "hỏng", "nứt", "vỡ")):
        return "HIGH"
    if any(k in low for k in ("góp ý", "nhẹ", "đề xuất")):
        return "LOW"
    return "MEDIUM"


def _offline_case(text: str, ref: date) -> Dict[str, Any]:
    low = text.lower()
    sentences = split_sentences(text) or [text]
    batch = _BATCH.search(text)
    qtys = {int(m[1]) for m in _QTY.finditer(text)}
    warnings: List[str] = []
    qty = None
    if len(qtys) == 1:
        qty = next(iter(qtys))
    elif len(qtys) > 1:
        warnings.append("Số lượng mâu thuẫn trong văn bản: " + ", ".join(map(str, sorted(qtys))) + ". Cần xác nhận lại.")

    deadline = None
    for s in sentences:
        if re.search(r"(trước|hạn|deadline|chậm nhất|xong vào|hoàn thành vào|cần xử lý|phản hồi)", s.lower()):
            iso, status = parse_date_phrase(s, ref)
            if iso:
                deadline = iso
                break
            if status == "vague":
                warnings.append("Hạn chót mơ hồ (ví dụ 'sớm', 'tuần sau'), không thể chuẩn hóa thành ngày cụ thể.")

    key = re.compile(r"\d|lỗi|hỏng|nứt|khét|cháy|giao|đóng gói|máy|nhãn", re.I)
    quotes = [s for s in sentences if key.search(s)][:3] or sentences[:1]
    title = sentences[0]
    category = _classify_category(low)
    tasks = [{"title": "Kiểm tra và xác minh sự cố: " + title[:90], "assignee": None, "due_date": deadline,
              "source_excerpt": sentences[0]}]
    return {
        "title": title, "issue": title, "description": text, "category": category,
        "batch_or_product": batch.group(1) if batch else None, "quantity": qty,
        "priority": _classify_priority(low), "deadline": deadline,
        "proposed_tasks": tasks, "evidence_quotes": quotes, "missing_information": [],
        "warnings": warnings, "confidence_hint": 0.55,
    }


def extract_case(text: str, reference_date=None, source_type: str = "complaint", llm=None) -> Dict[str, Any]:
    ref = _ref(reference_date)
    text = nfkc(text).strip()
    data, info = try_llm(llm, "complaint_extraction", reference_date=ref.isoformat(),
                         source_type=source_type, text=text)
    notes: List[str] = []
    if data:
        case = dict(data)
        case["proposed_tasks"] = [
            {"title": t.get("title", ""), "assignee": t.get("assignee"), "due_date": t.get("due_date"),
             "source_excerpt": t.get("source_excerpt")}
            for t in (case.get("proposed_tasks") or []) if isinstance(t, dict) and t.get("title")
        ]
        engine = f"gemini:{info}"
    else:
        case = _offline_case(text, ref)
        engine = "offline"
        if llm is not None:
            notes.append(f"Không dùng được Gemini ({info}); đã dùng bộ phân tích offline (heuristic).")
    case["warnings"] = list(case.get("warnings") or []) + notes
    out = validate_case(case, text, ref)
    out["engine"] = engine
    return out


# ---------------------------------------------------------------- D3
def normalize_deadlines(tasks: List[Dict[str, Any]], reference_date=None) -> List[Dict[str, Any]]:
    """Chuan hoa due_date (YYYY-MM-DD) tu `due_date` hoac `deadline_text`; danh dau truong con thieu."""
    ref = _ref(reference_date)
    out = []
    for t in tasks:
        t = dict(t)
        notes = list(t.get("notes") or [])
        due = to_date(t.get("due_date"))
        if due is None and t.get("deadline_text"):
            iso, status = parse_date_phrase(str(t["deadline_text"]), ref)
            due = to_date(iso)
            if status == "vague":
                notes.append("Hạn chót mơ hồ, cần người dùng nhập ngày cụ thể.")
        t["due_date"] = due.isoformat() if due else None
        t.pop("deadline_text", None)
        unresolved = []
        if not t.get("assignee"):
            unresolved.append("assignee")
        if not t["due_date"]:
            unresolved.append("due_date")
        t["unresolved_fields"] = unresolved
        t["notes"] = notes
        out.append(t)
    return out


def _parse_speaker_line(line: str):
    m = re.match(r"^\s*([^\W\d_][\w ]{0,24}?)\s*:\s*(.+)$", line)
    if m and m.group(1)[:1].isupper() and len(m.group(1).split()) <= 3:
        return m.group(1).strip(), m.group(2).strip()
    return None, line.strip()


def _split_clauses(sentence: str) -> List[str]:
    parts = re.split(r"(,\s+|\s+và\s+)", sentence)
    clauses = [parts[0]]
    for i in range(1, len(parts), 2):
        sep, piece = parts[i], parts[i + 1] if i + 1 < len(parts) else ""
        if piece and initial_name(piece):
            clauses.append(piece)
        else:
            clauses[-1] += sep + piece
    return [c.strip() for c in clauses if c.strip()]



_EN_IGNORE = re.compile(
    r"\b(see you|break it up|finish meeting|go back to our room|celebration|party|champagne|"
    r"dancing on|have a break|thank you|thanks|good luck|sounds good|that's all|"
    r"see about that|think about that|think about it|stuff we can think about|wait and see)\b",
    re.I,
)
_EN_SELF_ASSIGN = re.compile(
    r"\b(i'll|i will|i'm gonna|i'm going to|i am going to|let me)\s+(?:be\s+)?"
    r"(put|send|write|prepare|check|update|make|create|review|complete|fill|delegate|delegating|"
    r"design|evaluate|fix|inspect|contact|email|share|upload|draft|summarize|finish|work|look|catch up|show|handle)\b",
    re.I,
)
_EN_ROLE_ASSIGN = re.compile(
    r"\b((?:industrial designer(?:\s+and\s+user interface designer)?|user interface designer|"
    r"industrial development centre|marketing expert|marketing|project manager))\b"
    r".{0,45}?\b(will|going to|gonna|to look at|to work|do the|work together|keeping busy with)\b",
    re.I,
)
_EN_ACTION_OBLIGATION = re.compile(
    r"\b(don't forget to|remember to|we(?:'ll| will| still)?\s+(?:have to|need to|must)\s+(?!see about|think about|wait)|"
    r"we(?:'re| are)\s+(?:all\s+)?(?:going to|gonna)\s+(?:go off and\s+)?(?:do|work|look|prepare|make|complete)|"
    r"we can all work|go off and (?:do|work on) our individual|have to fit in|have to fill|got about .*? to catch up|"
    r"check out\s+the\s+\w+|complete\s+(?:the\s+)?(?:final\s+)?questionnaire|"
    r"for the next meeting\s+.*?\b(?:look|work|do|prepare|design|evaluate))\b",
    re.I,
)


def _clean_en_title(clause: str) -> str:
    t = nfkc(clause).strip()
    t = re.sub(r"^(?:okay|ok|so|then|and|well|uh|um|yeah|yep|right)[,\s]+", "", t, flags=re.I)
    t = re.sub(r"\b(?:uh|um)\b", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.;")
    if len(t) > 90:
        t = t[:87].rstrip() + "..."
    return (t[:1].upper() + t[1:]) if t else nfkc(clause).strip()[:80]


def _detect_english_action(clause: str, speaker: Optional[str]) -> Optional[Dict[str, Any]]:
    low = nfkc(clause).lower()
    if _EN_IGNORE.search(low):
        return None
    m_role = _EN_ROLE_ASSIGN.search(clause)
    if m_role:
        return {
            "title": _clean_en_title(clause),
            "assignee": m_role.group(1).strip(),
            "deadline_text": clause,
            "source_excerpt": clause,
        }
    if _EN_SELF_ASSIGN.search(low):
        return {
            "title": _clean_en_title(clause),
            "assignee": speaker,
            "deadline_text": clause,
            "source_excerpt": clause,
        }
    if _EN_ACTION_OBLIGATION.search(low):
        return {
            "title": _clean_en_title(clause),
            "assignee": None,
            "deadline_text": clause,
            "source_excerpt": clause,
        }
    return None


def _offline_tasks(text: str, ref: date):

    tasks, notes = [], []
    for raw in nfkc(text).split("\n"):
        speaker, content = _parse_speaker_line(raw)
        for sentence in split_sentences(content):
            for clause in _split_clauses(sentence):
                low = clause.lower()
                has_verb = bool(_VERB_RE.search(low))
                reported = bool(re.search(r"\b(đã|vừa|đang)\b", low)) and not re.search(r"\b(sẽ|cần|phải|nhờ|giao|hãy)\b", low)
                if not has_verb or reported or _HEDGE.search(low):
                    en_task = _detect_english_action(clause, speaker)
                    if en_task:
                        tasks.append(en_task)
                    else:
                        notes.append(clause)
                    continue
                assignee = find_assignee(clause, speaker)
                tasks.append({
                    "title": _clean_title(clause, assignee), "assignee": assignee,
                    "deadline_text": clause, "source_excerpt": clause,
                })
    return tasks, notes


def extract_tasks(text: str, case_id: Optional[str] = None, reference_date=None, llm=None) -> Dict[str, Any]:
    ref = _ref(reference_date)
    text = nfkc(text).strip()
    warnings: List[str] = []
    data, info = try_llm(llm, "task_extraction", reference_date=ref.isoformat(),
                         case_id=case_id or "", text=text)
    if data and isinstance(data.get("tasks"), list):
        engine = f"gemini:{info}"
        tasks = []
        for t in data["tasks"]:
            if not isinstance(t, dict) or not t.get("title"):
                continue
            tasks.append({"title": str(t["title"]), "assignee": t.get("assignee"), "due_date": t.get("due_date"),
                          "deadline_text": t.get("deadline_text"), "source_excerpt": t.get("source_excerpt")})
        notes = [str(n) for n in data.get("non_actionable_notes") or []]
    else:
        engine = "offline"
        tasks, notes = _offline_tasks(text, ref)
        if llm is not None:
            warnings.append(f"Không dùng được Gemini ({info}); đã dùng bộ tách việc offline (heuristic).")

    low_src = text.lower()
    for t in tasks:  # chong bia ten nguoi phu trach
        a = t.get("assignee")
        if a and nfkc(str(a)).lower() not in low_src:
            warnings.append(f"hallucination_guard: đã bỏ assignee '{a}' vì không có trong văn bản gốc.")
            t["assignee"] = None
    tasks = normalize_deadlines(tasks, ref)
    for t in tasks:
        warnings.extend(t.get("notes") or [])
    missing = sorted({f for t in tasks for f in t["unresolved_fields"]})
    if "due_date" in missing:
        warnings.append("Có task chưa có hạn chót (due_date) - cần người dùng bổ sung trước khi duyệt.")
    if "assignee" in missing:
        warnings.append("Có task chưa có người phụ trách (assignee) - cần người dùng bổ sung trước khi duyệt.")
    return {"case_id": case_id, "proposed_tasks": tasks, "non_actionable_notes": notes,
            "missing_information": missing, "warnings": list(dict.fromkeys(warnings)), "engine": engine}

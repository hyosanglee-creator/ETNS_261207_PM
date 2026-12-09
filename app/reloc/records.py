"""③ 기록 카드: 통화·메일 메모나 자유 서술 기록을 붙여 넣으면 유의사항·요구사항·처리 기록·다음 할 일로 나눈다.

AI_API_KEY 가 있으면 Claude 가 분류하고, 없거나 실패하면 아래 규칙(키워드)으로 분류한다.
어느 쪽이든 결과는 초안이며, 담당자가 확인·수정한 뒤 저장한다.
"""
import re
from datetime import date, timedelta

from .rules import add_months

CAUTION_KW = ("어렵", "어려", "불가", "주의", "알레르기", "알러지", "선호", "편하", "편해", "싫어", "금지", "피해", "조심",
              "민감", "종교", "할랄", "채식", "못 ", "못해", "안 됨", "안됨", "prefer", "avoid", "allerg", "only")
REQUEST_KW = ("요청", "원함", "원한", "원해", "바란", "바람", "해 달", "해달", "해 주", "해주", "부탁", "희망", "필요하다", "want", "request")
NEXT_KW = ("예정", "다음 주", "다음주", "까지", "할 것", "확인 필요", "회신", "챙기", "보낼", "보내기", "todo", "follow")
FAMILY_KW = ("가족", "배우자", "아내", "남편", "자녀", "아이", "부모", "어머니", "아버지", "wife", "husband", "family")
CLIENT_KW = ("고객사", "인사팀", "HR", "hr ", "팀장", "과장", "책임")


def split_sentences(text):
    parts = []
    for line in (text or "").replace("\r", "").split("\n"):
        line = line.strip(" -•·*\t")
        if not line:
            continue
        for s in re.split(r"(?<=[.!?。])\s+|(?<=다\.)\s*|(?<=요\.)\s*", line):
            s = s.strip(" -•·*\t")
            if len(s) >= 2:
                parts.append(s)
    return parts


def _has(text, kws):
    low = text.lower()
    return any(k.lower() in low for k in kws)


def find_due(text, today=None):
    """'12월 20일', '12/20', '2026-12-20', '내일', '다음 주' 같은 날짜 표현 → 날짜"""
    today = today or date.today()
    m = re.search(r"(20\d{2})[-./](\d{1,2})[-./](\d{1,2})", text)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", text) or re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", text)
    if m:
        try:
            d = date(today.year, int(m[1]), int(m[2]))
            return d if d >= today - timedelta(days=30) else date(today.year + 1, int(m[1]), int(m[2]))
        except ValueError:
            return None
    if "내일" in text:
        return today + timedelta(days=1)
    if "모레" in text:
        return today + timedelta(days=2)
    if "다음 주" in text or "다음주" in text:
        return today + timedelta(days=7)
    if "다음 달" in text or "다음달" in text:
        return add_months(today, 1)
    return None


def classify_rule(text):
    """키워드 규칙 분류. [{note_type, content, requester, due_date}]"""
    rows = []
    for s in split_sentences(text):
        if _has(s, CAUTION_KW):
            t = "caution"
        elif _has(s, REQUEST_KW):
            t = "request"
        elif _has(s, NEXT_KW) or find_due(s):
            t = "next"
        else:
            t = "history"
        req = "family" if _has(s, FAMILY_KW) else ("client_hr" if _has(s, CLIENT_KW) else "self")
        rows.append({"note_type": t, "content": s, "requester": req,
                     "due_date": find_due(s) if t in ("next", "request") else None})
    return rows


def detect_channel(text):
    if re.search(r"통화|전화|call", text, re.I):
        return "phone"
    if re.search(r"메일|e-?mail", text, re.I):
        return "email"
    if re.search(r"카톡|메신저|whatsapp|zalo|telegram|line", text, re.I):
        return "chat"
    return "memo"


def detect_preferences(text):
    """기록에서 연락 선호를 찾아 사람 카드에 반영할 제안 (담당자가 체크해야 반영)"""
    out = {}
    pref = r"(편하|편해|선호|원하|원해|좋|prefer)"
    if re.search(r"영어.{0,12}" + pref, text) or re.search(r"english", text, re.I):
        out["language"] = "en"
    elif re.search(r"한국어.{0,12}" + pref, text):
        out["language"] = "ko"
    if re.search(r"메일.{0,8}" + pref, text) or re.search(r"(통화|전화).{0,6}(어렵|어려|힘들|안 ?돼)", text):
        out["contact_channel"] = "email"
    elif re.search(r"(통화|전화).{0,8}" + pref, text):
        out["contact_channel"] = "phone"
    elif re.search(r"(메신저|카톡|whatsapp|zalo).{0,8}" + pref, text, re.I):
        out["contact_channel"] = "chat"
    return out


def classify(text):
    """(rows, method). AI 가 켜져 있으면 AI, 아니면 규칙."""
    from ..ai import get_advisor

    advisor = get_advisor()
    if advisor.enabled:
        rows = advisor.classify_notes(text)
        if rows:
            for r in rows:
                r["due_date"] = find_due(r.get("due_hint") or "") or (find_due(r["content"]) if r["note_type"] in ("next", "request") else None)
            return rows, "ai"
    return classify_rule(text), "rule"

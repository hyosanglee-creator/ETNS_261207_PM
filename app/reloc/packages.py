"""② 원클릭 전달 패키지: 직원 + 상황 → 서류 체크리스트 · 한/영 안내문 · 기관 정보 · 관련 기한을 한 묶음으로.

이미 들어 있는 직원·고객사·기록 카드 정보를 그대로 쓰므로 담당자가 상황을 다시 설명할 필요가 없다.
만든 결과는 '초안'이고, 담당자가 미리보기에서 확인·수정한 뒤에만 기록(발송)된다.
"""
from collections import defaultdict
from datetime import date

from ..models import HOUSING_STATUS, Agency, PersonNote
from .engine import deadlines_for

EMERGENCY = [("119", "화재·구급 / Fire & Ambulance"), ("112", "경찰 / Police"),
             ("1345", "외국인종합안내센터 (다국어) / Immigration Contact Center")]


def preferred_lang(emp):
    """기록 카드의 언어 선호를 따른다: 한국어가 아니면 영어 안내문."""
    return "ko" if (emp.language or "en") == "ko" else "en"


def _fmt_won(v):
    return f"{int(v):,}원" if v else ""


def _match_region(agency, *texts):
    keys = [k.strip() for k in (agency.region or "").split(",") if k.strip()]
    hay = " ".join(t for t in texts if t)
    return any(k in hay for k in keys)


def pick_agencies(emp, kinds):
    """관할 출입국관서는 체류지 주소로, 병원·부동산 등은 고객사 제휴 기관을 먼저."""
    out = []
    common = Agency.query.filter_by(is_active=True, client_id=None).all()
    mine = [a for a in Agency.query.filter_by(is_active=True).all() if emp.client_id and a.client_id == emp.client_id]
    by_kind = defaultdict(list)
    for a in mine + common:
        by_kind[a.kind].append(a)
    for kind in kinds or []:
        cands = by_kind.get(kind, [])
        if kind == "immigration":
            hit = [a for a in cands if _match_region(a, emp.address)] or \
                  [a for a in cands if emp.client and _match_region(a, emp.client.address)]
            out.extend(hit[:1] or cands[:1])
        else:
            client_first = [a for a in cands if a.client_id] or cands
            out.extend(client_first[:2])
    return out


def _deadline_lines(emp, rule_codes):
    lines = []
    for d in deadlines_for(emp):
        if d.code in (rule_codes or []) and d.due and not d.done:
            lines.append(d)
    return sorted(lines, key=lambda d: d.due)


def _fill(text, ctx):
    try:
        return (text or "").format_map(defaultdict(str, ctx))
    except (ValueError, IndexError):  # 중괄호를 잘못 쓴 템플릿도 깨지지 않게
        return text or ""


def build(emp, tpl, lang=None):
    """미리보기용 묶음 (저장 전 초안)"""
    lang = lang or preferred_lang(emp)
    deadlines = _deadline_lines(emp, tpl.rule_codes)
    agencies = pick_agencies(emp, tpl.agency_kinds)
    office = next((a for a in agencies if a.kind == "immigration"), None)
    first = deadlines[0] if deadlines else None
    client = emp.client
    ctx = {
        "name": emp.name_ko, "name_en": emp.name_en or emp.name_ko, "visa": emp.visa_type or "",
        "client": client.name if client else "", "deadline": first.due.isoformat() if first else "",
        "deadline_title": first.rule.title if first else "", "deadline_title_en": first.rule.title_en if first else "",
        "office": office.name if office else "관할 출입국·외국인관서", "office_en": (office.name_en or office.name) if office else "the immigration office for your address",
        "office_addr": office.address if office else "", "housing_limit": _fmt_won(client.housing_limit) if client else "",
        "manager": emp.manager.display_name if emp.manager else "",
    }
    docs = [dict(d) for d in (tpl.docs or [])]
    if tpl.code in ("ARC", "EXTEND") and emp.visa_type in ("E-9", "H-2"):
        docs.append({"ko": "고용허가서 또는 근로계약서 사본", "en": "Copy of employment permit or labor contract"})
    if tpl.code == "HOUSING" and client and client.housing_limit:
        docs.append({"ko": f"임대 조건 확인서 (고객사 주택 한도 월 {_fmt_won(client.housing_limit)} 이내)",
                     "en": f"Lease terms within the company housing limit ({client.housing_limit:,} KRW / month)"})

    cautions = PersonNote.query.filter_by(employee_id=emp.id, note_type="caution", status="open").all()
    requirements = []
    if client:
        requirements = [n for n in client.open_notes if n.importance in ("critical", "high")][:4]

    def compose(lg):
        greet = f"{ctx['name_en']}님, 안녕하세요." if lg == "ko" else f"Dear {ctx['name_en']},"
        c = dict(ctx)
        if not c["deadline"]:
            c["deadline"] = "기준일 확정 후 안내 예정" if lg == "ko" else "date to be confirmed"
        if not c["housing_limit"]:
            c["housing_limit"] = "고객사 정책에 따름" if lg == "ko" else "per company policy"
        guide = _fill(tpl.guide_ko if lg == "ko" else (tpl.guide_en or tpl.guide_ko), c)
        parts = [greet, "", guide.strip(), ""]
        parts.append("■ 준비 서류" if lg == "ko" else "■ Documents to prepare")
        for d in docs:
            parts.append(f"  □ {d.get(lg) or d.get('ko')}")
        if deadlines:
            parts += ["", "■ 기한" if lg == "ko" else "■ Deadlines"]
            for d in deadlines:
                t = d.rule.title if lg == "ko" else d.rule.title_en
                parts.append(f"  - {t}: {d.due.isoformat()}")
        if agencies:
            parts += ["", "■ 기관 안내" if lg == "ko" else "■ Where to go"]
            for a in agencies:
                nm = a.name if lg == "ko" else (a.name_en or a.name)
                bits = [b for b in (a.address, a.phone) if b]
                parts.append(f"  - {nm}" + (f" ({', '.join(bits)})" if bits else ""))
                if a.booking:
                    parts.append(("    예약: " if lg == "ko" else "    Booking: ") + a.booking)
                if a.prep:
                    parts.append(("    준비: " if lg == "ko" else "    Bring: ") + a.prep)
        if tpl.code == "HOUSING" and emp.housing_reqs:
            mark = {"ok": "✓", "no": "✕", "pending": "…"}
            st_en = {"ok": "confirmed", "no": "not possible", "pending": "checking"}
            parts += ["", "■ 요청하신 집 요구사항 확인 결과" if lg == "ko" else "■ Your housing requests"]
            for r in sorted(emp.housing_reqs, key=lambda x: (not x.must, x.id)):
                st = HOUSING_STATUS[r.status] if lg == "ko" else st_en[r.status]
                tag = ("필수" if r.must else "희망") if lg == "ko" else ("must" if r.must else "nice to have")
                line = f"  {mark[r.status]} {r.content} ({tag}) — {st}"
                if r.memo and r.status != "pending":
                    line += f": {r.memo}"
                parts.append(line)
        if tpl.code == "HOSPITAL":
            parts += ["", "■ 응급 연락처" if lg == "ko" else "■ Emergency"]
            parts += [f"  - {n}: {label}" for n, label in EMERGENCY]
        parts += ["", "궁금한 점은 언제든 회신 주세요." if lg == "ko" else "Please reply if you have any questions.",
                  ctx["manager"] or "담당자"]
        return "\n".join(parts)

    if lang == "both":
        body = compose("en") + "\n\n" + "-" * 30 + "\n\n" + compose("ko")
        subject = f"[{tpl.title_en or tpl.title}] {ctx['name_en']} / {tpl.title}"
    else:
        body = compose(lang)
        subject = f"[{tpl.title}] {emp.name_ko}" if lang == "ko" else f"[{tpl.title_en or tpl.title}] {ctx['name_en']}"
    doc_names = [d.get("en") if lang == "en" else d.get("ko") for d in docs]
    return {"lang": lang, "subject": subject, "body": body, "docs": doc_names, "deadlines": deadlines,
            "agencies": agencies, "cautions": cautions, "requirements": requirements,
            "recipient": emp.email or "", "channel": emp.contact_channel or "email", "today": date.today()}

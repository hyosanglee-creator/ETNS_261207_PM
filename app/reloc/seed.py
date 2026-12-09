"""피벗용 샘플 데이터 (가상 데이터). 이미 들어 있으면 아무것도 하지 않는다 → 운영 DB 에서도 안전.

- 상황별 패키지 템플릿 8개, 기관 정보(출입국관서·제휴 기관·긴급 연락처)
- 샘플 직원(EMP001~013)의 릴로케이션 기준일, 사람 카드 기록, 고객사 요건
실제 업무에 쓰기 전에 기관 주소·관할과 법령은 반드시 최신 정보로 확인해야 한다.
"""
from datetime import date, datetime, timedelta

from ..extensions import db
from ..models import Agency, Client, DeadlineCheck, Employee, PackageTemplate, PersonNote, User
from .engine import infer_phase

HIKOREA_KO = ("하이코리아(www.hikorea.go.kr) → 방문예약 → 본인 인증 후 '{office}'와 업무를 골라 날짜를 예약하세요.\n"
              "2026년부터 방문 예약은 본인만 할 수 있어 회사가 대신 예약할 수 없습니다. 예약 화면을 캡처해 회신해 주세요.")
HIKOREA_EN = ("Go to HiKorea (www.hikorea.go.kr) → Visit Reservation, verify your identity, then choose '{office_en}' "
              "and the service to book a date.\nFrom 2026 only you can make this reservation (the company cannot book it for you). "
              "Please reply with a screenshot of your booking.")


def _docs(*pairs):
    return [{"ko": ko, "en": en} for ko, en in pairs]


TEMPLATES = [
    ("VISA_APPLY", "사증(비자) 신청", "Visa application", "bi-passport", 1, ["immigration"], ["VISA_APPLY"],
     _docs(("여권 원본 (유효기간 6개월 이상)", "Original passport (valid 6+ months)"),
           ("사증발급인정서 번호", "Visa issuance confirmation number"),
           ("여권용 사진 1매 (3.5×4.5cm, 6개월 이내)", "1 passport photo (3.5×4.5 cm, taken within 6 months)"),
           ("사증발급 신청서", "Visa application form")),
     "사증발급인정서가 발급되었습니다. 유효기간은 3개월이며 {deadline}까지 가까운 한국 대사관·영사관에 사증(비자)을 신청해야 합니다.\n"
     "신청 후 사증이 발급되면 발급일을 알려 주세요. 입국 기한(발급 후 3개월)을 함께 관리합니다.",
     "Your Certificate for Confirmation of Visa Issuance has been issued. It is valid for 3 months, so please apply for your visa "
     "at the nearest Korean embassy or consulate by {deadline}.\nOnce the visa is issued, please tell us the issue date so we can track "
     "your entry deadline (3 months after issuance)."),
    ("ARRIVAL", "입국 안내", "Arrival guide", "bi-airplane", 2, ["emergency"], ["ENTRY_BY", "HOUSING_READY"],
     _docs(("여권·사증", "Passport and visa"), ("입국 항공권", "Flight ticket"),
           ("숙소 주소 (한글·영문)", "Housing address (Korean & English)"), ("고용계약서 사본", "Copy of employment contract")),
     "{deadline}까지 입국해야 합니다(단수사증 유효기간 3개월). 항공권을 예약하면 일정을 회신해 주세요.\n"
     "숙소는 입국 전에 준비해 두며, 공항 도착 후 이동 방법을 따로 안내드립니다.",
     "You must enter Korea by {deadline} (a single-entry visa is valid for 3 months). Please send us your flight schedule once booked.\n"
     "Your housing will be ready before you arrive, and we will send directions from the airport."),
    ("ARC", "외국인등록", "Alien registration", "bi-person-vcard", 3, ["immigration"], ["ARC_REGISTER"],
     _docs(("여권 원본", "Original passport"), ("여권용 사진 1매 (3.5×4.5cm)", "1 passport photo (3.5×4.5 cm)"),
           ("통합신청서", "Integrated application form"), ("수수료 (수입인지)", "Fee (revenue stamp)"),
           ("체류지 입증서류 (임대차계약서 등)", "Proof of residence (lease contract, etc.)")),
     "입국일부터 90일 안({deadline}까지)에 외국인등록을 해야 합니다.\n" + HIKOREA_KO,
     "You must apply for alien registration within 90 days of entry (by {deadline}).\n" + HIKOREA_EN),
    ("ADDRESS", "체류지 변경신고", "Change of address report", "bi-house-check", 4, ["immigration"], ["ADDRESS_REPORT"],
     _docs(("외국인등록증", "Residence card"), ("새 임대차계약서 사본", "Copy of new lease contract"),
           ("체류지 변경신고서", "Change of address report form")),
     "이사한 날부터 15일 안({deadline}까지)에 체류지 변경신고를 해야 합니다. 주민센터 또는 관할 출입국관서에서 할 수 있습니다.\n" + HIKOREA_KO,
     "You must report your new address within 15 days of moving (by {deadline}). You can do this at the community center "
     "or the immigration office.\n" + HIKOREA_EN),
    ("EXTEND", "체류기간 연장", "Extension of stay", "bi-calendar-plus", 5, ["immigration"], ["STAY_EXTEND", "CLIENT_VISA_NOTICE"],
     _docs(("여권·외국인등록증", "Passport and residence card"), ("통합신청서", "Integrated application form"),
           ("고용계약서 또는 재직증명서", "Employment contract or certificate of employment"),
           ("체류지 입증서류", "Proof of residence"), ("수수료", "Fee")),
     "체류기간이 곧 만료됩니다. 회사 처리 기준일 {deadline}까지 연장 신청을 마쳐야 합니다(만료 4개월 전부터 신청 가능).\n" + HIKOREA_KO,
     "Your period of stay will expire soon. Please complete the extension application by {deadline} "
     "(you can apply from 4 months before expiry).\n" + HIKOREA_EN),
    ("HOUSING", "집 계약", "Housing contract", "bi-key", 6, ["realestate"], ["HOUSING_READY", "LEASE_NOTICE", "EXIT_HOUSING"],
     _docs(("여권 또는 외국인등록증", "Passport or residence card"), ("재직증명서", "Certificate of employment"),
           ("보증금 계좌 정보", "Deposit account details")),
     "숙소 계약 관련 안내입니다. 회사 지원 한도는 {housing_limit}이며, 한도를 넘는 조건은 계약 전에 담당자와 먼저 상의해 주세요.\n"
     "계약서는 서명 전에 사본을 보내 주시면 특약 사항을 함께 확인합니다.",
     "Here is the housing contract guide. The company housing support limit is {housing_limit} per month; please talk to us "
     "before signing anything above the limit.\nSend us a copy of the contract before you sign so we can check the special terms."),
    ("HOSPITAL", "병원 안내", "Hospital guide", "bi-hospital", 7, ["hospital"], [],
     _docs(("외국인등록증 또는 여권", "Residence card or passport"), ("건강보험증 (가입자)", "Health insurance card (if enrolled)"),
           ("복용 중인 약 목록", "List of current medicines")),
     "몸이 불편하시다니 걱정입니다. 아래 병원에서 진료받을 수 있습니다. 통역이 필요하면 1345(외국인종합안내센터)로 전화하세요.\n"
     "위급하면 바로 119에 전화하세요.",
     "We are sorry you are not feeling well. You can see a doctor at the hospital below. If you need an interpreter, call 1345 "
     "(Immigration Contact Center).\nIn an emergency, call 119 right away."),
    ("EXIT", "출국", "Departure", "bi-box-arrow-right", 8, ["immigration", "bank"], ["SETTLEMENT", "EXIT_HOUSING", "ARC_RETURN"],
     _docs(("외국인등록증 (출국 시 반납)", "Residence card (return when leaving)"), ("퇴직금·임금 수령 계좌", "Bank account for final pay"),
           ("숙소 열쇠·출입카드", "Housing keys and access card"), ("출국 항공권", "Departure flight ticket")),
     "출국 준비 안내입니다. 출국할 때 공항에서 외국인등록증을 반납해야 합니다. 퇴직금 등은 퇴사 후 14일 안({deadline} 전후)에 정산됩니다.\n"
     "출국 전까지 수령 계좌를 해지하지 마세요.",
     "Here is your departure checklist. You must return your residence card at the airport when you leave. Final pay is settled "
     "within 14 days after your last day.\nPlease do not close your bank account until you have received it."),
]

AGENCIES = [
    # 종류, 이름, 영문, 관할 키워드, 주소, 전화, 예약, 준비, 고객사
    ("immigration", "서울출입국·외국인청", "Seoul Immigration Office", "서울", "서울특별시 양천구 목동동로 151", "1345",
     "하이코리아 방문예약 (본인)", "여권·외국인등록증·사진", None),
    ("immigration", "수원출입국·외국인청", "Suwon Immigration Office", "수원,용인,화성,오산,평택,성남", "경기도 수원시 영통구 반달로 39", "1345",
     "하이코리아 방문예약 (본인)", "여권·외국인등록증·사진", None),
    ("immigration", "안산출입국·외국인사무소", "Ansan Immigration Office", "안산,시흥", "", "1345",
     "하이코리아 방문예약 (본인). 주소는 하이코리아 기관 안내에서 확인", "여권·외국인등록증·사진", None),
    ("immigration", "천안출입국·외국인사무소", "Cheonan Immigration Office", "천안,아산", "", "1345",
     "하이코리아 방문예약 (본인). 주소는 하이코리아 기관 안내에서 확인", "여권·외국인등록증·사진", None),
    ("emergency", "외국인종합안내센터", "Immigration Contact Center", "", "", "1345", "다국어 상담 (평일 09-22시)", "", None),
    ("bank", "가까운 은행 영업점", "Nearest bank branch", "", "", "", "출국 전 해외 송금·계좌 정리 상담", "여권·외국인등록증", None),
    ("hospital", "한빛 협력 내과의원 (가상)", "Hanbit Partner Clinic (sample)", "안산", "경기도 안산시 단원구 (가상 주소)", "031-000-1001",
     "전화 예약, 고객사 사번 말하면 우선 접수", "외국인등록증·건강보험증", "한빛정밀"),
    ("realestate", "원곡 행복공인중개사 (가상)", "Wongok Realty (sample)", "안산", "경기도 안산시 단원구 원곡동 (가상 주소)", "031-000-1002",
     "방문 전 전화", "재직증명서", "한빛정밀"),
    ("hospital", "아산 협력 정형외과 (가상)", "Asan Partner Orthopedics (sample)", "아산", "충남 아산시 둔포면 (가상 주소)", "041-000-2001",
     "산재·근골격 진료 협약", "외국인등록증", "대성로지스"),
    ("hospital", "판교 국제진료센터 (가상)", "Pangyo International Clinic (sample)", "성남", "경기도 성남시 분당구 (가상 주소)", "031-000-3001",
     "영어 진료 가능, 온라인 예약", "여권 또는 외국인등록증", "미래바이오텍"),
    ("realestate", "판교 글로벌 부동산 (가상)", "Pangyo Global Realty (sample)", "성남", "경기도 성남시 분당구 (가상 주소)", "031-000-3002",
     "영어 상담 가능", "재직증명서", "미래바이오텍"),
]

CLIENT_POLICY = {
    "한빛정밀": (60, 500_000, "주택 지원은 월 한도 내 실비. 한도 초과분은 본인 부담, 계약 전 고객사 인사팀 서면 승인."),
    "대성로지스": (None, 400_000, "숙소는 고객사 제공. 개인 계약 시 월 40만 원까지 지원, 보증금은 고객사 선지급 후 급여 공제."),
    "미래바이오텍": (90, 1_500_000, "E-7 연구원 사택 월 150만 원까지. 가족 동반 시 1회 이사비 실비 지원(영수증)."),
}

# 사번: {기준일(오늘 기준 일수)}
D = lambda n: date.today() + timedelta(days=n)  # noqa: E731
EMP_DATES = {
    "EMP001": dict(lease_end=150, passport_expiry=900),
    "EMP002": dict(passport_expiry=400),
    "EMP003": dict(passport_expiry=800, lease_end=300),
    "EMP004": dict(ccvi_issue_date=-80, visa_issue_date=-20, planned_entry_date=5, entry_date=None, passport_expiry=1500),
    "EMP005": dict(ccvi_issue_date=-30, planned_entry_date=55, entry_date=None, passport_expiry=1200),
    "EMP006": dict(move_date=-8, lease_end=70, passport_expiry=600),
    "EMP007": dict(passport_expiry=200, lease_end=120),
    "EMP008": dict(move_date=-5, passport_expiry=1100),
    "EMP009": dict(planned_departure_date=12, passport_expiry=500),
    "EMP010": dict(ccvi_issue_date=-75, visa_issue_date=-3, planned_entry_date=25, entry_date=None, passport_expiry=1300),
    "EMP011": dict(lease_end=64, passport_expiry=700),
    "EMP012": dict(passport_expiry=1000),
    "EMP013": dict(planned_departure_date=4, passport_expiry=300),
}
FORCE_PHASE = {"EMP006": "SETTLE"}
DONE_RULES = {"EMP004": ["VISA_APPLY"], "EMP010": ["VISA_APPLY"]}

NOTES = [
    ("EMP001", "caution", "야간 근무조라 오전 통화는 받지 못함. 오후 2시 이후 연락", "self", "phone", -20),
    ("EMP001", "request", "체류기간 연장 방문 시 베트남어 통역 동행 요청", "self", "phone", -20),
    ("EMP001", "history", "연장 서류 목록을 베트남어로 안내함", "manager", "chat", -15),
    ("EMP001", "next", "고용센터 재고용 확인서 발급 여부 확인", "manager", "memo", -3),
    ("EMP004", "caution", "오전 통화는 어렵고 영어 메일이 편하다고 함", "self", "email", -10),
    ("EMP004", "request", "배우자 동반 입국이 가능한지 알려 달라고 함", "family", "email", -10),
    ("EMP006", "caution", "한국어 의사소통 가능. 서류는 한국어로 받기를 원함", "self", "phone", -30),
    ("EMP006", "request", "새 집 주차 가능 여부 확인 요청", "self", "phone", -8),
    ("EMP006", "next", "체류지 변경신고 접수증 회신 받기", "manager", "memo", -2),
    ("EMP008", "caution", "채식(베지테리언). 회식·식당 안내 시 고려", "self", "email", -11),
    ("EMP008", "request", "영어 진료 가능한 병원 안내 요청", "self", "email", -4),
    ("EMP009", "caution", "퇴직금 받기 전 급여 계좌 해지하지 않도록 다시 안내 필요", "manager", "memo", -6),
    ("EMP009", "request", "출국일이 확정되면 고객사에도 공유해 달라고 함", "client_hr", "email", -6),
    ("EMP011", "request", "임대차 갱신 시 같은 집 유지 희망", "self", "phone", -12),
    ("EMP013", "history", "퇴사 면담 완료. 출국 항공권 본인 예약함", "manager", "visit", -4),
]


def seed_reloc():
    """처음 한 번만: 템플릿·기관·고객사 요건·샘플 직원 기준일·기록 카드"""
    if PackageTemplate.query.first():
        return False
    db.session.info["skip_activity_log"] = True
    try:
        for code, title, title_en, icon, order, kinds, rules, docs, gko, gen in TEMPLATES:
            db.session.add(PackageTemplate(code=code, title=title, title_en=title_en, icon=icon, order_no=order,
                                           agency_kinds=kinds, rule_codes=rules, docs=docs, guide_ko=gko, guide_en=gen))
        clients = {c.name: c for c in Client.query.all()}
        for kind, name, en, region, addr, phone, booking, prep, cname in AGENCIES:
            if cname and cname not in clients:
                continue
            db.session.add(Agency(kind=kind, name=name, name_en=en, region=region, address=addr, phone=phone,
                                  booking=booking, prep=prep, client=clients.get(cname) if cname else None))
        for cname, (notice, limit, policy) in CLIENT_POLICY.items():
            c = clients.get(cname)
            if c and c.visa_notice_days is None and c.housing_limit is None:
                c.visa_notice_days, c.housing_limit, c.cost_policy = notice, limit, policy
        emps = {e.emp_no: e for e in Employee.query.all()}
        admin = User.query.filter_by(login_id="admin").first()
        for no, fields in EMP_DATES.items():
            e = emps.get(no)
            if not e or e.reloc_phase or e.direction != "inbound":
                continue
            for k, v in fields.items():
                if k == "entry_date" and v is None:
                    if e.entry_date and e.entry_date > date.today():
                        e.planned_entry_date = e.planned_entry_date or e.entry_date
                        e.entry_date = None
                    continue
                setattr(e, k, D(v))
        db.session.flush()
        for e in Employee.query.filter_by(direction="inbound").all():
            if not e.reloc_phase:
                e.reloc_phase = FORCE_PHASE.get(e.emp_no) or infer_phase(e)
            if e.language == "ko" and e.emp_no == "EMP006":
                pass
        # EMP006(왕웨이)는 한국어 안내를 원한다 → 기록 카드 선호 반영 예시
        if "EMP006" in emps:
            emps["EMP006"].language = "ko"
        if "EMP004" in emps:
            emps["EMP004"].language, emps["EMP004"].contact_channel = "en", "email"
        from .rules import RULES_BY_CODE

        for no, codes in DONE_RULES.items():
            e = emps.get(no)
            if not e:
                continue
            for code in codes:
                rule = RULES_BY_CODE[code]
                base = getattr(e, rule.base_field)
                if base:
                    db.session.add(DeadlineCheck(employee_id=e.id, rule_code=code, due_date=rule.calc(base, e),
                                                 status="done", confirmed_by=admin.id if admin else None,
                                                 confirmed_at=datetime.now(), done_by=admin.id if admin else None,
                                                 done_at=datetime.now()))
        for no, t, content, req, ch, days in NOTES:
            e = emps.get(no)
            if e:
                db.session.add(PersonNote(employee_id=e.id, note_type=t, content=content, requester=req, channel=ch,
                                          noted_on=D(days), created_by=admin.id if admin else None, source="manual"))
        db.session.commit()
    finally:
        db.session.info["skip_activity_log"] = False
    return True


DEMO_MARK = "DEMO_DATES_V1"


def rebalance_demo_dates():
    """샘플 직원(EMP001~013) 기한을 시연용으로 맞춘다 (한 번만, 변경 이력에 표시를 남김).

    지연은 1건만 남기고, 지연·30일 이내인 나머지는 D-5~D-9(약 일주일)로 옮긴다.
    실제 직원(샘플 사번이 아닌 사람)의 날짜는 건드리지 않는다.
    """
    from ..models import ActivityLog
    from . import engine

    if ActivityLog.query.filter_by(entity_type="system", action="demo_dates").first():
        return False
    db.session.info["skip_activity_log"] = True
    try:
        emps = Employee.query.filter(Employee.emp_no.in_(list(EMP_DATES)), Employee.direction == "inbound",
                                     Employee.is_active.is_(True)).order_by(Employee.emp_no).all()

        def groups():
            """(직원, 기준일 필드) → 열린 기한(30일 이내·지연) 목록"""
            out = {}
            for e in emps:
                for d in engine.deadlines_for(e):
                    if d.missing or d.done or d.days_left > 30:
                        continue
                    out.setdefault((e, d.rule.base_field), []).append(d)
            return out

        def shift(e, fld, days):
            """기준일을 옮기고, 그 기준일로 계산하는 기한의 확인 기록도 새 기한으로 옮긴다"""
            olds = {d.code: d for d in engine.deadlines_for(e) if d.rule.base_field == fld}
            setattr(e, fld, getattr(e, fld) + timedelta(days=days))
            for d in engine.deadlines_for(e):
                o = olds.get(d.code)
                if o and o.check and d.due and o.check.due_date != d.due:
                    o.check.due_date = d.due
            db.session.flush()

        g = groups()
        # 지연으로 남길 1건: 지연 항목이 하나뿐인 묶음 중 가장 덜 늦은 것
        late = sorted(((min(x.days_left for x in v), k) for k, v in g.items()
                       if sum(1 for x in v if x.days_left < 0) == 1), key=lambda t: -t[0])
        keep = late[0][1] if late else None
        targets = [7, 5, 8, 6, 9]
        for i, (k, v) in enumerate(sorted(g.items(), key=lambda kv: kv[0][0].emp_no)):
            first = min(x.days_left for x in v)
            want = -3 if k == keep else targets[i % len(targets)]
            if first != want:
                shift(k[0], k[1], want - first)
        # 달 단위 규칙 반올림 보정 한 번 더
        for (e, fld), v in groups().items():
            first = min(x.days_left for x in v)
            if (e, fld) != keep and first < 5:
                shift(e, fld, 7 - first)
        db.session.add(ActivityLog(entity_type="system", action="demo_dates", source="system",
                                   description=f"{DEMO_MARK}: 시연용 기한 정리 (지연 1건, 나머지 약 일주일)"))
        db.session.commit()
    finally:
        db.session.info.pop("skip_activity_log", None)
    return True


HOUSING_SAMPLE = {
    "EMP006": [("facility", "주차 1대", True, "ok", "지하 주차장 1대 배정 확인", None, "company"),
               ("appliance", "건조기", False, "pending", None, 600000, "company"),
               ("interior", "암막 커튼", True, "pending", None, 150000, "company")],
    "EMP011": [("location", "회사까지 30분 이내", True, "ok", "버스 25분", None, "company"),
               ("interior", "도배·장판 새로", True, "no", "집주인 거절 → 도배만 회사 부담으로 진행 협의", 1200000, "company"),
               ("furniture", "책상·의자", False, "pending", None, 250000, "self")],
    "EMP004": [("furniture", "침대", True, "pending", None, None, "company"),
               ("facility", "인터넷(와이파이)", True, "pending", None, 30000, "company"),
               ("location", "반려동물 가능", True, "pending", "고양이 1마리 동반", None, "company")],
}

# 집 계약 화면에서 맨 처음 보이는 사람(이름순 첫 번째)에게도 예시를 넣는다 (v2, 운영 DB 에 한 번)
HOUSING_SAMPLE_V2 = {
    "EMP012": [("furniture", "침대", True, "ok", "퀸 사이즈 침대 포함 매물로 확정", None, "company"),
               ("appliance", "세탁기", True, "ok", "드럼세탁기 옵션 포함", None, "company"),
               ("appliance", "에어컨", True, "pending", None, 450000, "company"),
               ("interior", "암막 커튼", False, "pending", "야간 근무로 낮에 잠", 150000, "company"),
               ("interior", "도배·장판 새로", True, "no", "집주인 거절 → 입주 전 청소로 대체 협의 중", 900000, "company"),
               ("location", "회사까지 30분 이내", True, "ok", "통근버스 20분", None, "company")],
}


def seed_housing_v2():
    """HOUSING_SAMPLE_V2 를 요구사항이 아직 없는 직원에게만 한 번 넣는다"""
    from ..models import ActivityLog, HousingReq

    if ActivityLog.query.filter_by(entity_type="system", action="housing_seed2").first():
        return False
    db.session.info["skip_activity_log"] = True
    try:
        for no, items in HOUSING_SAMPLE_V2.items():
            e = Employee.query.filter_by(emp_no=no).first()
            if not e or HousingReq.query.filter_by(employee_id=e.id).first():
                continue
            for cat, content, must, status, memo, cost, payer in items:
                db.session.add(HousingReq(employee_id=e.id, category=cat, content=content, must=must, status=status,
                                          memo=memo, cost=cost, payer=payer,
                                          checked_at=datetime.now() if status != "pending" else None))
        db.session.add(ActivityLog(entity_type="system", action="housing_seed2", source="system",
                                   description="집 요구사항 샘플 추가 (집 계약 첫 번째 직원)"))
        db.session.commit()
    finally:
        db.session.info.pop("skip_activity_log", None)
    return True


def seed_housing():
    """자주 쓰는 집 요구사항 기본 목록 + 샘플 직원 요구사항 (한 번만)"""
    from ..models import HOUSING_PRESETS, ActivityLog, HousingPreset, HousingReq

    if ActivityLog.query.filter_by(entity_type="system", action="housing_seed").first():
        return False
    db.session.info["skip_activity_log"] = True
    try:
        if not HousingPreset.query.first():
            n = 0
            for cat, names in HOUSING_PRESETS.items():
                for name in names:
                    n += 1
                    db.session.add(HousingPreset(category=cat, content=name, order_no=n))
        emps = {e.emp_no: e for e in Employee.query.filter(Employee.emp_no.in_(list(HOUSING_SAMPLE))).all()}
        for no, items in HOUSING_SAMPLE.items():
            e = emps.get(no)
            if not e or HousingReq.query.filter_by(employee_id=e.id).first():
                continue
            for cat, content, must, status, memo, cost, payer in items:
                db.session.add(HousingReq(employee_id=e.id, category=cat, content=content, must=must, status=status,
                                          memo=memo, cost=cost, payer=payer,
                                          checked_at=datetime.now() if status != "pending" else None))
        db.session.add(ActivityLog(entity_type="system", action="housing_seed", source="system",
                                   description="집 요구사항 기본 목록·샘플 입력"))
        db.session.commit()
    finally:
        db.session.info.pop("skip_activity_log", None)
    return True


def seed_housing_v3():
    """EMP012(굴나라 압둘라에바): 기도실 요구사항 추가 · 충족 처리 (운영 DB 에 한 번)"""
    from ..models import ActivityLog, HousingReq

    if ActivityLog.query.filter_by(entity_type="system", action="housing_seed3").first():
        return False
    e = Employee.query.filter_by(emp_no="EMP012").first()
    if e and not HousingReq.query.filter_by(employee_id=e.id, content="기도실").first():
        admin = User.query.filter_by(login_id="admin").first()
        db.session.add(HousingReq(employee_id=e.id, category="facility", content="기도실", must=True, status="ok",
                                  memo="기도실로 쓸 방 1칸 확보 확인", payer="company",
                                  checked_by=admin.id if admin else None, checked_at=datetime.now(),
                                  created_by=admin.id if admin else None))
    db.session.add(ActivityLog(entity_type="system", action="housing_seed3", source="system",
                               description="EMP012 집 요구사항 '기도실' 추가·충족 처리"))
    db.session.commit()
    return True

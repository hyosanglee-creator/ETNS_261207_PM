"""데이터베이스 모델 (PRD 5장)."""
from datetime import date, datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)


# 다대다 관계 테이블
case_laws = db.Table(
    "case_laws",
    db.Column("case_id", db.Integer, db.ForeignKey("cases.id"), primary_key=True),
    db.Column("law_id", db.Integer, db.ForeignKey("laws.id"), primary_key=True),
)
playbook_laws = db.Table(
    "playbook_laws",
    db.Column("playbook_id", db.Integer, db.ForeignKey("playbooks.id"), primary_key=True),
    db.Column("law_id", db.Integer, db.ForeignKey("laws.id"), primary_key=True),
)

STATUS_LABELS = {"pending": "대기", "in_progress": "진행", "done": "완료", "overdue": "지연"}
STATUS_LABELS_EN = {"pending": "Pending", "in_progress": "In progress", "done": "Done", "overdue": "Overdue"}

SITUATION_TYPES = {
    "VISA_EXPIRY": "비자(체류기간) 만료 임박",
    "STATUS_CHANGE": "체류자격 변경",
    "ABSCOND": "무단 이탈",
    "INDUSTRIAL_ACCIDENT": "산업재해",
    "CONTRACT_TERMINATION": "계약 해지",
    "FAMILY_INVITATION": "가족 초청",
    "WORKPLACE_CHANGE": "근무처 변경",
}

BASE_DATE_TYPES = {
    "hire_date": "입사일",
    "entry_date": "입국일",
    "visa_expiry": "비자 만료일",
    "contract_end": "계약 만료일",
    "resignation_date": "퇴사일",
    "stage_start": "단계 시작일",
}

# 비자(체류) 업무는 만료일 최소 33일 전까지 처리하는 것을 기준으로 한다.
VISA_LEAD_DAYS = 33
PRIORITY_LABELS = {"urgent": "긴급", "high": "높음", "normal": "보통"}
PRIORITY_ORDER = {"urgent": 0, "high": 1, "normal": 2, None: 3}

VISA_TYPES = ["E-7", "E-9", "D-10", "F-2", "F-4", "F-5", "F-6", "H-2", "D-2", "E-2"]


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    login_id = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="employee")  # admin / employee
    name = db.Column(db.String(50))
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"))
    is_active_flag = db.Column("is_active", db.Boolean, default=True, nullable=False)
    language = db.Column(db.String(5), default="ko")
    must_change_password = db.Column(db.Boolean, default=True)
    last_login_at = db.Column(db.DateTime)

    employee = db.relationship("Employee", foreign_keys=[employee_id], back_populates="user")

    @property
    def is_active(self):
        return self.is_active_flag

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def display_name(self):
        if self.employee:
            return self.employee.name_ko
        return self.name or self.login_id

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)


class LifecycleStage(TimestampMixin, db.Model):
    __tablename__ = "lifecycle_stages"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name_ko = db.Column(db.String(100), nullable=False)
    name_en = db.Column(db.String(100))
    order_no = db.Column(db.Integer, nullable=False, default=1)
    description = db.Column(db.Text)
    color = db.Column(db.String(20), default="#0d6efd")
    is_active = db.Column(db.Boolean, default=True)
    direction = db.Column(db.String(10), default="inbound", nullable=False, index=True)  # inbound / outbound

    templates = db.relationship("ChecklistTemplate", back_populates="stage", order_by="ChecklistTemplate.order_no")

    def label(self, lang="ko"):
        return self.name_en if lang == "en" and self.name_en else self.name_ko


# 직원 채팅(메신저): 코드 → (이름, 아이콘). 아이디 칸에는 전화번호·아이디·오픈채팅 주소를 넣는다.
CHAT_TYPES = {
    "whatsapp": ("WhatsApp", "bi-whatsapp"),
    "zalo": ("Zalo", "bi-chat-dots-fill"),
    "telegram": ("Telegram", "bi-telegram"),
    "line": ("LINE", "bi-line"),
    "viber": ("Viber", "bi-telephone-inbound"),
    "kakao": ("카카오톡 오픈채팅", "bi-chat-fill"),
}


def intl_phone(phone):
    """전화번호 → 국제번호 숫자 (010-1234-5678 → 821012345678, +84 90… → 8490…)"""
    import re

    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if phone.strip().startswith("+") or digits.startswith("82"):
        return digits
    if digits.startswith("0"):
        return "82" + digits[1:]
    return digits


NOTE_KINDS = {"request": "고객사 요청", "consider": "고려사항", "housing": "주택·인테리어", "contract": "계약 조항"}
NOTE_KIND_ICONS = {"request": "bi-megaphone", "consider": "bi-lightbulb", "housing": "bi-house-door", "contract": "bi-file-earmark-text"}
NOTE_IMPORTANCE = {"critical": "필수", "high": "중요", "normal": "참고"}
NOTE_IMPORTANCE_ORDER = {"critical": 0, "high": 1, "normal": 2}
CLIENT_CONTRACT_ALERT_DAYS = 60


class Client(TimestampMixin, db.Model):
    """고객사: 외국인 임직원을 묶는 대분류"""
    __tablename__ = "clients"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    business_no = db.Column(db.String(20))
    industry = db.Column(db.String(50))
    contact_name = db.Column(db.String(50))
    contact_phone = db.Column(db.String(30))
    contact_email = db.Column(db.String(100))
    address = db.Column(db.String(200))
    contract_start = db.Column(db.Date)
    contract_end = db.Column(db.Date)
    contract_file = db.Column(db.String(300))
    contract_file_name = db.Column(db.String(300))
    memo = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    # ---- 고객사 요건 카드 ----
    visa_notice_days = db.Column(db.Integer)  # 체류 만료 N일 전까지 고객사에 통보 (계약 정책)
    housing_limit = db.Column(db.Integer)  # 1인 월 주택 지원 한도(원)
    cost_policy = db.Column(db.Text)  # 비용 정책 (정산 방식·승인 절차 등)

    employees = db.relationship("Employee", back_populates="client", order_by="Employee.name_ko")
    notes = db.relationship("ClientNote", back_populates="client", cascade="all, delete-orphan",
                            order_by="ClientNote.id")

    @property
    def active_employees(self):
        from .direction import current_direction

        d = current_direction()
        return [e for e in self.employees if e.is_active and (d is None or e.direction == d)]

    @property
    def open_notes(self):
        return sorted([n for n in self.notes if n.status != "done"],
                      key=lambda n: (NOTE_IMPORTANCE_ORDER.get(n.importance, 2), n.due_date or date.max, n.id))

    @property
    def cost_total(self):
        return sum(n.cost or 0 for n in self.notes)

    @property
    def cost_unpaid(self):
        return sum(n.cost or 0 for n in self.notes if not n.cost_paid)

    @property
    def cost_by_kind(self):
        out = {}
        for n in self.notes:
            if n.cost:
                out[n.kind] = out.get(n.kind, 0) + n.cost
        return out

    @property
    def contract_dday(self):
        return (self.contract_end - date.today()).days if self.contract_end else None

    @property
    def alerts(self):
        """고객사 이름 옆에 띄울 중요 표시: 미완료 필수·중요 항목 + 계약 만료 임박"""
        out = [{"level": n.importance, "kind": NOTE_KINDS.get(n.kind, n.kind), "title": n.title,
                "source": n.source, "due": n.due_date} for n in self.open_notes if n.importance in ("critical", "high")]
        d = self.contract_dday
        if d is not None and d <= CLIENT_CONTRACT_ALERT_DAYS:
            out.insert(0, {"level": "critical" if d <= 30 else "high", "kind": "계약 기간",
                           "title": "고객사 계약 만료 " + ("지남" if d < 0 else f"D-{d}"), "source": None,
                           "due": self.contract_end})
        return out

    @property
    def alert_level(self):
        levels = {a["level"] for a in self.alerts}
        return "critical" if "critical" in levels else ("high" if levels else None)


class ClientNote(TimestampMixin, db.Model):
    """고객사 요청사항 · 계약서에 등재된 중요 조항"""
    __tablename__ = "client_notes"
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(20), default="request", nullable=False)  # request / contract
    importance = db.Column(db.String(10), default="high", nullable=False)  # critical / high / normal
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text)
    source = db.Column(db.String(100))  # 예: 계약서 제5조, 2026-11 정기 미팅
    due_date = db.Column(db.Date)
    status = db.Column(db.String(10), default="open", nullable=False)  # open / done
    cost = db.Column(db.Integer)  # 예상·집행 비용(원). 주택 인테리어 등
    cost_paid = db.Column(db.Boolean, default=False, nullable=False)  # 비용 집행(지급) 완료 여부
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    client = db.relationship("Client", back_populates="notes")
    creator = db.relationship("User")


class Employee(TimestampMixin, db.Model):
    __tablename__ = "employees"
    id = db.Column(db.Integer, primary_key=True)
    emp_no = db.Column(db.String(20), unique=True, nullable=False)
    name_ko = db.Column(db.String(100), nullable=False)
    name_en = db.Column(db.String(100))
    nationality = db.Column(db.String(50), nullable=False)
    department = db.Column(db.String(50))
    position = db.Column(db.String(50))
    hire_date = db.Column(db.Date, nullable=False)
    entry_date = db.Column(db.Date)
    visa_type = db.Column(db.String(50), nullable=False)
    visa_expiry = db.Column(db.Date, nullable=False)
    contract_end = db.Column(db.Date)
    resignation_date = db.Column(db.Date)
    stage_started_on = db.Column(db.Date, default=date.today)
    address = db.Column(db.String(200))
    phone = db.Column(db.String(30))
    email = db.Column(db.String(100))
    language = db.Column(db.String(10), default="en")
    current_stage_id = db.Column(db.Integer, db.ForeignKey("lifecycle_stages.id"))
    manager_id = db.Column(db.Integer, db.ForeignKey("users.id", use_alter=True, name="fk_employees_manager"))
    esrm_id = db.Column(db.String(50))
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), index=True)
    direction = db.Column(db.String(10), default="inbound", nullable=False, index=True)  # inbound / outbound
    country = db.Column(db.String(50))  # 근무 국가 (Outbound: 파견 국가)
    chat_type = db.Column(db.String(20))  # CHAT_TYPES 키. 비우면 앱 안의 문의 화면으로 연결
    chat_id = db.Column(db.String(200))  # 메신저 아이디·번호·오픈채팅 주소 (비우면 전화번호 사용)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    # ---- 릴로케이션 기준일 (D-day 엔진 입력) ----
    ccvi_issue_date = db.Column(db.Date)  # 사증발급인정서 발급일
    visa_issue_date = db.Column(db.Date)  # 사증(비자) 발급일
    planned_entry_date = db.Column(db.Date)  # 입국 예정일
    passport_expiry = db.Column(db.Date)  # 여권 만료일
    move_date = db.Column(db.Date)  # 이사일(새 체류지 전입일)
    lease_end = db.Column(db.Date)  # 임대차 만료일
    planned_departure_date = db.Column(db.Date)  # 출국 예정일
    reloc_phase = db.Column(db.String(10))  # PRE / ARRIVAL / SETTLE / EMPLOY / EXIT
    contact_channel = db.Column(db.String(10))  # email / phone / chat (선호 연락 수단)

    client = db.relationship("Client", back_populates="employees")
    stage = db.relationship("LifecycleStage")
    manager = db.relationship("User", foreign_keys=[manager_id])
    user = db.relationship("User", foreign_keys="User.employee_id", back_populates="employee", uselist=False)
    checklist_items = db.relationship("ChecklistItem", back_populates="employee", order_by="ChecklistItem.due_date")
    tasks = db.relationship("Task", back_populates="employee", foreign_keys="Task.employee_id")

    @property
    def visa_dday(self):
        return (self.visa_expiry - date.today()).days if self.visa_expiry else None

    @property
    def tel_link(self):
        return "tel:" + "".join(ch for ch in self.phone if ch.isdigit() or ch == "+") if self.phone else None

    @property
    def chat_link(self):
        """메신저 채팅으로 바로 가는 주소. 메신저가 없으면 None (앱 문의 화면 사용)"""
        from urllib.parse import quote

        kind, ident = self.chat_type, (self.chat_id or "").strip()
        if kind not in CHAT_TYPES:
            return None
        if ident.startswith(("http://", "https://")):
            return ident
        num = intl_phone(ident or self.phone)
        if kind == "whatsapp":
            return f"https://wa.me/{num}" if num else None
        if kind == "zalo":
            return f"https://zalo.me/{num}" if num else None
        if kind == "viber":
            return f"viber://chat?number=%2B{num}" if num else None
        if kind == "telegram":
            if ident:
                return f"https://t.me/{quote(ident.lstrip('@'))}"
            return f"https://t.me/+{num}" if num else None
        if kind == "line":
            return f"https://line.me/ti/p/~{quote(ident)}" if ident else None
        return None  # 카카오톡은 오픈채팅 주소(https://open.kakao.com/...)를 넣어야 연결된다

    @property
    def chat_label(self):
        return CHAT_TYPES[self.chat_type][0] if self.chat_type in CHAT_TYPES else "앱 문의"

    @property
    def chat_icon(self):
        return CHAT_TYPES[self.chat_type][1] if self.chat_type in CHAT_TYPES else "bi-chat-dots"

    def base_date(self, kind):
        if kind == "stage_start":
            return self.stage_started_on
        return getattr(self, kind, None)


class ChecklistTemplate(TimestampMixin, db.Model):
    __tablename__ = "checklist_templates"
    id = db.Column(db.Integer, primary_key=True)
    stage_id = db.Column(db.Integer, db.ForeignKey("lifecycle_stages.id"), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    base_date_type = db.Column(db.String(20), default="stage_start")
    offset_days = db.Column(db.Integer, default=7)
    duration_days = db.Column(db.Integer, default=7)
    required_docs = db.Column(db.JSON, default=list)
    law_id = db.Column(db.Integer, db.ForeignKey("laws.id"))
    guide_url = db.Column(db.String(300))
    visa_filter = db.Column(db.JSON, default=list)  # 비어 있으면 모든 비자
    order_no = db.Column(db.Integer, default=1)
    needs_review = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)

    stage = db.relationship("LifecycleStage", back_populates="templates")
    law = db.relationship("Law")


class ChecklistItem(TimestampMixin, db.Model):
    __tablename__ = "checklist_items"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    template_id = db.Column(db.Integer, db.ForeignKey("checklist_templates.id"))
    stage_id = db.Column(db.Integer, db.ForeignKey("lifecycle_stages.id"))
    situation_id = db.Column(db.Integer, db.ForeignKey("situations.id"))
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default="pending", nullable=False)
    due_date = db.Column(db.Date)
    completed_at = db.Column(db.Date)
    assignee_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    required_docs = db.Column(db.JSON, default=list)
    law_id = db.Column(db.Integer, db.ForeignKey("laws.id"))
    guide_url = db.Column(db.String(300))
    memo = db.Column(db.Text)
    base_date_missing = db.Column(db.Boolean, default=False)
    priority = db.Column(db.String(10))  # 비우면 자동 계산 (urgent / high / normal)

    employee = db.relationship("Employee", back_populates="checklist_items")
    template = db.relationship("ChecklistTemplate")
    stage = db.relationship("LifecycleStage")
    assignee = db.relationship("User")
    law = db.relationship("Law")
    documents = db.relationship("Document", back_populates="checklist_item")
    situation = db.relationship("Situation", back_populates="checklist_items")

    @property
    def display_status(self):
        """화면 표시용 상태: 완료/진행/임박/지연/대기"""
        if self.status == "done":
            return "done"
        if self.due_date and self.due_date < date.today():
            return "overdue"
        if self.due_date and (self.due_date - date.today()).days <= 3:
            return "imminent"
        return self.status

    @property
    def days_left(self):
        return (self.due_date - date.today()).days if self.due_date else None

    @property
    def is_visa_related(self):
        if self.situation and self.situation.situation_type in ("VISA_EXPIRY", "STATUS_CHANGE"):
            return True
        if self.template and self.template.base_date_type == "visa_expiry":
            return True
        return any(k in (self.title or "") for k in ("체류기간", "체류자격", "비자"))

    @property
    def visa_deadline(self):
        """비자 업무의 처리 기준일 = 비자 만료일 - 33일"""
        if self.is_visa_related and self.employee and self.employee.visa_expiry:
            from datetime import timedelta
            return self.employee.visa_expiry - timedelta(days=VISA_LEAD_DAYS)
        return None

    @property
    def priority_level(self):
        """우선순위: 수동 지정 > 자동 계산. 완료 항목은 None"""
        if self.status == "done":
            return None
        if self.priority in PRIORITY_LABELS:
            return self.priority
        days = self.days_left
        if days is not None and days <= 3:
            return "urgent"
        vd = self.visa_deadline
        if vd:
            left = (vd - date.today()).days  # 33일 기준선까지 남은 날
            if left <= 0:
                return "urgent"
            if left <= 30:
                return "high"
        if days is not None and days <= 7:
            return "high"
        if self.situation_id:
            return "high"
        return "normal"


class Document(db.Model):
    __tablename__ = "documents"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    checklist_item_id = db.Column(db.Integer, db.ForeignKey("checklist_items.id"))
    doc_name = db.Column(db.String(200))
    file_path = db.Column(db.String(300), nullable=False)
    original_name = db.Column(db.String(300))
    uploaded_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    uploaded_at = db.Column(db.DateTime, default=datetime.now)
    reviewed = db.Column(db.Boolean, default=False)

    employee = db.relationship("Employee")
    checklist_item = db.relationship("ChecklistItem", back_populates="documents")
    uploader = db.relationship("User")


class Task(TimestampMixin, db.Model):
    __tablename__ = "tasks"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    stage_id = db.Column(db.Integer, db.ForeignKey("lifecycle_stages.id"))
    name = db.Column(db.String(200), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    progress = db.Column(db.Integer, default=0)
    depends_on_id = db.Column(db.Integer, db.ForeignKey("tasks.id"))
    assignee_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    checklist_item_id = db.Column(db.Integer, db.ForeignKey("checklist_items.id"))
    status = db.Column(db.String(20), default="pending")

    employee = db.relationship("Employee", back_populates="tasks", foreign_keys=[employee_id])
    stage = db.relationship("LifecycleStage")
    assignee = db.relationship("User")
    depends_on = db.relationship("Task", remote_side=[id])
    checklist_item = db.relationship("ChecklistItem", backref=db.backref("task", uselist=False))

    @property
    def display_status(self):
        if self.progress >= 100 or self.status == "done":
            return "done"
        if self.end_date < date.today():
            return "overdue"
        if (self.end_date - date.today()).days <= 3:
            return "imminent"
        return "in_progress" if self.progress > 0 else "pending"


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    actor_name = db.Column(db.String(50))
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), index=True)
    entity_type = db.Column(db.String(30))
    entity_id = db.Column(db.Integer)
    action = db.Column(db.String(30))
    field_name = db.Column(db.String(50))
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    source = db.Column(db.String(20), default="manual")
    description = db.Column(db.Text)

    user = db.relationship("User")
    employee = db.relationship("Employee")


class Law(TimestampMixin, db.Model):
    __tablename__ = "laws"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    article = db.Column(db.String(100))
    summary = db.Column(db.Text)
    enforced_on = db.Column(db.Date)
    amended_on = db.Column(db.Date)
    source_url = db.Column(db.String(300))
    affected_visas = db.Column(db.JSON, default=list)
    affected_stages = db.Column(db.JSON, default=list)
    deadline_rule = db.Column(db.String(200))
    external_id = db.Column(db.String(50))
    keywords = db.Column(db.JSON, default=list)

    @property
    def change_date(self):
        """6개월 단위 분류 기준일: 개정일, 없으면 시행일"""
        return self.amended_on or self.enforced_on

    @property
    def full_name(self):
        return f"{self.name} {self.article or ''}".strip()


class Case(TimestampMixin, db.Model):
    __tablename__ = "cases"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    situation_type = db.Column(db.String(30))
    nationality = db.Column(db.String(50))
    visa_type = db.Column(db.String(50))
    occurred_on = db.Column(db.Date)
    description = db.Column(db.Text)
    response = db.Column(db.Text)
    result = db.Column(db.Text)
    outcome = db.Column(db.String(20), default="success")  # success / partial / fail
    duration_days = db.Column(db.Integer)
    tags = db.Column(db.JSON, default=list)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"))
    source_entity = db.Column(db.String(50))

    employee = db.relationship("Employee")
    laws = db.relationship("Law", secondary=case_laws)


class Playbook(TimestampMixin, db.Model):
    __tablename__ = "playbooks"
    id = db.Column(db.Integer, primary_key=True)
    situation_type = db.Column(db.String(30), unique=True, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    summary = db.Column(db.Text)
    steps = db.Column(db.JSON, default=list)
    required_docs = db.Column(db.JSON, default=list)
    contacts = db.Column(db.JSON, default=list)
    needs_review = db.Column(db.Boolean, default=False)

    laws = db.relationship("Law", secondary=playbook_laws)


class Situation(TimestampMixin, db.Model):
    __tablename__ = "situations"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    situation_type = db.Column(db.String(30), nullable=False)
    description = db.Column(db.Text)
    occurred_on = db.Column(db.Date, default=date.today)
    playbook_id = db.Column(db.Integer, db.ForeignKey("playbooks.id"))
    status = db.Column(db.String(20), default="open")  # open / in_progress / closed
    ai_summary = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    employee = db.relationship("Employee")
    playbook = db.relationship("Playbook")
    creator = db.relationship("User")
    checklist_items = db.relationship("ChecklistItem", back_populates="situation")


class Inquiry(TimestampMixin, db.Model):
    __tablename__ = "inquiries"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    manager_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    subject = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default="open")
    answer = db.Column(db.Text)
    answered_at = db.Column(db.DateTime)

    employee = db.relationship("Employee")
    manager = db.relationship("User")


class ESRMSyncLog(db.Model):
    __tablename__ = "esrm_sync_logs"
    id = db.Column(db.Integer, primary_key=True)
    synced_at = db.Column(db.DateTime, default=datetime.now, index=True)
    direction = db.Column(db.String(10))  # outbound / inbound
    trigger = db.Column(db.String(20))  # auto / manual / scheduler / retry
    entity_type = db.Column(db.String(30))
    entity_id = db.Column(db.Integer)
    status = db.Column(db.String(10))  # success / failed
    payload = db.Column(db.Text)
    error_message = db.Column(db.Text)
    retry_count = db.Column(db.Integer, default=0)
    resolved = db.Column(db.Boolean, default=False)


class Notification(db.Model):
    """새 사례 등록·사례 수정·법령 개정 알림 (관리자 대상)"""
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False)  # case_new / case_updated / law_amended / law_new
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text)
    link = db.Column(db.String(300))
    ref_type = db.Column(db.String(20))
    ref_id = db.Column(db.Integer)
    dedupe_key = db.Column(db.String(200), index=True)  # 같은 알림을 두 번 만들지 않기 위한 키 (기한 알림)
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)


class NotificationRead(db.Model):
    __tablename__ = "notification_reads"
    notification_id = db.Column(db.Integer, db.ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    read_at = db.Column(db.DateTime, default=datetime.now)


class Memo(TimestampMixin, db.Model):
    """관리자 개인 메모 (직원에 연결 가능)"""
    __tablename__ = "memos"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="SET NULL"))
    content = db.Column(db.Text, nullable=False)
    pinned = db.Column(db.Boolean, default=False, nullable=False)
    done = db.Column(db.Boolean, default=False, nullable=False)

    employee = db.relationship("Employee")

    def to_dict(self):
        return {"id": self.id, "content": self.content, "pinned": self.pinned, "done": self.done,
                "employee_id": self.employee_id, "employee": self.employee.name_ko if self.employee else None,
                "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M")}


# =====================================================================
# 릴로케이션 핵심 서비스 3개
#   ① D-day 엔진  → DeadlineCheck (기한 확인·처리 기록. 기한 자체는 app/reloc/rules.py 규칙으로 계산)
#   ② 전달 패키지 → PackageTemplate, Agency, PackageSend
#   ③ 기록 카드   → PersonNote (+ Client 의 요건 칸)
# =====================================================================
RELOC_PHASES = [
    ("PRE", "입국 전", "Pre-arrival"),
    ("ARRIVAL", "입국·등록", "Arrival & registration"),
    ("SETTLE", "정착", "Settling in"),
    ("EMPLOY", "재직", "Employment"),
    ("EXIT", "출국", "Departure"),
]
RELOC_PHASE_CODES = [p[0] for p in RELOC_PHASES]
RELOC_PHASE_LABELS = {p[0]: p[1] for p in RELOC_PHASES}

DEADLINE_STATUS = {"draft": "초안", "confirmed": "확인 완료", "done": "처리 완료"}


class DeadlineCheck(db.Model):
    """기한 한 건(직원 × 규칙 × 기한일)에 대한 담당자 확인·처리 기록.
    기준일이 바뀌어 기한일이 달라지면 새 행이 생기고 다시 '초안'에서 시작한다."""
    __tablename__ = "deadline_checks"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_code = db.Column(db.String(30), nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(10), default="draft", nullable=False)  # draft / confirmed / done
    confirmed_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    confirmed_at = db.Column(db.DateTime)
    done_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    done_at = db.Column(db.DateTime)
    memo = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    employee = db.relationship("Employee")
    confirmer = db.relationship("User", foreign_keys=[confirmed_by])
    doer = db.relationship("User", foreign_keys=[done_by])

    __table_args__ = (db.UniqueConstraint("employee_id", "rule_code", "due_date", name="uq_deadline_check"),)


NOTE_TYPES = {"caution": "유의사항", "request": "요구사항", "history": "처리 기록", "next": "다음 할 일"}
NOTE_TYPE_ICONS = {"caution": "bi-exclamation-triangle-fill", "request": "bi-megaphone", "history": "bi-journal-text",
                   "next": "bi-arrow-right-circle"}
REQUESTERS = {"self": "본인", "family": "가족", "client_hr": "고객사 HR", "manager": "담당자"}
CHANNELS = {"phone": "통화", "email": "메일", "chat": "메신저", "visit": "방문", "memo": "메모"}


class PersonNote(TimestampMixin, db.Model):
    """사람 카드 한 줄: 유의사항(맨 위 고정) · 요구사항(반영 상태) · 처리 기록 · 다음 할 일"""
    __tablename__ = "person_notes"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    note_type = db.Column(db.String(10), nullable=False, default="history")  # NOTE_TYPES
    content = db.Column(db.Text, nullable=False)
    requester = db.Column(db.String(10))  # REQUESTERS
    channel = db.Column(db.String(10))  # CHANNELS
    noted_on = db.Column(db.Date, default=date.today, nullable=False)
    status = db.Column(db.String(10), default="open", nullable=False)  # open / done (요구사항: 반영 완료, 다음 할 일: 완료)
    due_date = db.Column(db.Date)
    source = db.Column(db.String(10), default="manual")  # manual / ai / rule (분류 방법)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    employee = db.relationship("Employee")
    creator = db.relationship("User")


AGENCY_KINDS = {"immigration": "출입국·외국인관서", "hospital": "병원", "realestate": "부동산·주택",
                "bank": "은행", "emergency": "긴급 연락처", "other": "기타"}


class Agency(TimestampMixin, db.Model):
    """기관 정보: 관할 출입국 사무소·고객사 제휴 기관(병원·부동산 등)·긴급 연락처"""
    __tablename__ = "agencies"
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, default="other")  # AGENCY_KINDS
    name = db.Column(db.String(120), nullable=False)
    name_en = db.Column(db.String(160))
    region = db.Column(db.String(100))  # 관할 지역 키워드 (쉼표 구분, 예: "서울,강서구"). 주소와 맞으면 관할로 고른다
    address = db.Column(db.String(200))
    phone = db.Column(db.String(50))
    booking = db.Column(db.Text)  # 예약 방법
    prep = db.Column(db.Text)  # 준비물·참고
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id", ondelete="CASCADE"))  # 비우면 공통 기관
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    client = db.relationship("Client", backref=db.backref("agencies", order_by="Agency.kind"))


class PackageTemplate(TimestampMixin, db.Model):
    """상황별 패키지 템플릿: 서류 체크리스트 + 한/영 안내문 + 기관 종류 + 관련 기한 규칙"""
    __tablename__ = "package_templates"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    title = db.Column(db.String(100), nullable=False)
    title_en = db.Column(db.String(120))
    icon = db.Column(db.String(40), default="bi-box-seam")
    docs = db.Column(db.JSON, default=list)  # [{"ko": "...", "en": "..."}]
    guide_ko = db.Column(db.Text)  # {name} {deadline} {office} {client} 같은 자리 표시자 사용
    guide_en = db.Column(db.Text)
    agency_kinds = db.Column(db.JSON, default=list)  # 묶을 기관 종류
    rule_codes = db.Column(db.JSON, default=list)  # 관련 기한 규칙(①)
    order_no = db.Column(db.Integer, default=1)
    is_active = db.Column(db.Boolean, default=True, nullable=False)


DOC_REVIEW_STATUS = {"pending": "회신 대기", "ok": "확인 완료", "rework": "보완 요청"}
DOC_CHECKS = ["이름 표기", "유효기간", "사진 규격", "서명"]


class PackageSend(TimestampMixin, db.Model):
    """보낸 안내 묶음 기록: 누가 확인해 언제 무엇을 누구에게 보냈는지 + 돌아온 서류의 원본 대조 결과"""
    __tablename__ = "package_sends"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    template_code = db.Column(db.String(20), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    language = db.Column(db.String(5), default="ko")  # ko / en / both
    recipient = db.Column(db.String(200))
    channel = db.Column(db.String(10), default="email")
    subject = db.Column(db.String(200))
    body = db.Column(db.Text, nullable=False)
    docs = db.Column(db.JSON, default=list)  # [{"name": "...", "status": "pending|ok|rework", "reason": "", "checked_by": "", "checked_at": ""}]
    status = db.Column(db.String(10), default="sent", nullable=False)  # sent / closed
    sent_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    sent_at = db.Column(db.DateTime, default=datetime.now)

    employee = db.relationship("Employee")
    sender = db.relationship("User")

    @property
    def doc_counts(self):
        out = {"pending": 0, "ok": 0, "rework": 0}
        for d in self.docs or []:
            out[d.get("status", "pending")] = out.get(d.get("status", "pending"), 0) + 1
        return out


# 집 계약: 외국인 임직원 본인의 집·인테리어 요구사항 (고객사 요건과 별도)
HOUSING_CATEGORIES = {
    "furniture": ("가구", "bi-lamp"),
    "appliance": ("가전", "bi-plug"),
    "interior": ("인테리어", "bi-palette"),
    "facility": ("설비·생활", "bi-wifi"),
    "location": ("위치·환경", "bi-geo-alt"),
    "other": ("기타", "bi-three-dots"),
}
HOUSING_PRESETS = {
    "furniture": ["침대", "책상·의자", "옷장", "식탁", "소파"],
    "appliance": ["냉장고", "세탁기", "에어컨", "전자레인지", "건조기"],
    "interior": ["도배·장판 새로", "암막 커튼", "조명 교체", "방충망", "도어락"],
    "facility": ["인터넷(와이파이)", "주차 1대", "엘리베이터", "보일러 점검", "가스레인지"],
    "location": ["회사까지 30분 이내", "지하철역 가까이", "반려동물 가능", "1층 제외", "조용한 동네"],
    "other": [],
}
HOUSING_STATUS = {"pending": "확인 전", "ok": "충족", "no": "불가"}


class HousingPreset(TimestampMixin, db.Model):
    """담당자가 관리하는 '자주 쓰는 집 요구사항' 목록 (분류별 빠른 추가 버튼)"""
    __tablename__ = "housing_presets"
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(20), default="other", nullable=False)
    content = db.Column(db.String(200), nullable=False)
    order_no = db.Column(db.Integer, default=0, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)


def housing_presets():
    """분류 → [항목] (사용 중인 것만, 순서대로)"""
    out = {k: [] for k in HOUSING_CATEGORIES}
    for p in HousingPreset.query.filter_by(is_active=True).order_by(HousingPreset.order_no, HousingPreset.id):
        out.setdefault(p.category, []).append(p.content)
    return out


class HousingReq(TimestampMixin, db.Model):
    """직원별 집·인테리어 요구사항 체크 항목: 필수/희망, 확인 전/충족/불가(사유·대안), 비용·부담 주체"""
    __tablename__ = "housing_reqs"
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    category = db.Column(db.String(20), default="other", nullable=False)
    content = db.Column(db.String(200), nullable=False)
    must = db.Column(db.Boolean, default=True, nullable=False)  # 필수(True) / 희망(False)
    status = db.Column(db.String(10), default="pending", nullable=False)  # pending / ok / no
    memo = db.Column(db.String(300))  # 불가 사유·대안, 확인 내용
    cost = db.Column(db.Integer)  # 예상 비용(원)
    payer = db.Column(db.String(10), default="company")  # company / self
    checked_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    checked_at = db.Column(db.DateTime)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    employee = db.relationship("Employee", backref=db.backref("housing_reqs", cascade="all, delete-orphan",
                                                              order_by="HousingReq.id"))
    checker = db.relationship("User", foreign_keys=[checked_by])

    @property
    def category_label(self):
        return HOUSING_CATEGORIES.get(self.category, HOUSING_CATEGORIES["other"])[0]

    @property
    def category_icon(self):
        return HOUSING_CATEGORIES.get(self.category, HOUSING_CATEGORIES["other"])[1]


def housing_summary(emp):
    """집 요구사항 요약: 전체·충족·불가·확인 전, 필수 미충족, 회사 부담 비용 합계"""
    reqs = list(emp.housing_reqs or [])
    out = {"total": len(reqs), "ok": 0, "no": 0, "pending": 0, "must_open": 0, "cost_company": 0, "cost_self": 0}
    for r in reqs:
        out[r.status] = out.get(r.status, 0) + 1
        if r.must and r.status != "ok":
            out["must_open"] += 1
        if r.cost and r.status != "no":
            out["cost_company" if r.payer != "self" else "cost_self"] += r.cost
    out["pct"] = round(out["ok"] * 100 / out["total"]) if out["total"] else 0
    return out

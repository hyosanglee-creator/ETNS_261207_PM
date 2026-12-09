"""① D-day 엔진: 기준일 → 법정·계약 기한.

기한은 AI 가 아니라 이 파일의 규칙으로만 계산한다 (같은 입력이면 늘 같은 답).
규칙 하나 = 어느 단계의 일인지, 어떤 기준일에서 며칠/몇 개월을 더하거나 빼는지, 근거가 무엇인지.
담당자의 확인·처리 기록은 DeadlineCheck 에 남고, 기준일이 바뀌면 기한이 다시 계산된다.
"""
import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable, Optional

ALERT_DAYS = (120, 60, 30, 7)  # 미리 알림 시점


def add_months(d: date, months: int) -> date:
    """d 에서 months 개월 뒤(음수면 앞). 말일을 넘으면 그 달의 말일."""
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


@dataclass(frozen=True)
class Rule:
    code: str
    phase: str  # PRE / ARRIVAL / SETTLE / EMPLOY / EXIT
    title: str
    title_en: str
    base_field: str  # 기준일 (Employee 속성)
    base_label: str
    calc: Callable[[date, object], Optional[date]]  # (기준일, 직원) → 기한
    basis: str  # 근거 (법령·계약·내부 기준)
    kind: str = "legal"  # legal / contract / internal
    package: Optional[str] = None  # 이 기한에서 바로 만들 안내 묶음(②)
    note: str = ""
    opens: Optional[Callable[[date], date]] = None  # 신청 가능 시작일 (있으면 표시)
    applies: Callable[[object], bool] = field(default=lambda e: True)


def _client_notice(base, emp):
    days = emp.client.visa_notice_days if emp.client else None
    return base - timedelta(days=days) if days else None


RULES = [
    # ---- 입국 전 ----
    Rule("VISA_APPLY", "PRE", "사증(비자) 신청", "Apply for visa", "ccvi_issue_date", "사증발급인정서 발급일",
         lambda b, e: add_months(b, 3), "출입국관리법 시행규칙: 사증발급인정서 유효기간 3개월 (1회 사용)",
         package="VISA_APPLY", note="유효기간 안에 재외공관에 사증을 신청해야 합니다."),
    Rule("ENTRY_BY", "PRE", "입국 기한", "Enter Korea by", "visa_issue_date", "사증 발급일",
         lambda b, e: add_months(b, 3), "출입국관리법 시행규칙: 단수사증 유효기간 3개월",
         package="ARRIVAL", note="단수사증은 발급 후 3개월 안에 입국해야 합니다."),
    Rule("HOUSING_READY", "PRE", "숙소 준비 완료", "Housing ready", "planned_entry_date", "입국 예정일",
         lambda b, e: b - timedelta(days=7), "내부 기준: 입국 7일 전까지 숙소·입주 준비 (고객사 주택 한도 반영)",
         kind="internal", package="HOUSING"),
    # ---- 입국·등록 ----
    Rule("ARC_REGISTER", "ARRIVAL", "외국인등록 신청", "Alien registration", "entry_date", "입국일",
         lambda b, e: b + timedelta(days=90), "출입국관리법 제31조: 입국일부터 90일 이내 외국인등록",
         package="ARC", note="2026년부터 하이코리아 방문 예약은 본인만 할 수 있습니다."),
    # ---- 정착 ----
    Rule("ADDRESS_REPORT", "SETTLE", "체류지 변경신고", "Report change of address", "move_date", "이사일",
         lambda b, e: b + timedelta(days=15), "출입국관리법 제36조: 전입한 날부터 15일 이내 신고",
         package="ADDRESS"),
    # ---- 재직 ----
    Rule("STAY_EXTEND", "EMPLOY", "체류기간 연장 신청", "Extend period of stay", "visa_expiry", "체류 만료일",
         lambda b, e: b - timedelta(days=33),
         "출입국관리법 제25조: 만료 전 연장허가 신청 (만료 4개월 전부터 신청 가능) · 내부 처리 기준 만료 33일 전",
         package="EXTEND", opens=lambda b: add_months(b, -4)),
    Rule("CLIENT_VISA_NOTICE", "EMPLOY", "고객사 체류 만료 통보", "Notify client of stay expiry", "visa_expiry",
         "체류 만료일", _client_notice, "고객사 계약 정책: 체류 만료 N일 전 서면 통보", kind="contract",
         applies=lambda e: bool(e.client and e.client.visa_notice_days)),
    Rule("LEASE_NOTICE", "EMPLOY", "임대차 갱신·해지 통지", "Lease renewal / termination notice", "lease_end",
         "임대차 만료일", lambda b, e: add_months(b, -2), "주택임대차보호법 제6조: 만료 2개월 전까지 갱신 거절·조건 변경 통지",
         kind="contract", package="HOUSING"),
    Rule("PASSPORT_RENEW", "EMPLOY", "여권 갱신", "Renew passport", "passport_expiry", "여권 만료일",
         lambda b, e: add_months(b, -6), "내부 기준: 만료 6개월 전 갱신 (연장·재입국 심사 대비). 갱신 후 15일 이내 외국인등록사항 변경신고",
         kind="internal"),
    # ---- 출국 ----
    Rule("SETTLEMENT", "EXIT", "퇴직 금품 청산", "Final pay settlement", "resignation_date", "퇴사일",
         lambda b, e: b + timedelta(days=14), "근로기준법 제36조: 퇴직 후 14일 이내 임금·퇴직금 등 지급",
         package="EXIT"),
    Rule("EXIT_HOUSING", "EXIT", "숙소 퇴거·보증금 정산", "Move-out & deposit", "planned_departure_date", "출국 예정일",
         lambda b, e: b - timedelta(days=7), "내부 기준: 출국 7일 전까지 퇴거 점검·보증금 정산",
         kind="internal", package="HOUSING"),
    Rule("ARC_RETURN", "EXIT", "외국인등록증 반납", "Return residence card", "planned_departure_date", "출국 예정일",
         lambda b, e: b, "출입국관리법 제37조: 출국할 때 외국인등록증 반납", package="EXIT"),
]
RULES_BY_CODE = {r.code: r for r in RULES}
KIND_LABELS = {"legal": "법정", "contract": "계약", "internal": "내부 기준"}

# 기준일 입력 칸 (패널의 '입력은 날짜만')
BASE_FIELDS = [
    ("ccvi_issue_date", "사증발급인정서 발급일", "PRE"),
    ("visa_issue_date", "사증 발급일", "PRE"),
    ("planned_entry_date", "입국 예정일", "PRE"),
    ("entry_date", "입국일", "ARRIVAL"),
    ("move_date", "이사일", "SETTLE"),
    ("lease_end", "임대차 만료일", "EMPLOY"),
    ("visa_expiry", "체류 만료일", "EMPLOY"),
    ("passport_expiry", "여권 만료일", "EMPLOY"),
    ("resignation_date", "퇴사일", "EXIT"),
    ("planned_departure_date", "출국 예정일", "EXIT"),
]
BASE_FIELD_NAMES = {f for f, _, _ in BASE_FIELDS}


def status_color(days_left, done=False):
    """상태 색: 완료(gray) · 여유(green) · 30일 이내(orange) · 7일 이내(red) · 지연(late, 자주색)"""
    if done:
        return "gray"
    if days_left is None:
        return "gray"
    if days_left < 0:
        return "late"
    if days_left <= 7:
        return "red"
    if days_left <= 30:
        return "orange"
    return "green"


def alert_point(days_left):
    """오늘이 미리 알림 시점(120·60·30·7일 전)이면 그 숫자"""
    return days_left if days_left in ALERT_DAYS else None

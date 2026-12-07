"""샘플 데이터 (DB 가 비어 있을 때만 입력). 모든 날짜는 실행일 기준 상대값이다.

※ 법령 요약·기한은 시연용 샘플이다. 운영 전 국가법령정보센터 현행 법령으로 반드시 확인할 것.
"""
import random
from datetime import date, datetime, timedelta

from .extensions import db
from .models import (
    ActivityLog, Case, ChecklistItem, ChecklistTemplate, Client, ClientNote, Employee, ESRMSyncLog, Inquiry, Law, LifecycleStage, Playbook,
    Situation, Task, User,
)
from .services import apply_playbook, generate_checklist

T = date.today


def d(n):
    return T() + timedelta(days=n)


STAGES = [
    ("RECRUIT", "채용 확정·비자 발급 준비", "Recruitment & Visa", "사증발급인정서, 고용허가 등", "#6f42c1"),
    ("ENTRY", "입국", "Entry", "입국일, 공항 픽업, 숙소", "#0dcaf0"),
    ("ONBOARD", "온보딩", "Onboarding", "외국인등록, 4대보험, 계좌 개설, 모국어 근로계약서, 안전교육", "#20c997"),
    ("EMPLOY", "재직 관리", "Employment", "체류기간 연장, 비자 변경, 근무처 변경 신고, 연말정산, 정기 교육", "#0d6efd"),
    ("MOVE", "이동·승진·재계약", "Transfer & Renewal", "부서 이동, 승진, 근로계약 갱신, 재고용", "#fd7e14"),
    ("EXIT", "퇴사·출국", "Exit & Departure", "퇴직금, 출국만기보험, 체류지 신고 해지, 출국 확인", "#6c757d"),
]

LAW_URL = "https://www.law.go.kr/법령/"

# 법령 키워드 (법령 화면의 '키워드별' 분류에 사용)
LAW_KEYWORDS = {
    "IMM18": ["체류자격", "취업제한"], "IMM19": ["고용변동신고", "퇴사", "이탈"], "IMM21": ["근무처변경"],
    "IMM24": ["체류자격변경"], "IMM25": ["체류기간연장", "비자"], "IMM31": ["외국인등록"], "IMM36": ["체류지변경"],
    "IMMDEC12": ["가족초청", "체류자격"], "EPS8": ["고용허가", "채용"], "EPS13": ["출국만기보험", "퇴직금"],
    "EPS17": ["고용변동신고", "이탈"], "EPS18": ["재고용", "비자"], "EPS25": ["사업장변경"],
    "LSA17": ["근로계약"], "LSA26": ["해고", "계약해지"], "LSA36": ["퇴직금", "퇴사"],
    "OSH29": ["안전교육"], "OSH57": ["산재", "보고"], "IACI36": ["산재", "보험급여"],
}

LAWS = {
    "IMM18": ("출입국관리법", "제18조", "외국인이 국내에서 취업하려면 취업활동을 할 수 있는 체류자격을 받아야 하며, 누구든지 그 체류자격이 없는 외국인을 고용해서는 안 된다.",
              -3650, None, ["E-7", "E-9", "H-2", "D-10"], ["RECRUIT", "STATUS_CHANGE"], "고용 전 체류자격 확인"),
    "IMM19": ("출입국관리법", "제19조", "외국인을 고용한 자는 해당 외국인의 퇴직·사망, 소재 불명, 고용계약의 중요 내용 변경 등 사유가 생기면 그 사실을 안 날부터 15일 이내에 출입국·외국인관서에 신고해야 한다.",
              -3650, -45, ["E-7", "E-9", "H-2", "D-10", "F-2", "F-4"], ["EXIT", "ABSCOND", "CONTRACT_TERMINATION"], "사유를 안 날부터 15일 이내 신고"),
    "IMM21": ("출입국관리법", "제21조", "체류자격 범위에서 근무처를 변경하거나 추가하려면 미리 법무부장관의 허가를 받아야 한다(일부 전문인력은 신고로 대체).",
              -3650, None, ["E-7", "E-9", "H-2"], ["MOVE", "WORKPLACE_CHANGE"], "변경 전 허가 또는 15일 이내 신고"),
    "IMM24": ("출입국관리법", "제24조", "체류 중 다른 체류자격에 해당하는 활동을 하려면 미리 체류자격 변경허가를 받아야 한다.",
              -3650, None, ["E-7", "E-9", "D-10", "F-2", "D-2"], ["EMPLOY", "STATUS_CHANGE", "FAMILY_INVITATION"], "활동 시작 전 허가"),
    "IMM25": ("출입국관리법", "제25조", "허가된 체류기간을 넘어 계속 체류하려면 체류기간이 끝나기 전에 체류기간 연장허가를 받아야 한다.",
              -3650, -20, ["E-7", "E-9", "H-2", "D-10", "F-2", "F-4"], ["EMPLOY", "VISA_EXPIRY"], "체류기간 만료일 전까지 신청"),
    "IMM31": ("출입국관리법", "제31조", "입국한 날부터 90일을 초과하여 체류하려는 외국인은 입국한 날부터 90일 이내에 외국인등록을 해야 한다.",
              -3650, None, ["E-7", "E-9", "H-2", "D-10", "F-2"], ["ONBOARD"], "입국일부터 90일 이내"),
    "IMM36": ("출입국관리법", "제36조", "외국인등록을 한 외국인이 체류지를 변경하면 새 체류지로 전입한 날부터 15일 이내에 신고해야 한다.",
              -3650, None, ["E-7", "E-9", "H-2", "D-10", "F-2", "F-4"], ["EMPLOY"], "전입한 날부터 15일 이내"),
    "IMMDEC12": ("출입국관리법 시행령", "제12조·별표1의2", "동반(F-3) 체류자격은 전문인력 등 체류자격을 가진 사람의 배우자 및 미성년 자녀에게 부여된다. 단순기능인력(E-9 등)의 가족 동반은 원칙적으로 제한된다.",
                 -3650, None, ["E-7", "D-10", "F-2"], ["FAMILY_INVITATION"], "초청 전 동반 가능 체류자격 확인"),
    "EPS8": ("외국인근로자의 고용 등에 관한 법률", "제8조", "외국인근로자를 고용하려는 사용자는 내국인 구인 노력을 한 후 직업안정기관에 외국인근로자 고용허가를 신청해야 한다.",
             -3650, None, ["E-9", "H-2"], ["RECRUIT"], "내국인 구인노력 기간 후 신청"),
    "EPS13": ("외국인근로자의 고용 등에 관한 법률", "제13조", "사용자는 외국인근로자의 퇴직금 지급을 위해 근로계약 효력발생일부터 15일 이내에 출국만기보험·신탁에 가입해야 한다.",
              -3650, -60, ["E-9", "H-2"], ["ONBOARD", "EXIT"], "근로계약 효력발생일부터 15일 이내 가입"),
    "EPS17": ("외국인근로자의 고용 등에 관한 법률", "제17조", "사용자는 외국인근로자와의 근로계약 해지, 이탈 등 고용과 관련된 중요 사항을 변경하면 고용센터에 신고해야 한다.",
              -3650, None, ["E-9", "H-2"], ["EXIT", "ABSCOND", "CONTRACT_TERMINATION"], "사유 발생일부터 15일 이내 신고"),
    "EPS18": ("외국인근로자의 고용 등에 관한 법률", "제18조·제18조의2", "외국인근로자의 취업활동 기간은 입국일부터 3년이며, 사용자가 재고용을 요청하면 1회에 한해 1년 10개월 범위에서 연장할 수 있다.",
              -3650, None, ["E-9", "H-2"], ["MOVE", "VISA_EXPIRY"], "취업활동 기간 만료 전 재고용 신청"),
    "EPS25": ("외국인근로자의 고용 등에 관한 법률", "제25조", "외국인근로자는 근로계약 해지, 휴업·폐업 등 정해진 사유가 있으면 다른 사업장으로 변경을 신청할 수 있다.",
              -3650, None, ["E-9", "H-2"], ["WORKPLACE_CHANGE", "CONTRACT_TERMINATION"], "사업장 변경 신청 기간 내"),
    "LSA17": ("근로기준법", "제17조", "사용자는 근로계약을 체결할 때 임금, 소정근로시간, 휴일, 연차휴가 등 근로조건을 명시하고 서면으로 교부해야 한다.",
              -3650, None, [], ["RECRUIT", "MOVE"], "계약 체결 시 서면 교부"),
    "LSA26": ("근로기준법", "제26조", "사용자는 근로자를 해고하려면 적어도 30일 전에 예고해야 하며, 예고하지 않으면 30일분 이상의 통상임금을 지급해야 한다.",
              -3650, None, [], ["CONTRACT_TERMINATION"], "해고 30일 전 예고"),
    "LSA36": ("근로기준법", "제36조", "사용자는 근로자가 퇴직하면 그 지급 사유가 발생한 때부터 14일 이내에 임금, 퇴직금 등 일체의 금품을 지급해야 한다.",
              -3650, None, [], ["EXIT", "CONTRACT_TERMINATION"], "퇴직일부터 14일 이내 지급"),
    "OSH29": ("산업안전보건법", "제29조", "사업주는 근로자에게 정기적으로 안전보건교육을 하고, 채용할 때와 작업내용을 변경할 때에도 교육을 해야 한다.",
              -3650, None, [], ["ONBOARD", "EMPLOY"], "채용 시 및 정기 교육"),
    "OSH57": ("산업안전보건법", "제57조", "사업주는 산업재해로 사망자가 발생하거나 3일 이상 휴업이 필요한 부상·질병이 발생하면 산업재해조사표를 작성해 관할 지방고용노동관서에 제출해야 한다.",
              -3650, None, [], ["INDUSTRIAL_ACCIDENT"], "재해 발생일부터 1개월 이내 제출"),
    "IACI36": ("산업재해보상보험법", "제36조", "업무상 재해를 입은 근로자는 요양급여, 휴업급여 등 보험급여를 근로복지공단에 청구할 수 있다. 외국인근로자도 동일하게 적용된다.",
               -3650, None, [], ["INDUSTRIAL_ACCIDENT"], "요양급여 신청"),
}

# (단계, 제목, 설명, 기준일, D-n, 기간, 서류, 법령, 비자필터, 안내 URL)
HIKOREA = "https://www.hikorea.go.kr"
EPS = "https://www.eps.go.kr"
TEMPLATES = [
    ("RECRUIT", "근로계약 체결(모국어본 포함)", "표준근로계약서를 모국어 번역본과 함께 작성·서명한다.", "hire_date", -75, 7, ["표준근로계약서", "여권 사본"], "LSA17", [], None),
    ("RECRUIT", "고용허가서 발급 신청", "내국인 구인노력 후 고용센터에 고용허가를 신청한다.", "hire_date", -70, 14, ["내국인 구인노력 증명", "사업자등록증"], "EPS8", ["E-9", "H-2"], EPS),
    ("RECRUIT", "사증발급인정서 신청", "하이코리아에서 사증발급인정서를 신청한다.", "hire_date", -60, 14, ["사증발급인정신청서", "고용계약서", "학위·경력 증명서"], "IMM18", ["E-7", "D-10", "E-2"], HIKOREA),
    ("RECRUIT", "사증 발급·항공권 확정 확인", "사증 발급과 항공권을 확인한다.", "hire_date", -20, 7, ["사증 사본", "항공권"], None, [], None),
    ("ENTRY", "입국일·항공편 확정", "입국 일정과 항공편을 확정해 공유한다.", "entry_date", -10, 3, ["항공권"], None, [], None),
    ("ENTRY", "숙소 배정 및 생활용품 준비", "기숙사·숙소를 배정하고 생활용품을 준비한다.", "entry_date", -3, 5, ["숙소 배정표"], None, [], None),
    ("ENTRY", "공항 픽업", "입국일에 공항 픽업을 진행한다.", "entry_date", 0, 1, [], None, [], None),
    ("ENTRY", "외국인근로자 취업교육 이수", "입국 후 지정 기관에서 취업교육을 이수한다.", "entry_date", 3, 3, ["취업교육 수료증"], "EPS8", ["E-9", "H-2"], EPS),
    ("ONBOARD", "모국어 근로계약서 교부 확인", "모국어 근로계약서를 교부하고 수령 확인을 받는다.", "hire_date", 1, 1, ["근로계약서 수령 확인서"], "LSA17", [], None),
    ("ONBOARD", "급여 계좌 개설", "급여 계좌 개설을 지원한다.", "hire_date", 7, 5, ["통장 사본"], None, [], None),
    ("ONBOARD", "채용 시 산업안전보건교육", "채용 시 안전보건교육을 실시하고 기록한다.", "hire_date", 7, 3, ["교육 이수 확인서"], "OSH29", [], None),
    ("ONBOARD", "4대보험 취득 신고", "국민연금·건강보험·고용보험·산재보험 취득 신고를 한다.", "hire_date", 14, 7, ["외국인등록증 또는 여권 사본"], None, [], None),
    ("ONBOARD", "출국만기보험·보증보험 가입", "근로계약 효력발생일부터 15일 이내 가입한다.", "hire_date", 15, 7, ["보험 가입 신청서"], "EPS13", ["E-9", "H-2"], EPS),
    ("ONBOARD", "외국인등록 신청", "입국일부터 90일 이내 외국인등록을 신청한다.", "entry_date", 90, 30, ["통합신청서", "여권", "사진", "체류지 입증서류"], "IMM31", [], HIKOREA),
    ("EMPLOY", "체류기간 만료 사전 안내", "체류기간 만료 120일 전 직원과 연장 계획을 확인한다.", "visa_expiry", -120, 7, [], "IMM25", [], None),
    ("EMPLOY", "체류기간 연장허가 신청", "체류기간 만료 최소 33일 전까지 연장허가를 신청한다 (사내 처리 기준).", "visa_expiry", -33, 30, ["통합신청서", "여권", "외국인등록증", "재직증명서", "체류지 입증서류"], "IMM25", [], HIKOREA),
    ("EMPLOY", "체류지·근무처 변경 사항 점검", "체류지·근무처 변경 여부를 점검하고 필요 시 신고한다.", "stage_start", 30, 7, ["임대차계약서(변경 시)"], "IMM36", [], HIKOREA),
    ("EMPLOY", "정기 산업안전보건교육", "분기별 정기 안전보건교육을 실시한다.", "stage_start", 90, 5, ["교육 이수 확인서"], "OSH29", [], None),
    ("EMPLOY", "연말정산 서류 제출", "연말정산 공제 서류를 제출받는다.", "stage_start", 120, 14, ["소득·세액공제 증명서류"], None, [], None),
    ("MOVE", "근로계약 갱신 체결", "계약 만료 30일 전 갱신 계약을 체결한다.", "contract_end", -30, 14, ["갱신 근로계약서(모국어본)"], "LSA17", [], None),
    ("MOVE", "재고용(취업활동 기간 연장) 신청", "취업활동 기간 만료 전 재고용을 신청한다.", "contract_end", -60, 14, ["재고용 신청서", "근로계약서"], "EPS18", ["E-9", "H-2"], EPS),
    ("MOVE", "부서·근무처 변경 신고", "근무처가 바뀌면 허가 또는 신고를 한다.", "stage_start", 15, 7, ["근무처변경 신고서"], "IMM21", [], HIKOREA),
    ("MOVE", "직급·급여 변경 반영", "인사·급여 시스템에 변경 사항을 반영한다.", "stage_start", 7, 3, ["인사발령문"], None, [], None),
    ("EXIT", "숙소 반납 및 정산", "숙소 반납과 공과금 정산을 한다.", "resignation_date", 0, 3, ["숙소 점검표"], None, [], None),
    ("EXIT", "출국만기보험 청구 안내", "출국만기보험금 청구 방법을 안내한다.", "resignation_date", 0, 7, ["보험금 청구서", "출국 예정 항공권"], "EPS13", ["E-9", "H-2"], None),
    ("EXIT", "퇴직금·금품 청산", "퇴직일부터 14일 이내 임금·퇴직금을 지급한다.", "resignation_date", 14, 7, ["퇴직금 산정서", "급여명세서"], "LSA36", [], None),
    ("EXIT", "4대보험 상실 신고", "4대보험 자격 상실 신고를 한다.", "resignation_date", 14, 5, [], None, [], None),
    ("EXIT", "고용변동 신고", "고용센터·출입국관서에 고용변동(퇴직)을 신고한다.", "resignation_date", 15, 7, ["고용변동 신고서"], "EPS17", [], EPS),
    ("EXIT", "출국 확인", "출국 사실을 확인하고 기록을 종료한다.", "resignation_date", 30, 7, ["출국 확인서"], "IMM19", [], None),
]

CONTACTS = {
    "imm": {"name": "외국인종합안내센터(하이코리아)", "phone": "1345", "url": HIKOREA, "note": "체류 민원 상담·예약"},
    "office": {"name": "관할 출입국·외국인관서", "phone": "1345", "url": HIKOREA, "note": "방문 신고·허가"},
    "eps": {"name": "고용센터(고용노동부)", "phone": "1350", "url": EPS, "note": "고용허가·고용변동 신고"},
    "comwel": {"name": "근로복지공단", "phone": "1588-0075", "url": "https://www.comwel.or.kr", "note": "산재 요양·보험급여"},
    "labor": {"name": "관할 지방고용노동관서", "phone": "1350", "url": "https://www.moel.go.kr", "note": "산업재해조사표 제출"},
    "counsel": {"name": "외국인력상담센터", "phone": "1577-0071", "url": "https://www.migrantok.org", "note": "다국어 상담"},
    "police": {"name": "관할 경찰서", "phone": "112", "url": "", "note": "실종·안전 확인"},
    "insure": {"name": "삼성화재(출국만기보험 사업자)", "phone": "1588-3339", "url": "", "note": "보험 청구"},
}


def step(order, title, desc, offset, duration, docs=None):
    return {"order": order, "title": title, "description": desc, "offset_days": offset,
            "duration_days": duration, "docs": docs or []}


PLAYBOOKS = [
    ("VISA_EXPIRY", "비자(체류기간) 만료 임박 대응", "체류기간 만료 전 연장 또는 출국을 결정하고 처리한다.",
     [step(1, "직원 면담 및 연장 의사 확인", "연장·변경·출국 중 방향을 결정한다.", 0, 2),
      step(2, "연장 요건·필요 서류 확인", "체류자격별 연장 요건과 서류를 확인한다.", 1, 2, ["재직증명서", "체류지 입증서류"]),
      step(3, "하이코리아 방문 예약 또는 전자민원 신청", "만료일 전 신청을 완료한다.", 2, 3, ["통합신청서", "여권", "외국인등록증"]),
      step(4, "허가 결과 확인 및 인사 DB 갱신", "새 만료일을 반영한다.", 7, 5)],
     ["통합신청서", "여권", "외국인등록증", "재직증명서", "체류지 입증서류", "수수료"], ["imm", "office"], ["IMM25", "EPS18"]),
    ("STATUS_CHANGE", "체류자격 변경 대응", "다른 체류자격 활동 전 변경허가를 받는다.",
     [step(1, "변경 대상 체류자격 요건 검토", "학력·경력·점수 요건을 확인한다.", 0, 3),
      step(2, "회사 측 서류 준비", "고용계약서, 사업자등록증 등을 준비한다.", 2, 3, ["고용계약서", "사업자등록증"]),
      step(3, "체류자격 변경허가 신청", "활동 시작 전 신청한다.", 5, 3, ["통합신청서", "여권", "외국인등록증"]),
      step(4, "결과 확인 및 근로조건 반영", "새 체류자격·기간을 반영한다.", 14, 5)],
     ["통합신청서", "고용계약서", "사업자등록증 사본", "학위·경력 증명서"], ["imm", "office"], ["IMM24", "IMM18"]),
    ("ABSCOND", "무단 이탈 대응", "연락 두절 시 안전 확인 후 법정 기한 내 신고한다.",
     [step(1, "연락 시도 및 안전 확인", "동료·숙소·가족을 통해 소재를 확인한다.", 0, 2),
      step(2, "경위서 작성", "최종 출근일·연락 시도 기록을 정리한다.", 1, 1, ["경위서", "출근 기록"]),
      step(3, "고용센터 이탈 신고", "5일 이상 무단 결근 시 고용변동(이탈) 신고를 한다.", 5, 2, ["고용변동 신고서"]),
      step(4, "출입국관서 고용변동 신고", "사유를 안 날부터 15일 이내 신고한다.", 6, 2, ["외국인 고용변동 신고서"]),
      step(5, "숙소·임금 정산 및 기록 종료", "미지급 임금은 별도 관리한다.", 10, 5)],
     ["경위서", "출근 기록", "고용변동 신고서"], ["eps", "office", "police"], ["EPS17", "IMM19"]),
    ("INDUSTRIAL_ACCIDENT", "산업재해 대응", "응급 조치 후 산재 신청과 재해조사표 제출을 진행한다.",
     [step(1, "응급 조치 및 병원 이송", "통역 지원을 함께 배치한다.", 0, 1),
      step(2, "재해 경위 조사·증거 보존", "현장 사진과 목격자 진술을 확보한다.", 0, 2, ["사고 경위서", "현장 사진"]),
      step(3, "산업재해조사표 제출", "3일 이상 휴업 시 1개월 이내 제출한다.", 3, 10, ["산업재해조사표"]),
      step(4, "근로복지공단 요양급여 신청 지원", "모국어로 절차를 안내한다.", 3, 7, ["요양급여신청서", "진단서"]),
      step(5, "체류기간 확인·연장 필요 여부 검토", "치료 기간이 체류기간을 넘으면 연장을 준비한다.", 10, 3),
      step(6, "재발 방지 대책 수립·교육", "안전교육을 실시한다.", 14, 7)],
     ["사고 경위서", "산업재해조사표", "진단서", "요양급여신청서"], ["comwel", "labor", "counsel"], ["OSH57", "IACI36"]),
    ("CONTRACT_TERMINATION", "계약 해지 대응", "해고 예고, 금품 청산, 고용변동 신고를 기한 내 처리한다.",
     [step(1, "해지 사유·절차 적법성 검토", "해고 예고 및 정당한 사유를 확인한다.", 0, 3),
      step(2, "해고 예고 통지(모국어 병기)", "30일 전 서면 통지한다.", 2, 1, ["해고예고 통지서"]),
      step(3, "사업장 변경 안내", "E-9 근로자는 사업장 변경 신청 절차를 안내한다.", 3, 3),
      step(4, "퇴직일 금품 청산", "14일 이내 임금·퇴직금을 지급한다.", 30, 14, ["퇴직금 산정서"]),
      step(5, "고용센터·출입국관서 고용변동 신고", "15일 이내 신고한다.", 30, 10, ["고용변동 신고서"])],
     ["해고예고 통지서", "퇴직금 산정서", "고용변동 신고서"], ["eps", "office", "counsel"], ["LSA26", "LSA36", "EPS17", "EPS25", "IMM19"]),
    ("FAMILY_INVITATION", "가족 초청 대응", "동반 가능 체류자격 확인 후 사증발급인정서 신청을 지원한다.",
     [step(1, "동반 가능 여부 확인", "본인 체류자격에 따른 F-3 동반 가능 여부를 확인한다.", 0, 2),
      step(2, "가족관계·재정 서류 준비", "가족관계 증명과 소득 증명을 준비한다.", 2, 10, ["가족관계증명서(아포스티유)", "재직증명서", "소득금액증명"]),
      step(3, "사증발급인정서 신청", "하이코리아에서 신청한다.", 12, 7, ["사증발급인정신청서"]),
      step(4, "입국 후 외국인등록 안내", "가족 입국 후 90일 이내 등록을 안내한다.", 30, 5)],
     ["가족관계증명서", "재직증명서", "소득금액증명", "신원보증서"], ["imm", "office"], ["IMMDEC12", "IMM24", "IMM31"]),
    ("WORKPLACE_CHANGE", "근무처 변경 대응", "근무처 변경·추가 시 사전 허가 또는 신고를 한다.",
     [step(1, "변경 유형 확인(허가/신고)", "체류자격별 절차를 확인한다.", 0, 2),
      step(2, "근무처변경 허가 신청 또는 신고", "변경 전 허가를 받거나 기한 내 신고한다.", 2, 5, ["근무처변경 신청서", "고용계약서"]),
      step(3, "인사 정보·체류지 갱신", "새 근무지 정보를 반영한다.", 7, 3)],
     ["근무처변경 신청서", "고용계약서", "사업자등록증"], ["office", "eps"], ["IMM21", "EPS25"]),
]

EMPLOYEES = [
    # 사번, 한글, 영문, 국적, 비자, 부서, 직급, 단계, 입사, 입국, 비자만료, 계약만료, 퇴사, 언어, 담당, 체류지
    ("EMP001", "응우옌 반 안", "Nguyen Van An", "베트남", "E-9", "생산1팀", "사원", "EMPLOY", -400, -405, 20, 700, None, "vi", 1, "경기도 안산시 단원구 원곡동"),
    ("EMP002", "람 바하두르 타파", "Ram Bahadur Thapa", "네팔", "E-9", "생산2팀", "사원", "ONBOARD", -20, -25, 1050, 1050, None, "ne", 1, "경기도 화성시 향남읍"),
    ("EMP003", "아크말 카리모프", "Akmal Karimov", "우즈베키스탄", "E-9", "물류팀", "사원", "EMPLOY", -700, -705, 45, 380, None, "uz", 2, "충남 아산시 둔포면"),
    ("EMP004", "마리아 산토스", "Maria Santos", "필리핀", "E-9", "생산1팀", "사원", "ENTRY", 10, 5, 1100, 1100, None, "en", 1, ""),
    ("EMP005", "부디 산토소", "Budi Santoso", "인도네시아", "E-9", "생산2팀", "사원", "RECRUIT", 60, 55, 1150, 1150, None, "id", 2, ""),
    ("EMP006", "왕웨이", "Wang Wei", "중국", "F-4", "품질관리팀", "대리", "MOVE", -1200, -1200, 80, 30, None, "zh", 2, "서울특별시 구로구 가리봉동"),
    ("EMP007", "존 밀러", "John Miller", "미국", "E-7", "연구소", "책임", "EMPLOY", -500, -505, 300, 230, None, "en", 1, "경기도 성남시 분당구"),
    ("EMP008", "프리야 샤르마", "Priya Sharma", "인도", "E-7", "IT팀", "선임", "ONBOARD", -10, -12, 700, 720, None, "en", 2, "서울특별시 강서구"),
    ("EMP009", "속 다라", "Sok Dara", "캄보디아", "E-9", "생산1팀", "사원", "EXIT", -1700, -1705, -5, 7, 7, "km", 1, "경기도 안산시 단원구"),
    ("EMP010", "바트에르덴", "Bat-Erdene Ganbold", "몽골", "D-10", "경영지원팀", "인턴", "RECRUIT", 30, 25, 150, 180, None, "mn", 2, "서울특별시 마포구"),
    ("EMP011", "쩐 티 호아", "Tran Thi Hoa", "베트남", "F-2", "생산2팀", "반장", "EMPLOY", -2000, -2005, 500, 365, None, "vi", 1, "경기도 시흥시 정왕동"),
    ("EMP012", "굴나라 압둘라에바", "Gulnara Abdullaeva", "우즈베키스탄", "H-2", "물류팀", "사원", "EMPLOY", -300, -300, 200, 400, None, "uz", 2, "경기도 평택시 포승읍"),
    ("EMP013", "아웅 코", "Aung Ko", "미얀마", "E-9", "생산1팀", "사원", "EXIT", -1800, -1805, 40, -3, -3, "my", 1, "경기도 화성시 팔탄면"),
]

# 고객사 샘플 (가상의 회사): 이름, 업종, 담당자, 전화, 이메일, 주소, 계약 시작(일), 계약 만료(일), 소속 부서
CLIENTS = [
    ("한빛정밀", "제조(자동차 부품)", "이수진 과장", "031-480-1200", "hr@hanbit-sample.kr", "경기도 안산시 단원구 성곡동",
     -730, 45, ["생산1팀", "생산2팀"]),
    ("대성로지스", "물류·창고", "최민호 팀장", "041-530-7700", "people@daesung-sample.kr", "충남 아산시 둔포면",
     -400, 330, ["물류팀"]),
    ("미래바이오텍", "연구·IT 서비스", "정하늘 책임", "02-6200-3300", "global@mirae-sample.kr", "경기도 성남시 분당구 판교로",
     -200, 530, ["연구소", "IT팀", "품질관리팀", "경영지원팀"]),
]
# 고객사 요청사항·고려사항·주택 인테리어·계약 조항: 고객사, 종류, 중요도, 제목, 내용, 출처, 기한(일 / None), 완료 여부, 비용(원)
CLIENT_NOTES = [
    ("한빛정밀", "housing", "high", "신규 입국자 기숙사 2호실 인테리어",
     "도배·장판 교체, 2층 침대 2개, 개인 사물함 4개, 에어컨 1대 설치. 12월 입국 전 완료 필요.", "견적서 (한빛인테리어)", 14, False, 6_800_000),
    ("한빛정밀", "housing", "normal", "기숙사 공용 주방 가전 교체", "냉장고·전자레인지·인덕션 교체.", "현장 점검", None, False, 2_150_000),
    ("한빛정밀", "consider", "high", "할랄 식단 제공 검토", "인도네시아 근로자 입국 예정으로 구내식당 할랄 메뉴 추가 여부 검토.",
     "고객사 인사팀", 30, False, None),
    ("대성로지스", "housing", "high", "숙소 방범창·도어락 설치", "숙소 1층 방범창 4곳, 전자 도어락 3개 설치.", "숙소 점검 결과", 21, False, 1_900_000),
    ("대성로지스", "consider", "normal", "야간 근무 통근 차량", "야간조 근무자 통근 차량(승합 1대) 운영 비용 검토.", "고객사 메일", None, False, 1_200_000),
    ("미래바이오텍", "housing", "normal", "E-7 연구원 사택 입주 청소·가구", "가족 동반 입주 전 사택 청소, 커튼·식탁 구입.", "사택 담당", 40, True, 1_350_000),
    ("한빛정밀", "contract", "critical", "비자 만료 60일 전 서면 통보 의무",
     "외국인 근로자의 체류기간 만료 60일 전까지 연장 가능 여부와 일정을 고객사 인사팀에 서면으로 통보해야 한다. 미통보 시 위약 사유.",
     "위탁계약서 제7조 2항", None, False),
    ("한빛정밀", "contract", "high", "산재 발생 시 24시간 이내 보고",
     "업무 중 사고 발생 시 24시간 이내 고객사 안전관리자에게 보고하고 산업재해조사표 사본을 공유한다.",
     "위탁계약서 제11조", None, False),
    ("한빛정밀", "request", "high", "12월 신규 입국자 기숙사 배정 명단 요청",
     "12월 입국 예정자의 기숙사 배정 명단과 입국일을 미리 보내 달라는 요청.", "2026-11 정기 미팅", 10, False),
    ("한빛정밀", "request", "normal", "모국어 안전교육 자료 비치", "베트남어·네팔어 안전교육 자료를 라인별로 비치해 달라는 요청.",
     "현장 담당자 전화", None, True),
    ("대성로지스", "contract", "critical", "근무처 변경·이탈 시 즉시 통보",
     "근로자 이탈 또는 근무처 변경 사유 발생 시 당일 고객사에 통보한다. 고용변동 신고는 대행사가 기한 내 처리.",
     "업무위탁계약서 제5조", None, False),
    ("대성로지스", "request", "high", "지게차 안전교육 이수증 제출", "물류팀 외국인 근로자 전원의 지게차 안전교육 이수증을 이번 달 안에 제출 요청.",
     "고객사 메일 (최민호 팀장)", 20, False),
    ("미래바이오텍", "contract", "high", "연구 보안서약서 입사 전 징구",
     "연구소·IT 직무 외국인은 입사 전에 보안서약서와 반출 금지 서약을 받아 원본을 고객사에 전달한다.",
     "서비스 계약서 부속서 2", None, False),
    ("미래바이오텍", "request", "normal", "가족 초청 진행 상황 월 1회 공유", "E-7 연구원의 가족 초청 진행 상황을 월 1회 메일로 공유 요청.",
     "킥오프 미팅", None, False),
]

CASES = [
    ("VISA_EXPIRY", "베트남", "E-9", -400, "체류기간 만료 2주 전 연장 신청 누락 발견", "재고용 대상자의 체류기간 만료 14일 전에 연장 신청이 누락된 것을 발견함.",
     "하이코리아 방문 예약이 마감되어 전자민원으로 즉시 신청하고, 재고용 확인서를 고용센터에서 당일 발급받음.", "만료 5일 전 연장허가 완료. 이후 D-120 사전 알림을 체크리스트에 추가함.", "success", 9, ["연장", "재고용", "전자민원"], ["IMM25", "EPS18"]),
    ("VISA_EXPIRY", "우즈베키스탄", "E-9", -250, "취업활동 기간 만료 직원의 재고용 요청", "3년 취업활동 기간 만료 예정 직원을 재고용하려 함.",
     "만료 60일 전 재고용 신청서를 고용센터에 제출하고 근로계약을 갱신함.", "1년 10개월 연장 승인.", "success", 21, ["재고용", "연장"], ["EPS18"]),
    ("VISA_EXPIRY", "중국", "F-4", -120, "재외동포 체류기간 연장 시 서류 보완 요청", "F-4 연장 신청 후 체류지 입증서류 보완 요청을 받음.",
     "임대차계약서 사본과 전입신고 확인서를 추가 제출함.", "보완 후 7일 만에 허가.", "partial", 15, ["F-4", "서류보완", "체류지"], ["IMM25", "IMM36"]),
    ("STATUS_CHANGE", "몽골", "D-10", -300, "구직(D-10)에서 특정활동(E-7) 체류자격 변경", "인턴 종료 후 정규직 채용에 따라 E-7 변경 필요.",
     "직무 코드와 학위 요건을 검토하고 고용계약서·사업자등록증 등을 준비해 변경허가 신청.", "E-7 변경허가 완료, 2년 체류기간 부여.", "success", 28, ["D-10", "E-7", "체류자격변경"], ["IMM24", "IMM18"]),
    ("STATUS_CHANGE", "인도", "E-7", -90, "E-7 근로자의 거주(F-2) 점수제 변경 검토", "장기 근속 E-7 직원이 F-2 점수제 변경을 문의함.",
     "소득 요건과 한국어 능력 점수를 확인하고 필요 서류를 안내함.", "점수 미달로 1년 후 재신청 예정.", "fail", 10, ["F-2", "점수제"], ["IMM24"]),
    ("ABSCOND", "베트남", "E-9", -500, "주말 이후 연락 두절된 직원", "월요일부터 출근하지 않고 연락이 되지 않음.",
     "동료·숙소 확인 후 5일째 고용센터 이탈 신고, 출입국관서 고용변동 신고를 진행함.", "15일 이내 신고 완료, 과태료 없음. 숙소 정산 처리.", "success", 12, ["이탈", "고용변동", "신고"], ["EPS17", "IMM19"]),
    ("ABSCOND", "캄보디아", "E-9", -200, "무단 결근 3일 후 복귀한 사례", "개인 사정으로 3일간 무단 결근 후 복귀함.",
     "이탈 신고 전 면담으로 사유 확인, 취업규칙에 따라 경고 처리. 신고는 하지 않음.", "정상 근무 복귀.", "success", 4, ["무단결근", "면담"], ["EPS17"]),
    ("ABSCOND", "네팔", "E-9", -700, "이탈 신고 지연으로 과태료 부과", "이탈 사실을 인지하고도 신고가 늦어짐.",
     "담당자 교체 과정에서 인수인계 누락. 인지 후 22일 만에 신고.", "과태료 부과. 이후 이력 시스템으로 인수인계 체계화.", "fail", 22, ["이탈", "신고지연", "과태료"], ["IMM19", "EPS17"]),
    ("INDUSTRIAL_ACCIDENT", "필리핀", "E-9", -350, "프레스 작업 중 손가락 부상", "프레스 작업 중 손가락 골절로 4주 진단.",
     "응급 이송 후 통역 동행, 산업재해조사표 제출, 근로복지공단 요양급여 신청 지원.", "산재 승인, 6주 후 복귀. 방호장치 보강.", "success", 45, ["산재", "요양급여", "프레스"], ["OSH57", "IACI36"]),
    ("INDUSTRIAL_ACCIDENT", "인도네시아", "E-9", -150, "산재 치료 중 체류기간 만료 도래", "산재 요양 중 체류기간 만료가 다가옴.",
     "요양 증빙을 첨부해 치료 목적 체류기간 연장을 신청함.", "치료 기간 동안 체류기간 연장 허가.", "success", 20, ["산재", "연장", "치료"], ["IACI36", "IMM25"]),
    ("INDUSTRIAL_ACCIDENT", "우즈베키스탄", "H-2", -60, "지게차 충돌 경상", "물류창고에서 지게차와 접촉해 타박상.",
     "병원 진료 후 3일 미만 휴업으로 조사표 제출 대상 아님 확인. 안전교육 실시.", "업무 복귀, 동선 분리 조치.", "success", 3, ["지게차", "안전교육"], ["OSH57", "OSH29"]),
    ("CONTRACT_TERMINATION", "미얀마", "E-9", -420, "경영상 사유로 인한 계약 해지와 사업장 변경", "라인 축소로 일부 인원 계약 해지 필요.",
     "30일 전 모국어 병기 해고 예고, 사업장 변경 신청 안내, 14일 이내 금품 청산.", "분쟁 없이 사업장 변경 완료.", "success", 35, ["계약해지", "사업장변경", "해고예고"], ["LSA26", "LSA36", "EPS25"]),
    ("CONTRACT_TERMINATION", "베트남", "E-9", -100, "본인 희망 퇴사와 사업장 변경 요청", "근로자가 사업장 변경을 원해 합의 해지.",
     "합의서 작성, 고용변동 신고, 퇴직금 정산.", "합의 해지 완료, 신고 기한 준수.", "success", 14, ["합의해지", "고용변동"], ["EPS17", "LSA36"]),
    ("FAMILY_INVITATION", "미국", "E-7", -330, "E-7 연구원의 배우자·자녀 동반 초청", "연구원이 배우자와 자녀 초청을 요청함.",
     "F-3 동반 요건 확인, 아포스티유 가족관계 서류 준비, 사증발급인정서 신청 지원.", "3주 만에 사증발급인정서 발급, 가족 입국 후 외국인등록 완료.", "success", 40, ["F-3", "동반", "가족초청"], ["IMMDEC12", "IMM31"]),
    ("FAMILY_INVITATION", "베트남", "E-9", -50, "E-9 근로자의 배우자 초청 문의", "E-9 근로자가 배우자 동반을 문의함.",
     "E-9는 동반 체류자격이 원칙적으로 허용되지 않음을 안내하고 단기 방문 방법을 설명함.", "단기방문(C-3) 초청으로 대체.", "partial", 5, ["E-9", "동반불가", "단기방문"], ["IMMDEC12"]),
    ("WORKPLACE_CHANGE", "중국", "F-4", -180, "계열사 파견에 따른 근무처 추가", "계열사 프로젝트 파견으로 근무처 추가 필요.",
     "F-4는 근무처 신고 대상이 아님을 확인하고 내부 인사 기록만 갱신.", "추가 절차 없이 파견 진행.", "success", 2, ["근무처추가", "F-4"], ["IMM21"]),
]


def seed_if_empty():
    if LifecycleStage.query.first():
        return False
    random.seed(42)
    db.session.info["skip_activity_log"] = True
    try:
        _seed()
        db.session.commit()
    finally:
        db.session.info["skip_activity_log"] = False
    return True


def _seed():
    stages = {}
    for i, (code, ko, en, desc, color) in enumerate(STAGES, start=1):
        s = LifecycleStage(code=code, name_ko=ko, name_en=en, order_no=i, description=desc, color=color)
        db.session.add(s)
        stages[code] = s

    laws = {}
    for key, (name, article, summary, enf, amd, visas, stg, rule) in LAWS.items():
        law = Law(name=name, article=article, summary=summary, enforced_on=d(enf), amended_on=d(amd) if amd else None,
                  source_url=LAW_URL + name.replace(" ", ""), affected_visas=visas, affected_stages=stg,
                  deadline_rule=rule, external_id=key, keywords=LAW_KEYWORDS.get(key, []))
        db.session.add(law)
        laws[key] = law
    db.session.flush()

    for i, (sc, title, desc, base, off, dur, docs, lk, vf, url) in enumerate(TEMPLATES, start=1):
        db.session.add(ChecklistTemplate(
            stage=stages[sc], title=title, description=desc, base_date_type=base, offset_days=off,
            duration_days=dur, required_docs=docs, law_id=laws[lk].id if lk else None, visa_filter=vf,
            guide_url=url, order_no=i,
        ))
    # 최근 개정 법령(IMM25)에 연결된 템플릿 하나는 검토 필요 상태로 시작
    db.session.flush()

    for st, title, summary, steps, docs, contacts, law_keys in PLAYBOOKS:
        pb = Playbook(situation_type=st, title=title, summary=summary, steps=steps, required_docs=docs,
                      contacts=[CONTACTS[c] for c in contacts])
        pb.laws = [laws[k] for k in law_keys]
        db.session.add(pb)

    # 사용자: 관리자 + 담당 관리자 2명
    admin = User(login_id="admin", role="admin", name="시스템 관리자", must_change_password=True)
    m1 = User(login_id="manager1", role="admin", name="김지현", must_change_password=True)
    m2 = User(login_id="manager2", role="admin", name="박준호", must_change_password=True)
    for u in (admin, m1, m2):
        u.set_password("1234")
        db.session.add(u)
    db.session.flush()
    managers = {1: m1, 2: m2}

    emps = []
    order = [s[0] for s in STAGES]
    for idx, row in enumerate(EMPLOYEES):
        (no, ko, en, nat, visa, dept, pos, stage_code, hire, entry, vexp, cend, resign, lang, mgr, addr) = row
        stage_idx = order.index(stage_code)
        emp = Employee(
            emp_no=no, name_ko=ko, name_en=en, nationality=nat, visa_type=visa, department=dept, position=pos,
            hire_date=d(hire), entry_date=d(entry), visa_expiry=d(vexp), contract_end=d(cend) if cend is not None else None,
            resignation_date=d(resign) if resign is not None else None, language=lang,
            manager_id=managers[mgr].id, current_stage_id=stages[stage_code].id, address=addr,
            phone=f"010-{random.randint(2000, 9899)}-{random.randint(1000, 9999)}",
            email=en.split()[0].lower() + f"{idx + 1}@example.com",
            stage_started_on=d(max(hire, -60)) if stage_code in ("EMPLOY",) else d(-random.randint(3, 20)),
            esrm_id=None if no == "EMP010" else f"ESRM-{1000 + idx}",
        )
        emp.stage = stages[stage_code]
        db.session.add(emp)
        db.session.flush()
        user = User(login_id=no.lower(), role="employee", employee_id=emp.id, name=ko,
                    language="ko" if lang == "ko" else "en")
        user.set_password("1234")
        db.session.add(user)

        # 이전 단계 체크리스트는 완료 상태로, 현재 단계는 일부 완료
        for code in order[: stage_idx + 1]:
            items = generate_checklist(emp, stages[code])
            db.session.flush()
            for j, item in enumerate(items):
                if code != stage_code:
                    _complete(item, item.due_date)
                elif item.due_date < T():
                    if j % 2 == 0:
                        _complete(item, item.due_date - timedelta(days=1))
                elif j % 3 == 1:
                    item.status = "in_progress"
                    if item.task:
                        item.task.progress = 40
                        item.task.status = "in_progress"
        emps.append(emp)
    db.session.flush()

    seed_clients()
    seed_outbound()

    # 추가 일반 업무 (간트)
    extra = [
        (0, "체류기간 연장 서류 수집", -5, 6, 30), (2, "재고용 면담", 3, 4, 0), (5, "갱신 계약 조건 협의", -2, 10, 50),
        (6, "연구소 보안 교육", 5, 2, 0), (10, "반장 직무교육", 10, 3, 0), (11, "H-2 근무처 신고 점검", -8, 3, 60),
    ]
    for ei, name, start, dur, prog in extra:
        e = emps[ei]
        db.session.add(Task(employee=e, stage_id=e.current_stage_id, name=name, start_date=d(start),
                            end_date=d(start + dur - 1), progress=prog, assignee_id=e.manager_id,
                            status="done" if prog >= 100 else ("in_progress" if prog else "pending")))

    # 사례
    for st, nat, visa, occ, title, desc, resp, res, outcome, dur, tags, lks in CASES:
        c = Case(situation_type=st, nationality=nat, visa_type=visa, occurred_on=d(occ), title=title,
                 description=desc, response=resp, result=res, outcome=outcome, duration_days=dur, tags=tags,
                 created_at=datetime.combine(d(occ + dur), datetime.min.time()) + timedelta(hours=10))
        c.updated_at = c.created_at
        c.laws = [laws[k] for k in lks]
        db.session.add(c)

    db.session.flush()
    seed_notifications()

    # 검토 필요 예시: 최근 개정된 IMM25 관련 템플릿
    for t in ChecklistTemplate.query.filter_by(law_id=laws["IMM25"].id).all():
        t.needs_review = True
    pb = Playbook.query.filter_by(situation_type="VISA_EXPIRY").first()
    pb.needs_review = True

    # 문의
    db.session.add_all([
        Inquiry(employee=emps[0], manager_id=emps[0].manager_id, subject="체류기간 연장 서류 문의",
                content="연장 신청에 필요한 서류가 무엇인지 알려주세요. 재직증명서는 어디서 받나요?"),
        Inquiry(employee=emps[1], manager_id=emps[1].manager_id, subject="Bank account",
                content="Which bank should I use for my salary account? Can someone help me on Saturday?"),
        Inquiry(employee=emps[6], manager_id=emps[6].manager_id, subject="Family invitation",
                content="I would like to invite my wife and son. What documents do I need?", status="answered",
                answer="F-3 동반 초청이 가능합니다. 가족관계증명서(아포스티유)와 재직증명서를 준비해 주세요.",
                answered_at=datetime.now() - timedelta(days=2)),
    ])

    # 상황 대응 예시 (비자 만료 임박 직원)
    sit = Situation(employee=emps[0], situation_type="VISA_EXPIRY", occurred_on=d(-3), playbook=pb,
                    description="체류기간 만료 20일 전. 연장 신청 서류가 아직 준비되지 않음.", created_by=m1.id)
    db.session.add(sit)
    db.session.flush()
    apply_playbook(sit)

    # 활동 이력 샘플
    now = datetime.now()
    samples = [
        (m1, emps[0], "status_change", "manual", "체크리스트 '체류기간 만료 사전 안내' 상태: 대기 → 완료"),
        (None, emps[2], "update", "esrm", "직원 '아크말 카리모프' 전화: 010-1111-2222 → 010-3456-7890"),
        (m2, emps[5], "stage_change", "manual", "왕웨이: 단계 전환 재직 관리 → 이동·승진·재계약"),
        (m1, emps[1], "create", "manual", "직원 등록: 람 바하두르 타파"),
        (None, emps[8], "status_change", "system", "체크리스트 '숙소 반납 및 정산' 상태: 대기 → 지연"),
        (m2, emps[7], "update", "manual", "업무 '급여 계좌 개설' 종료일: 변경"),
        (m1, emps[10], "status_change", "manual", "체크리스트 '정기 산업안전보건교육' 상태: 진행 → 완료"),
        (None, emps[6], "update", "esrm", "직원 '존 밀러' 체류지: 서울특별시 강남구 → 경기도 성남시 분당구"),
        (m1, emps[12], "stage_change", "manual", "아웅 코: 단계 전환 재직 관리 → 퇴사·출국"),
        (m2, emps[11], "update", "manual", "직원 '굴나라 압둘라에바' 담당 관리자: 김지현 → 박준호"),
    ]
    rows = []
    for k in range(30):
        u, e, action, src, desc = samples[k % len(samples)]
        rows.append(ActivityLog(
            created_at=now - timedelta(days=k // 2, hours=random.randint(0, 9), minutes=random.randint(0, 59)),
            user_id=u.id if u else None, actor_name=u.name if u else ("ESRM" if src == "esrm" else "system"),
            employee_id=e.id, entity_type="employee" if action != "status_change" else "checklist_item",
            entity_id=e.id, action=action, source=src, description=desc,
        ))
    db.session.add_all(rows)

    # ESRM 동기화 로그 샘플 (실패 2건 포함)
    for k in range(15):
        e = emps[k % len(emps)]
        failed = k in (1, 4)
        db.session.add(ESRMSyncLog(
            synced_at=now - timedelta(hours=k * 3 + 1), direction="inbound" if k % 3 == 0 else "outbound",
            trigger="scheduler" if k % 2 else "auto", entity_type="employee", entity_id=e.id,
            status="failed" if failed else "success",
            payload=f'{{"emp_no": "{e.emp_no}"}}',
            error_message="ESRM 503 Service Unavailable (Mock)" if failed else None,
        ))


def _complete(item, when):
    item.status = "done"
    item.completed_at = min(when, T())
    if item.task:
        item.task.progress = 100
        item.task.status = "done"


def seed_notifications():
    """최근 사례·최근 개정 법령으로 알림 샘플 생성"""
    from .models import Notification

    now = datetime.now()
    for c in Case.query.filter(Case.occurred_on >= d(-75)).all():
        db.session.add(Notification(kind="case_new", title=f"새 사례: {c.title}", body=c.result,
                                    link=f"/cases/{c.id}", ref_type="case", ref_id=c.id,
                                    created_at=now - timedelta(days=max(0, (T() - c.occurred_on).days - 45))))
    for law in Law.query.filter(Law.amended_on >= d(-90)).all():
        db.session.add(Notification(kind="law_amended", title=f"법령 개정: {law.full_name}", body=law.summary,
                                    link=f"/laws/{law.id}", ref_type="law", ref_id=law.id,
                                    created_at=datetime.combine(law.amended_on, datetime.min.time()) + timedelta(hours=9)))


# ================================================================ Outbound: 해외 파견 한국인 임직원
OUT_STAGES = [
    ("OUT_PREP", "파견 결정·비자 준비", "Assignment & Visa", "파견 발령, 현지 취업비자·노동허가 준비", "#6f42c1"),
    ("OUT_DEPART", "출국 준비", "Pre-departure", "사회보장협정 가입증명, 보험, 항공·이사, 오리엔테이션", "#0dcaf0"),
    ("OUT_SETTLE", "현지 정착", "Settling-in", "현지 거주등록, 재외국민등록, 계좌·세무번호, 주거", "#20c997"),
    ("OUT_WORK", "현지 근무", "On Assignment", "현지 비자 연장, 세무 신고, 정기 귀국 휴가", "#0d6efd"),
    ("OUT_RETURN", "귀임 준비", "Repatriation", "귀임 발령, 현지 비자·거주등록 말소, 세무 정산", "#fd7e14"),
    ("OUT_BACK", "귀국·복귀", "Return & Reintegration", "국내 복귀 발령, 4대보험 재가입, 연말정산", "#6c757d"),
]
# 단계, 제목, 설명, 기준일, 기준일로부터(일), 기간(일), 필요 서류
OUT_TEMPLATES = [
    ("OUT_PREP", "해외 파견 발령·파견 조건 합의서 작성", "파견 기간, 수당, 주거·교육 지원, 귀임 조건을 합의서로 정리한다.", "entry_date", -60, 7, ["파견 조건 합의서", "발령장"]),
    ("OUT_PREP", "현지 취업비자 서류 준비 (아포스티유·번역 공증)", "학위·경력·범죄경력 서류에 아포스티유를 받고 현지어 번역 공증을 준비한다.", "entry_date", -55, 14, ["학위증명서(아포스티유)", "경력증명서", "범죄경력회보서", "여권 사본"]),
    ("OUT_PREP", "현지 취업비자·노동허가 신청", "현지 법인 초청장과 고용계약서로 취업비자(노동허가)를 신청한다.", "entry_date", -40, 21, ["비자 신청서", "현지 법인 초청장", "고용계약서"]),
    ("OUT_PREP", "파견 전 건강검진·예방접종", "현지 요구 검진과 권장 예방접종을 마친다.", "entry_date", -30, 7, ["건강검진 결과서", "예방접종 증명서"]),
    ("OUT_DEPART", "사회보장협정 가입증명서 발급", "국민연금공단에서 가입증명서를 받아 현지 연금 이중 가입을 피한다 (협정 체결국).", "entry_date", -21, 7, ["가입증명서 신청서", "파견 증명서"]),
    ("OUT_DEPART", "해외 체류자 보험·현지 의료보험 가입", "해외 근로자 상해·질병 보험과 현지 의료보험을 준비한다.", "entry_date", -14, 7, ["보험 증권"]),
    ("OUT_DEPART", "항공권·해외 이사·임시 숙소 예약", "출국 항공권, 이삿짐 운송, 도착 후 임시 숙소를 예약한다.", "entry_date", -14, 10, ["항공권", "이사 견적서"]),
    ("OUT_DEPART", "출국 전 오리엔테이션 (현지 법규·안전)", "현지 노동·출입국 법규, 안전 수칙, 비상 연락망을 안내한다.", "entry_date", -5, 3, []),
    ("OUT_SETTLE", "현지 거주(외국인) 등록", "도착 후 기한 안에 현지 외국인 거주 등록(임시거주증 등)을 마친다.", "stage_start", 7, 14, ["여권", "비자", "주소 증명"]),
    ("OUT_SETTLE", "재외국민등록 (관할 영사관)", "90일 이상 체류 시 관할 공관에 재외국민등록을 한다.", "stage_start", 14, 7, ["여권 사본"]),
    ("OUT_SETTLE", "현지 은행 계좌·세무번호 발급", "급여 계좌와 현지 납세자 번호를 발급받는다.", "stage_start", 10, 10, ["여권", "고용계약서"]),
    ("OUT_SETTLE", "주거 임대차 계약·가족 학교 등록", "주거를 계약하고 동반 자녀의 학교 등록을 지원한다.", "stage_start", 20, 14, ["임대차 계약서"]),
    ("OUT_WORK", "현지 비자·노동허가 연장", "현지 비자(체류허가) 만료 전에 연장을 신청한다.", "visa_expiry", -60, 30, ["재직증명서", "여권", "비자 연장 신청서"]),
    ("OUT_WORK", "현지 소득세 신고·국내 이중과세 확인", "현지 소득세 신고 후 국내 외국납부세액공제 자료를 챙긴다.", "stage_start", 60, 14, ["현지 원천징수 영수증"]),
    ("OUT_WORK", "연 1회 귀국 휴가·건강검진", "파견 조건에 따른 정기 귀국 휴가와 건강검진 일정을 잡는다.", "stage_start", 180, 7, []),
    ("OUT_RETURN", "귀임 발령·국내 복귀 부서 협의", "귀임 일정과 국내 복귀 부서·직무를 확정한다.", "contract_end", -60, 14, ["귀임 발령장"]),
    ("OUT_RETURN", "현지 비자·거주등록 말소 및 세무 정산", "출국 전 현지 체류허가 말소와 출국 세무 정산을 한다.", "contract_end", -14, 14, ["세무 정산서"]),
    ("OUT_RETURN", "귀국 이사·현지 임대차 해지", "이삿짐 운송과 현지 임대차·공과금 해지를 처리한다.", "contract_end", -21, 21, ["임대차 해지 확인서"]),
    ("OUT_BACK", "국내 복귀 발령·인사 정보 갱신", "복귀 발령을 내고 주소·연락처 등 인사 정보를 갱신한다.", "stage_start", 3, 3, []),
    ("OUT_BACK", "국내 4대보험·국민연금 재가입 확인", "파견 중 정지·적용 제외된 4대보험을 다시 확인한다.", "stage_start", 7, 7, []),
    ("OUT_BACK", "해외 근로소득 연말정산·외국납부세액공제", "해외 근로소득과 현지 납부 세액을 연말정산에 반영한다.", "stage_start", 30, 30, ["현지 납세 증명서"]),
]
# 사번, 이름, 영문, 파견 국가, 현지 비자, 부서, 직급, 단계, 입사, 출국(파견 시작), 비자 만료, 파견 종료, 귀임, 고객사, 담당, 현지 주소
OUT_EMPLOYEES = [
    ("OUT001", "김민준", "Kim Min-jun", "베트남", "노동허가(LĐ)", "생산기술팀", "과장", "OUT_WORK", -2400, -300, 25, 430, None, "한빛정밀", 1, "Bac Ninh, Viet Nam"),
    ("OUT002", "이서연", "Lee Seo-yeon", "베트남", "노동허가(LĐ)", "품질팀", "대리", "OUT_SETTLE", -1500, -12, 700, 720, None, "한빛정밀", 1, "Bac Ninh, Viet Nam"),
    ("OUT003", "박지훈", "Park Ji-hoon", "미국", "L-1A", "연구소", "책임", "OUT_WORK", -3000, -500, 80, 230, None, "미래바이오텍", 2, "San Diego, CA, USA"),
    ("OUT004", "최유진", "Choi Yu-jin", "미국", "L-1B", "IT팀", "선임", "OUT_PREP", -900, 45, 800, 775, None, "미래바이오텍", 2, ""),
    ("OUT005", "정하준", "Jung Ha-jun", "독일", "EU Blue Card", "연구소", "선임", "OUT_RETURN", -2000, -700, 60, 40, None, "미래바이오텍", 1, "Frankfurt, Germany"),
    ("OUT006", "강예린", "Kang Ye-rin", "인도네시아", "KITAS", "물류팀", "과장", "OUT_DEPART", -1800, 18, 380, 380, None, "대성로지스", 2, ""),
    ("OUT007", "윤도현", "Yoon Do-hyun", "중국", "Z 취업비자", "물류팀", "차장", "OUT_WORK", -4000, -420, 150, 310, None, "대성로지스", 1, "Shanghai, China"),
]


def seed_outbound():
    """Outbound 단계·템플릿·샘플 파견 직원을 넣는다 (이미 있으면 아무것도 하지 않음).
    샘플 파견 직원에게는 로그인 계정을 만들지 않는다 (운영 DB 에 약한 비밀번호 계정이 생기지 않도록)."""
    if LifecycleStage.query.filter_by(direction="outbound").first():
        return False
    stages = {}
    for i, (code, ko, en, desc, color) in enumerate(OUT_STAGES, start=1):
        st = LifecycleStage(code=code, name_ko=ko, name_en=en, order_no=i, description=desc, color=color,
                            direction="outbound")
        db.session.add(st)
        stages[code] = st
    db.session.flush()
    for i, (sc, title, desc, base, off, dur, docs) in enumerate(OUT_TEMPLATES, start=1):
        db.session.add(ChecklistTemplate(stage=stages[sc], title=title, description=desc, base_date_type=base,
                                         offset_days=off, duration_days=dur, required_docs=docs, visa_filter=[],
                                         order_no=i))
    db.session.flush()
    managers = {1: User.query.filter_by(login_id="manager1").first(), 2: User.query.filter_by(login_id="manager2").first()}
    fallback = User.query.filter_by(role="admin").order_by(User.id).first()
    clients = {c.name: c for c in Client.query.all()}
    order = [s[0] for s in OUT_STAGES]
    for idx, row in enumerate(OUT_EMPLOYEES):
        (no, ko, en, country, visa, dept, pos, stage_code, hire, depart, vexp, dend, ret, cname, mgr, addr) = row
        if Employee.query.filter_by(emp_no=no).first():
            continue
        mgr_user = managers.get(mgr) or fallback
        emp = Employee(
            emp_no=no, name_ko=ko, name_en=en, nationality="대한민국", country=country, direction="outbound",
            visa_type=visa, department=dept, position=pos, hire_date=d(hire), entry_date=d(depart),
            visa_expiry=d(vexp), contract_end=d(dend), resignation_date=d(ret) if ret is not None else None,
            language="ko", manager_id=mgr_user.id if mgr_user else None, current_stage_id=stages[stage_code].id,
            address=addr, phone=f"010-{3100 + idx * 7:04d}-{5200 + idx * 13:04d}",
            email=en.split()[0].lower() + f".{en.split()[-1].lower()}@example.com",
            stage_started_on=d(max(depart, -90)) if stage_code == "OUT_WORK" else d(-(5 + idx * 3)),
            client=clients.get(cname),
        )
        emp.stage = stages[stage_code]
        db.session.add(emp)
        db.session.flush()
        for code in order[: order.index(stage_code) + 1]:
            items = generate_checklist(emp, stages[code])
            db.session.flush()
            for j, item in enumerate(items):
                if code != stage_code:
                    _complete(item, item.due_date)
                elif item.due_date < T() and j % 2 == 0:
                    _complete(item, item.due_date - timedelta(days=1))
                elif j % 3 == 1:
                    item.status = "in_progress"
                    if item.task:
                        item.task.progress = 40
                        item.task.status = "in_progress"
    db.session.flush()
    return True


def seed_clients():
    """고객사 샘플을 넣고 부서 기준으로 직원을 연결한다 (이미 고객사가 있으면 아무것도 하지 않음)."""
    if Client.query.first():
        return False
    admin = User.query.filter_by(login_id="admin").first()
    by_dept = {}
    for name, ind, cname, phone, email, addr, cstart, cend, depts in CLIENTS:
        c = Client(name=name, industry=ind, contact_name=cname, contact_phone=phone, contact_email=email,
                   address=addr, contract_start=d(cstart), contract_end=d(cend))
        db.session.add(c)
        for dept in depts:
            by_dept[dept] = c
    db.session.flush()
    clients = {c.name: c for c in Client.query.all()}
    for row in CLIENT_NOTES:
        cname, kind, imp, title, content, source, due, done = row[:8]
        cost = row[8] if len(row) > 8 else None
        db.session.add(ClientNote(client=clients[cname], kind=kind, importance=imp, title=title, content=content,
                                  cost=cost, cost_paid=bool(cost and done),
                                  source=source, due_date=d(due) if due is not None else None,
                                  status="done" if done else "open", created_by=admin.id if admin else None))
    first = clients[CLIENTS[0][0]]
    for e in Employee.query.filter(Employee.client_id.is_(None)).all():
        e.client = by_dept.get(e.department, first)
    return True


def backfill():
    """기존 DB 를 새 기능에 맞춰 보완: 법령 키워드, 비자 33일 기준, 알림 샘플."""
    from .models import Notification
    from .services import calc_due

    changed = False
    for law in Law.query.all():
        if not law.keywords and law.external_id in LAW_KEYWORDS:
            law.keywords = LAW_KEYWORDS[law.external_id]
            changed = True
    for t in ChecklistTemplate.query.filter_by(base_date_type="visa_expiry").all():
        if (t.offset_days or 0) > -33:
            t.offset_days = -33
            changed = True
            for item in ChecklistItem.query.filter(ChecklistItem.template_id == t.id, ChecklistItem.status != "done").all():
                due, _ = calc_due(item.employee, t)
                if due != item.due_date:
                    item.due_date = due
                    if item.task:
                        dur = (item.task.end_date - item.task.start_date).days
                        item.task.end_date = due
                        item.task.start_date = due - timedelta(days=dur)
    if seed_clients():
        changed = True
    if seed_outbound():
        changed = True
    if not Notification.query.first():
        # 처음 보완할 때: 샘플 사례의 등록일을 발생일 기준으로 맞춰 'NEW' 표시가 모두 붙지 않게 한다
        for c in Case.query.filter(Case.source_entity.is_(None)).all():
            if c.occurred_on and c.occurred_on < T() - timedelta(days=30):
                c.created_at = datetime.combine(c.occurred_on + timedelta(days=c.duration_days or 0), datetime.min.time())
                c.updated_at = c.created_at
        seed_notifications()
        changed = True
    if changed:
        db.session.info["skip_activity_log"] = True
        try:
            db.session.commit()
        finally:
            db.session.info["skip_activity_log"] = False

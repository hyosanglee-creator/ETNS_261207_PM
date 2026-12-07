"""간단한 한국어/영어 사전. 키는 한국어 문구이며, 영어 번역이 없으면 한국어를 그대로 보여준다."""

EN = {
    # 공통·메뉴
    "외국인 임직원 생애주기 관리": "Foreign Employee Lifecycle Manager",
    "대시보드": "Dashboard", "대시보드·생애주기": "Dashboard & Lifecycle", "긴급": "Urgent", "높음": "High", "보통": "Normal", "할 일": "To do", "완료됨": "Done", "조직원": "Employees", "생애주기": "Lifecycle", "간트차트": "Gantt",
    "사례": "Cases", "법령": "Laws", "상황 대응": "Situations", "ESRM": "ESRM", "이력": "History",
    "문의": "Inquiries", "내 정보": "My Profile", "내 체크리스트": "My Checklist", "내 일정": "My Schedule",
    "로그아웃": "Log out", "로그인": "Log in", "비밀번호 변경": "Change password", "저장": "Save", "취소": "Cancel",
    "검색": "Search", "초기화": "Reset", "등록": "Register", "수정": "Edit", "삭제": "Delete", "상세": "Detail",
    "목록": "List", "전체": "All", "확인": "Confirm", "닫기": "Close", "보기": "View", "업로드": "Upload",
    "상태": "Status", "기한": "Due", "완료": "Done", "진행": "In progress", "임박": "Due soon", "지연": "Overdue",
    "대기": "Pending", "담당자": "Assignee", "담당 관리자": "Manager", "메모": "Memo", "없음": "None",
    "관리자 로그인": "Admin Login", "직원 로그인": "Employee Login", "아이디": "ID", "비밀번호": "Password",
    "로그인 화면 선택": "Choose login", "관리자": "Administrator", "직원": "Employee",
    "초기 비밀번호를 사용 중입니다. 비밀번호를 변경해 주세요.": "You are using the initial password. Please change it.",
    "현재 비밀번호": "Current password", "새 비밀번호": "New password", "새 비밀번호 확인": "Confirm new password",
    # 직원 화면
    "내 현재 단계": "My current stage", "체크리스트 진행률": "Checklist progress", "제출할 서류": "Documents to submit",
    "다가오는 기한": "Upcoming deadlines", "비자 만료": "Visa expiry", "남은 일수": "Days left",
    "기본 정보": "Basic information", "비자 정보": "Visa information", "연락처 수정": "Edit contact",
    "이름": "Name", "영문 이름": "English name", "국적": "Nationality", "부서": "Department", "직급": "Position",
    "입사일": "Hire date", "입국일": "Entry date", "비자": "Visa", "비자 종류": "Visa type",
    "비자 만료일": "Visa expiry date", "체류지": "Address", "전화": "Phone", "이메일": "Email", "언어": "Language",
    "사번": "Employee No.", "현재 단계": "Current stage", "항목": "Item", "필요 서류": "Required documents",
    "관련 법령": "Related law", "처리 방법": "How to", "서류 업로드": "Upload document", "제출한 서류": "Submitted documents",
    "파일 선택": "Choose file", "서류명": "Document name", "제출일": "Submitted",
    "담당 관리자에게 문의": "Ask your manager", "제목": "Subject", "내용": "Message", "문의 남기기": "Send inquiry",
    "내 문의 내역": "My inquiries", "답변": "Answer", "답변 대기": "Waiting for answer", "답변 완료": "Answered",
    "체류지를 바꾸면 15일 이내에 체류지 변경 신고가 필요합니다. 담당 관리자에게 알려 주세요.":
        "If you change your address, you must report it within 15 days. Please let your manager know.",
    "제출할 서류가 없습니다.": "No documents to submit.", "다가오는 기한이 없습니다.": "No upcoming deadlines.",
    "체크리스트가 없습니다.": "No checklist items.", "업무 일정": "Task schedule", "일": "Day", "주": "Week", "월": "Month",
    "업무": "Task", "시작일": "Start", "종료일": "End", "진행률": "Progress", "단계": "Stage",
    "문의가 접수되었습니다.": "Your inquiry has been sent.", "연락처가 수정되었습니다.": "Contact updated.",
    "파일이 업로드되었습니다.": "File uploaded.", "허용되지 않는 파일 형식입니다.": "File type not allowed.",
    "접근 권한이 없습니다.": "Access denied.", "페이지를 찾을 수 없습니다.": "Page not found.",
    "서버 오류가 발생했습니다.": "Server error occurred.", "처음으로": "Home",
    "아이디 또는 비밀번호가 올바르지 않습니다.": "Invalid ID or password.",
    "직원 계정은 직원 로그인 화면을 이용하세요.": "Employees must use the employee login page.",
    "관리자 계정은 관리자 로그인 화면을 이용하세요.": "Administrators must use the admin login page.",
    "비밀번호가 변경되었습니다.": "Password changed.", "현재 비밀번호가 올바르지 않습니다.": "Current password is incorrect.",
    "새 비밀번호가 일치하지 않거나 4자 미만입니다.": "New passwords do not match or are shorter than 4 characters.",
    "읽기 전용": "Read only",
}


def translate(text, lang="ko"):
    if lang == "en":
        return EN.get(text, text)
    return text

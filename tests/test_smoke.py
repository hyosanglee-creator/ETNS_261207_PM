"""전체 기능 점검 테스트: python -m pytest -q tests"""
import io
import re
from datetime import date, timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import (
    ActivityLog, Case, ChecklistItem, ChecklistTemplate, Employee, Law, Situation, Task, User,
)
from config import TestingConfig


@pytest.fixture()
def app(tmp_path):
    app = create_app(TestingConfig)
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()  # 메모리 DB 는 연결을 닫으면 사라진다


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, role="admin", login_id="admin", pw="1234"):
    return client.post(f"/{role}/login", data={"login_id": login_id, "password": pw}, follow_redirects=False)


def test_auth_and_permissions(client):
    assert client.get("/admin/dashboard").status_code == 302  # 미로그인 차단
    assert client.get("/reloc/").status_code == 302
    r = login(client, "admin", "emp001")  # 직원 계정으로 관리자 로그인 시도
    assert r.status_code == 200 and "직원 로그인".encode() in r.data
    assert login(client, "employee", "emp001").status_code == 302
    assert client.get("/admin/dashboard").status_code == 403
    assert client.get("/admin/employees/2").status_code == 403
    assert client.get("/lifecycle/checklist/2").status_code == 403
    assert client.get("/reloc/").status_code == 403
    assert client.get("/reloc/panel/2").status_code == 403
    assert client.get("/gantt/").status_code == 404  # 간트차트는 피벗에서 삭제
    client.get("/logout")
    assert login(client, "employee", "admin").status_code == 200  # 관리자 계정은 직원 화면 불가
    assert login(client, "admin", "admin", "wrong").status_code == 200


ADMIN_PAGES = [
    "/admin/api/stage-counts", "/admin/employees", "/admin/employees?q=응우옌&sort=visa&dir=desc",
    "/admin/employees?nationality=베트남&visa_type=E-9&stage=4&inactive=1", "/admin/employees/new",
    "/admin/employees/1", "/admin/employees/1/edit", "/admin/employees/export", "/admin/employees/import",
    "/admin/employees/import/template", "/admin/logs", "/admin/logs?source=esrm&start=2020-01-01",
    "/admin/logs/export", "/admin/inquiries", "/admin/inquiries?status=all",
    "/lifecycle/board", "/lifecycle/stages", "/lifecycle/templates", "/lifecycle/templates?review=1",
    "/lifecycle/templates/new", "/lifecycle/templates/1/edit", "/lifecycle/checklist/1",
    "/reloc/", "/reloc/?f=today", "/reloc/?f=week", "/reloc/?f=overdue", "/reloc/?f=confirm", "/reloc/?scope=all&q=응우옌",
    "/reloc/panel/1", "/reloc/packages", "/reloc/packages?status=pending", "/reloc/package/1", "/reloc/package/1?t=HOSPITAL&lang=both",
    "/reloc/templates", "/reloc/agencies", "/reloc/cards", "/reloc/person/1", "/reloc/person/1/classify", "/reloc/client/1",
    "/reloc/handover", "/reloc/handover/1", "/reloc/import", "/reloc/export.xlsx", "/reloc/today.txt",
    "/cases/", "/cases/?q=이탈 신고", "/cases/?situation_type=ABSCOND&visa=E-9", "/cases/new", "/cases/1",
    "/cases/1/edit", "/cases/api/similar?type=VISA_EXPIRY&visa=E-9", "/laws", "/laws/new", "/laws/1",
    "/laws/1/edit", "/laws/review", "/playbooks", "/playbooks/new", "/playbooks/1/edit", "/situations",
    "/situations/new", "/situations/1", "/password", "/lifecycle/",
    "/cases/?view=keyword", "/cases/?view=period&kw=이탈", "/cases/?view=keyword&q=연장",
    "/laws?view=keyword", "/laws?view=period&kw=비자", "/admin/notifications", "/admin/notifications?kind=law",
]


def test_admin_pages(client):
    login(client)
    for url in ADMIN_PAGES:
        r = client.get(url)
        assert r.status_code == 200, f"{url} -> {r.status_code}"
    assert client.get("/admin/employees/9999").status_code == 404


def test_employee_pages(client):
    login(client, "employee", "emp002")
    for url in ["/employee/dashboard", "/employee/profile", "/employee/checklist", "/employee/inquiries", "/password"]:
        assert client.get(url).status_code == 200, url
    assert client.get("/employee/schedule").status_code == 302
    client.get("/lang/en")
    r = client.get("/employee/dashboard")
    assert b"My current stage" in r.data


def test_employee_actions(app, client):
    login(client, "employee", "emp002")
    r = client.post("/employee/profile", data={"phone": "010-9999-0000", "email": "x@example.com", "address": "새 주소"},
                    follow_redirects=True)
    assert r.status_code == 200
    with app.app_context():
        emp = db.session.get(Employee, 2)
        assert emp.phone == "010-9999-0000"
        assert ActivityLog.query.filter_by(employee_id=2, field_name="phone").count() >= 1
        item = next(i for i in emp.checklist_items if i.status != "done")
        item_id = item.id
    r = client.post(f"/employee/checklist/{item_id}/upload",
                    data={"file": (io.BytesIO(b"%PDF-1.4 test"), "passport.pdf"), "doc_name": "여권 사본"},
                    content_type="multipart/form-data", follow_redirects=True)
    assert r.status_code == 200
    r = client.post(f"/employee/checklist/{item_id}/upload",
                    data={"file": (io.BytesIO(b"x"), "evil.exe")}, content_type="multipart/form-data", follow_redirects=True)
    assert "허용되지 않는".encode() in r.data or b"not allowed" in r.data
    client.post("/employee/inquiries", data={"subject": "테스트 문의", "content": "내용"})
    with app.app_context():
        from app.models import Document, Inquiry

        doc = Document.query.filter_by(employee_id=2).first()
        assert doc is not None
        assert Inquiry.query.filter_by(subject="테스트 문의").count() == 1
        doc_id = doc.id
    assert client.get(f"/lifecycle/documents/{doc_id}").status_code == 200
    client.get("/logout")
    login(client, "employee", "emp001")
    assert client.get(f"/lifecycle/documents/{doc_id}").status_code == 403  # 다른 직원 서류 차단


def test_employee_crud_and_stage_flow(app, client):
    login(client)
    r = client.post("/admin/employees/new", data={
        "emp_no": "", "name_ko": "테스트", "name_en": "Test", "nationality": "태국", "visa_type": "E-9",
        "hire_date": (date.today() + timedelta(days=60)).isoformat(),
        "visa_expiry": (date.today() + timedelta(days=1000)).isoformat(), "language": "en", "department": "생산1팀",
    })
    assert r.status_code == 302
    with app.app_context():
        emp = Employee.query.filter_by(name_ko="테스트").first()
        assert emp and emp.user and emp.user.check_password("1234")
        items = [i for i in emp.checklist_items]
        assert items and all(i.task for i in items)  # 체크리스트·간트 자동 생성
        emp_id = emp.id
        ids = [i.id for i in items]
    for iid in ids:
        r = client.post(f"/lifecycle/checklist/item/{iid}/status", data={"status": "done"})
    assert "ask_advance=1" in r.headers["Location"]  # 모든 항목 완료 → 전환 확인
    client.post(f"/lifecycle/employee/{emp_id}/advance", data={})
    with app.app_context():
        emp = db.session.get(Employee, emp_id)
        assert emp.stage.code == "ENTRY"
        assert any(i.stage_id == emp.current_stage_id for i in emp.checklist_items)
        assert Task.query.filter_by(employee_id=emp_id, progress=100).count() == len(ids)
    # 수정 → 이력
    client.post(f"/admin/employees/{emp_id}/edit", data={
        "emp_no": "EMP014", "name_ko": "테스트2", "nationality": "태국", "visa_type": "E-9",
        "hire_date": date.today().isoformat(), "visa_expiry": (date.today() + timedelta(days=900)).isoformat(),
    })
    with app.app_context():
        assert ActivityLog.query.filter_by(employee_id=emp_id, field_name="name_ko").count() == 1
    client.post(f"/admin/employees/{emp_id}/deactivate")
    with app.app_context():
        emp = db.session.get(Employee, emp_id)
        assert not emp.is_active and not emp.user.is_active
    assert login(client, "employee", "emp014").status_code == 200  # 로그인 차단


def test_cases_and_laws(app, client):
    login(client)
    with app.app_context():
        item = ChecklistItem.query.filter_by(status="done").first()
        iid = item.id
    r = client.get(f"/cases/new?item={iid}")
    assert r.status_code == 200
    r = client.post("/cases/new", data={"title": "신규 사례 테스트", "situation_type": "ABSCOND", "visa_type": "E-9",
                                        "nationality": "베트남", "description": "무단 이탈 테스트", "tags": "이탈, 테스트",
                                        "outcome": "success", "law_ids": ["1"]})
    assert r.status_code == 302
    r = client.get("/cases/?q=테스트")
    assert "신규 사례 테스트".encode() in r.data  # FTS5 검색
    rows = client.get("/cases/api/similar?type=ABSCOND&visa=E-9&nationality=베트남&q=이탈").get_json()
    assert rows[0]["score"] >= 80
    # 법령 개정 → 검토 필요 표시
    with app.app_context():
        law = Law.query.filter_by(external_id="EPS13").first()
        ChecklistTemplate.query.update({"needs_review": False})
        db.session.commit()
        law_id = law.id
    r = client.post(f"/laws/{law_id}/edit", data={"name": law.name, "article": "제13조", "summary": "개정 요약",
                                                  "amended_on": date.today().isoformat(), "affected_visas": ["E-9"],
                                                  "affected_stages": ["ONBOARD", "EXIT"]}, follow_redirects=True)
    assert "검토 필요".encode() in r.data
    with app.app_context():
        assert ChecklistTemplate.query.filter_by(needs_review=True, law_id=law_id).count() >= 1
    assert client.post("/laws/collect", follow_redirects=True).status_code == 200


def test_situation_flow(app, client):
    login(client)
    r = client.post("/situations/new", data={"employee_id": 3, "situation_type": "ABSCOND",
                                             "description": "3일째 연락 두절, 이탈 신고 필요"})
    assert r.status_code == 302
    sit_id = int(re.search(r"/situations/(\d+)", r.headers["Location"]).group(1))
    r = client.get(f"/situations/{sit_id}")
    assert "이 경로로 진행".encode() in r.data and "유사 사례".encode() in r.data
    client.post(f"/situations/{sit_id}/apply")
    with app.app_context():
        sit = db.session.get(Situation, sit_id)
        assert sit.status == "in_progress" and len(sit.checklist_items) == len(sit.playbook.steps)
        assert all(i.task for i in sit.checklist_items)
    r = client.post(f"/situations/{sit_id}/close")
    assert "/cases/new?situation=" in r.headers["Location"]
    assert client.get(r.headers["Location"]).status_code == 200


def test_csv_import(app, client):
    login(client)
    csv_text = ("사번,이름(한글),이름(영문),국적,부서,직급,입사일,입국일,비자,비자만료일,계약만료일,퇴사일,체류지,전화,이메일,언어,단계코드,담당자ID\n"
                ",가나다,Ganada,베트남,생산1팀,사원,2026-12-01,2026-11-28,E-9,2029-11-27,,,,,,vi,RECRUIT,\n"
                "EMP001,중복,Dup,베트남,,,2026-12-01,,E-9,2029-11-27,,,,,,vi,,\n")
    r = client.post("/admin/employees/import", data={"file": (io.BytesIO(csv_text.encode("cp949")), "a.csv")},
                    content_type="multipart/form-data")
    assert r.status_code == 200 and "사번 중복".encode() in r.data
    r = client.post("/admin/employees/import", data={"confirm": "1"}, follow_redirects=True)
    assert "1명을 등록".encode() in r.data
    with app.app_context():
        assert Employee.query.filter_by(name_ko="가나다").count() == 1


def test_stage_and_template_admin(app, client):
    login(client)
    r = client.post("/lifecycle/stages", data={"code": "LEAVE", "name_ko": "휴직", "order_no": 7})
    assert r.status_code == 302
    r = client.post("/lifecycle/templates/new", data={"stage_id": 1, "title": "새 항목", "base_date_type": "hire_date",
                                                      "offset_days": "-10", "duration_days": "3", "is_active": "1"})
    assert r.status_code == 302
    with app.app_context():
        assert ChecklistTemplate.query.filter_by(title="새 항목").count() == 1
    r = client.post("/admin/inquiries/1/answer", data={"answer": "답변입니다"})
    assert r.status_code == 302


def test_priority_and_visa_rule(app, client):
    from app.models import VISA_LEAD_DAYS

    with app.app_context():
        tpl = ChecklistTemplate.query.filter_by(base_date_type="visa_expiry").all()
        assert tpl and all(t.offset_days <= -VISA_LEAD_DAYS for t in tpl)  # 비자 업무는 만료 33일 전 기준
        item = ChecklistItem.query.join(ChecklistTemplate).filter(ChecklistTemplate.base_date_type == "visa_expiry").first()
        if item and not item.base_date_missing:
            assert item.due_date <= item.employee.visa_expiry - timedelta(days=VISA_LEAD_DAYS)
        emp = db.session.get(Employee, 1)
        emp.visa_expiry = date.today() + timedelta(days=20)  # 33일 기준선 지남 → 비자 업무 긴급
        it = ChecklistItem(employee=emp, stage_id=emp.current_stage_id, title="체류기간 연장허가 신청",
                           due_date=date.today() + timedelta(days=15))
        db.session.add(it)
        db.session.commit()
        assert it.is_visa_related and it.priority_level == "urgent"
        it.priority = "normal"  # 수동 지정 우선
        assert it.priority_level == "normal"
        it.status = "done"
        assert it.priority_level is None
        normal = ChecklistItem(employee=emp, title="일반 업무", due_date=date.today() + timedelta(days=30))
        assert normal.priority_level == "normal"


def test_notifications_flow(app, client):
    from app.models import Notification, NotificationRead

    login(client)
    html = client.get("/reloc/").get_data(as_text=True)
    assert 'id="notifPopup"' in html  # 샘플 알림 → 팝업
    with app.app_context():
        before = Notification.query.count()
    r = client.post("/cases/new", data={"title": "테스트 새 사례", "situation_type": "ABSCOND", "outcome": "success",
                                        "tags": "이탈, 신고"}, follow_redirects=False)
    assert r.status_code == 302
    client.post("/laws/1/edit", data={"name": "출입국관리법", "article": "제18조", "summary": "개정된 요약",
                                     "amended_on": date.today().isoformat(), "keywords": "체류자격, 신규키워드"})
    with app.app_context():
        kinds = [n.kind for n in Notification.query.order_by(Notification.id.desc()).limit(2)]
        assert Notification.query.count() == before + 2 and set(kinds) == {"case_new", "law_amended"}
        assert db.session.get(Law, 1).keywords == ["체류자격", "신규키워드"]
        nid = Notification.query.order_by(Notification.id.desc()).first().id
    assert client.get(f"/admin/notifications/{nid}/go").status_code == 302
    assert client.post("/admin/notifications/read", json={"all": True}).get_json()["ok"]
    with app.app_context():
        assert NotificationRead.query.count() == Notification.query.count()
    assert 'id="notifPopup"' not in client.get("/reloc/").get_data(as_text=True)


def test_grouping_and_related_changes(app, client):
    from app.services import group_by_half, match_changes, recent_changes

    with app.app_context():
        groups = group_by_half(Case.query.all(), lambda c: c.occurred_on)
        assert sum(len(g["items"]) for g in groups) == Case.query.count()
        assert all(g["label"].endswith(("상반기", "하반기", "이전")) for g in groups)
        changes = recent_changes()
        assert any(c["type"] == "law" for c in changes) and any(c["type"] == "case" for c in changes)
        visa_items = [i for i in ChecklistItem.query.all() if i.is_visa_related and i.status != "done"]
        assert any(match_changes(i, changes) for i in visa_items)  # 체류기간 연장 업무 ↔ 최근 개정 법령
    login(client)
    html = client.get("/cases/?view=period").get_data(as_text=True)
    assert "하반기" in html or "상반기" in html
    assert "#이탈" in client.get("/cases/?view=keyword").get_data(as_text=True)


def test_dashboard_checklist_toggle(app, client):
    login(client)
    with app.app_context():
        emp = db.session.get(Employee, 2)
        item = next(i for i in emp.checklist_items if i.stage_id == emp.current_stage_id and i.status != "done")
        iid = item.id
    r = client.patch(f"/lifecycle/api/checklist/{iid}/status", json={"status": "done"})
    assert r.get_json()["ok"]
    with app.app_context():
        assert db.session.get(ChecklistItem, iid).status == "done"


def test_inbox_docs_panel_and_memos(app, client):
    login(client, "admin", "manager1")
    html = client.get("/reloc/").get_data(as_text=True)
    assert 'class="sum-cards"' in html and 'id="relocPanel"' in html  # 기본 화면 = 기한 대시보드
    assert 'id="docsPanel"' in html and 'id="memoPanel"' in html  # 떠 있는 버튼·패널
    panel = client.get("/admin/panel/docs").get_data(as_text=True)
    assert "해야 할 업무" in panel and "진행 중인 업무" in panel and "오늘 끝낸 업무" in panel
    assert "출입국관리법 제25조" in panel  # 바뀐 법령은 접힌 영역에
    assert client.get("/admin/panel/docs?emp=1").status_code == 200
    assert 'class="wk-item' in panel and "D-" in panel and 'class="wk-docs"' in panel  # D-day·필요 서류
    # 체크하면 오늘 끝낸 업무로 이동
    import re
    url = re.search(r'class="wk-item " data-url="([^"]+)"', panel).group(1)
    client.post(url, data={"status": "done"}, headers={"X-Requested-With": "fetch"})
    after = client.get("/admin/panel/docs").get_data(as_text=True)
    assert after.count('wk-item is-done') == panel.count('wk-item is-done') + 1
    # 메모
    r = client.post("/admin/api/memos", json={"content": "외국인등록증 사본 받기", "employee_id": 1}).get_json()
    mid = r["memo"]["id"]
    assert r["memo"]["employee"]
    assert client.post("/admin/api/memos", json={"content": "  "}).status_code == 400
    assert client.patch(f"/admin/api/memos/{mid}", json={"pinned": True, "content": "수정된 메모"}).get_json()["memo"]["pinned"]
    rows = client.get("/admin/api/memos?filter=emp&emp=1").get_json()
    assert rows and rows[0]["content"] == "수정된 메모"
    assert client.get("/admin/api/memos?filter=pinned").get_json()
    client.get("/logout")
    login(client, "admin", "manager2")
    assert client.patch(f"/admin/api/memos/{mid}", json={"done": True}).status_code == 403  # 다른 사람 메모 불가
    assert client.get("/admin/api/memos").get_json() == []
    client.get("/logout")
    login(client, "admin", "manager1")
    assert client.delete(f"/admin/api/memos/{mid}").get_json()["ok"]


def test_clients_notes_costs_and_contacts(app, client):
    from app.models import Client, ClientNote

    login(client)
    with app.app_context():
        c = Client.query.filter_by(name="한빛정밀").first()
        assert c and c.active_employees and c.alert_level == "critical" and c.cost_total > 0
        cid, emp = c.id, c.active_employees[0]
        emp_id, emp_name = emp.id, emp.name_ko
        assert Employee.query.filter(Employee.client_id.is_(None)).count() == 0
    for url in ["/clients/", f"/clients/{cid}", f"/clients/{cid}?kind=housing", f"/clients/{cid}/edit", "/clients/new",
                f"/reloc/?client={cid}", f"/reloc/client/{cid}", f"/admin/employees?client={cid}",
                f"/admin/inquiries?emp={emp_id}"]:
        assert client.get(url).status_code == 200, url
    board = client.get("/reloc/?scope=all").get_data(as_text=True)
    assert "한빛정밀" in board
    # 항목 추가 → 비용 표시 → 내용·비용 수정
    r = client.post(f"/clients/{cid}/notes", data={"kind": "housing", "importance": "high", "title": "숙소 도배",
                                                   "content": "3호실", "cost": "1,234,000"}, follow_redirects=True)
    assert "1,234,000원" in r.get_data(as_text=True)
    with app.app_context():
        n = ClientNote.query.filter_by(title="숙소 도배").first()
        nid = n.id
    client.post(f"/clients/notes/{nid}/edit", data={"kind": "consider", "importance": "critical", "title": "숙소 도배·장판",
                                                    "content": "3호실, 4호실", "cost": "2000000", "cost_paid": "1"})
    with app.app_context():
        n = db.session.get(ClientNote, nid)
        assert (n.title, n.kind, n.importance, n.cost, n.cost_paid, n.content) == (
            "숙소 도배·장판", "consider", "critical", 2_000_000, True, "3호실, 4호실")
    client.post(f"/clients/notes/{nid}/toggle")
    with app.app_context():
        assert db.session.get(ClientNote, nid).status == "done"
    client.post(f"/clients/notes/{nid}/delete")
    with app.app_context():
        assert db.session.get(ClientNote, nid) is None
    # 새 고객사 + 직원 연결·해제
    r = client.post("/clients/new", data={"name": "테스트상사", "contract_end": "2020-01-01"}, follow_redirects=True)
    assert "테스트상사" in r.get_data(as_text=True)
    with app.app_context():
        new_id = Client.query.filter_by(name="테스트상사").first().id
    client.post(f"/clients/{new_id}/employees", data={"employee_ids": [str(emp_id)]})
    with app.app_context():
        assert db.session.get(Employee, emp_id).client_id == new_id
        assert db.session.get(Client, new_id).alert_level == "critical"  # 계약 만료 지남
    client.post(f"/clients/{new_id}/employees/{emp_id}/remove")
    with app.app_context():
        assert db.session.get(Employee, emp_id).client_id is None
    # 계약서 업로드·다운로드
    r = client.post(f"/clients/{cid}/contract", data={"file": (io.BytesIO(b"%PDF-1.4 test"), "계약서.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 302
    assert client.get(f"/clients/{cid}/contract").data.startswith(b"%PDF")
    # 메신저 채팅 링크
    with app.app_context():
        e = db.session.get(Employee, emp_id)
        e.phone, e.chat_type, e.chat_id = "010-1234-5678", "whatsapp", None
        assert e.chat_link == "https://wa.me/821012345678"
        e.chat_type, e.chat_id = "kakao", "https://open.kakao.com/o/abc"
        assert e.chat_link == "https://open.kakao.com/o/abc"
        e.chat_type = None
        assert e.chat_link is None and e.tel_link == "tel:01012345678"
    # 직원 수정 화면에서 고객사·메신저 저장
    r = client.get(f"/admin/employees/{emp_id}/edit")
    assert "채팅 메신저" in r.get_data(as_text=True) and "고객사" in r.get_data(as_text=True)
    assert client.get("/admin/employees/export").get_data(as_text=True).splitlines()[0].endswith("고객사,근무국가")


def test_healthz(client):
    data = client.get("/healthz").get_json()
    assert data["db"] == "sqlite" and data["db_ok"] is True and data["files"] == "local"
    assert data["date"] == date.today().isoformat()


def test_inbound_outbound_split(app, client):
    from app.models import Client, LifecycleStage

    login(client)
    # 기본은 Inbound: 해외 파견 직원은 보이지 않는다
    html = client.get("/admin/employees").get_data(as_text=True)
    assert "응우옌" in html or "Nguyen" in html
    assert "OUT001" not in html
    assert "OUT001" not in client.get("/reloc/?scope=all").get_data(as_text=True)
    # Outbound 로 전환
    assert client.get("/direction/outbound", headers={"Referer": "/admin/employees"}).status_code == 302
    html = client.get("/admin/employees").get_data(as_text=True)
    assert "OUT001" in html and "OUT007" in html and "EMP001" not in html
    assert "table-country-row" in html and "베트남" in html  # 파견 국가 → 고객사 묶음
    assert "OUT001" not in client.get("/reloc/?scope=all").get_data(as_text=True)  # 릴로케이션은 인바운드만
    for url in ["/admin/employees?country=미국", "/lifecycle/board", "/lifecycle/stages", "/lifecycle/templates",
                "/clients/", "/admin/inquiries", "/admin/logs",
                "/admin/employees/export", "/admin/employees/new"]:
        assert client.get(url).status_code == 200, url
    assert "박지훈" in client.get("/admin/employees?country=미국").get_data(as_text=True)
    assert "김민준" not in client.get("/admin/employees?country=미국").get_data(as_text=True)
    stages = client.get("/lifecycle/stages").get_data(as_text=True)
    assert "귀임 준비" in stages and "RECRUIT" not in stages
    with app.app_context():
        cid = Client.query.filter_by(name="한빛정밀").first().id
    detail = client.get(f"/clients/{cid}").get_data(as_text=True)
    assert "김민준" in detail and "파견 국가" in detail
    # 국가 없이 등록하면 거절, 국가가 있으면 Outbound 첫 단계로 등록
    base = {"emp_no": "", "name_ko": "파견테스트", "name_en": "Out Test", "nationality": "대한민국", "visa_type": "L-1A",
            "hire_date": (date.today() - timedelta(days=100)).isoformat(),
            "entry_date": (date.today() + timedelta(days=60)).isoformat(),
            "visa_expiry": (date.today() + timedelta(days=700)).isoformat(), "language": "ko", "department": "연구소"}
    assert client.post("/admin/employees/new", data=base).status_code == 200
    assert client.post("/admin/employees/new", data={**base, "country": "캐나다"}).status_code == 302
    with app.app_context():
        e = Employee.query.filter_by(name_ko="파견테스트").execution_options(all_directions=True).one()
        # 테스트 클라이언트가 남긴 요청 컨텍스트가 있어도 전체 방향에서 확인
        st = LifecycleStage.query.filter_by(id=e.current_stage_id).execution_options(all_directions=True).one()
        assert e.direction == "outbound" and e.country == "캐나다" and st.code == "OUT_PREP"
        assert ChecklistItem.query.filter_by(employee_id=e.id).execution_options(all_directions=True).count()
    assert "캐나다" in client.get("/admin/employees/export").get_data(as_text=True)
    # 다시 Inbound: 파견 직원은 사라지고 기존 화면 그대로
    client.get("/direction/inbound")
    client.get("/admin/employees")  # 등록 알림(flash) 소비
    html = client.get("/admin/employees").get_data(as_text=True)
    assert "파견테스트" not in html and "OUT001" not in html
    assert "OUT_PREP" not in client.get("/lifecycle/stages").get_data(as_text=True)
    with app.app_context():
        assert LifecycleStage.query.filter_by(direction="outbound").execution_options(all_directions=True).count() == 6


# ===================================================================== 릴로케이션 피벗 (① 기한 · ② 안내 묶음 · ③ 기록 카드)
def test_reloc_rules_are_deterministic():
    from types import SimpleNamespace

    from app.reloc.rules import RULES_BY_CODE, add_months, status_color

    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)  # 말일 보정
    assert add_months(date(2026, 3, 15), -4) == date(2025, 11, 15)
    emp = SimpleNamespace(client=SimpleNamespace(visa_notice_days=60))
    r = RULES_BY_CODE
    assert r["ARC_REGISTER"].calc(date(2026, 1, 1), emp) == date(2026, 4, 1)  # 입국 + 90일
    assert r["ADDRESS_REPORT"].calc(date(2026, 1, 1), emp) == date(2026, 1, 16)  # 이사 + 15일
    assert r["VISA_APPLY"].calc(date(2026, 1, 10), emp) == date(2026, 4, 10)  # 인정서 3개월
    assert r["STAY_EXTEND"].calc(date(2026, 6, 30), emp) == date(2026, 5, 28)  # 만료 33일 전
    assert r["STAY_EXTEND"].opens(date(2026, 6, 30)) == date(2026, 2, 28)  # 4개월 전부터 신청
    assert r["CLIENT_VISA_NOTICE"].calc(date(2026, 6, 30), emp) == date(2026, 5, 1)
    assert [status_color(d) for d in (-1, 0, 7, 8, 30, 31)] == ["late", "red", "red", "orange", "orange", "green"]
    assert status_color(-5, done=True) == "gray"


def test_reloc_dashboard_confirm_done_and_advance(app, client):
    from app.models import DeadlineCheck, Notification
    from app.reloc import engine

    login(client)
    html = client.get("/reloc/?scope=all").get_data(as_text=True)
    assert "오늘 처리할 기한" in html and "sum-card" in html and "phasebar" in html
    with app.app_context():
        emp = Employee.query.filter_by(emp_no="EMP002").first()
        assert emp.reloc_phase == "ARRIVAL"
        eid = emp.id
        assert Notification.query.filter_by(kind="deadline").count() > 0  # 120·60·30·7일 전 알림
        n = Notification.query.count()
    client.get("/reloc/")
    with app.app_context():
        assert Notification.query.count() == n  # 같은 알림은 한 번만
    h = {"X-Requested-With": "fetch"}
    panel = client.post(f"/reloc/emp/{eid}/deadline/ARC_REGISTER", data={"status": "confirmed"}, headers=h).get_data(as_text=True)
    assert "날짜와 근거를 확인했습니다" in panel and "출입국관리법 제31조" in panel
    panel = client.post(f"/reloc/emp/{eid}/deadline/ARC_REGISTER", data={"status": "done"}, headers=h).get_data(as_text=True)
    assert "단계를 열었습니다" in panel
    with app.app_context():
        emp = db.session.get(Employee, eid)
        assert emp.reloc_phase == "SETTLE"  # 현재 단계 일을 모두 마치면 다음 단계
        chk = DeadlineCheck.query.filter_by(employee_id=eid, rule_code="ARC_REGISTER").first()
        assert chk.status == "done" and chk.confirmed_by and chk.done_by
    # 기준일 변경 → 기한 재계산 (새 기한은 다시 초안)
    client.post(f"/reloc/emp/{eid}/dates", data={"entry_date": (date.today() - timedelta(days=10)).isoformat()}, headers=h)
    with app.app_context():
        emp = db.session.get(Employee, eid)
        d = next(x for x in engine.deadlines_for(emp) if x.code == "ARC_REGISTER")
        assert d.due == date.today() + timedelta(days=80) and d.status == "draft"
    assert client.post(f"/reloc/emp/{eid}/deadline/NOPE", data={"status": "done"}).status_code == 404


def test_reloc_package_send_and_doc_review(app, client):
    from app.models import PackageSend, PersonNote

    login(client)
    with app.app_context():
        emp = Employee.query.filter_by(emp_no="EMP004").first()  # 영어 메일 선호
        eid = emp.id
    html = client.get(f"/reloc/package/{eid}?t=ARC").get_data(as_text=True)
    assert "HiKorea" in html and "Original passport" in html  # 언어 선호 → 영어 안내
    assert "출입국" in html or "Immigration" in html
    html = client.get(f"/reloc/package/{eid}?t=HOSPITAL&lang=ko").get_data(as_text=True)
    assert "119" in html and "1345" in html
    # 확인 체크 없으면 기록하지 않음
    client.post(f"/reloc/package/{eid}/send", data={"template": "ARC", "body": "x", "docs": ["여권"]})
    with app.app_context():
        assert PackageSend.query.count() == 0
    r = client.post(f"/reloc/package/{eid}/send", data={"template": "ARC", "lang": "en", "recipient": "a@example.com",
                                                        "body": "hello", "docs": ["Passport", "Photo"], "confirm": "1"})
    assert r.status_code == 302
    with app.app_context():
        sid = PackageSend.query.first().id
    client.post(f"/reloc/sends/{sid}/doc/0", data={"status": "rework", "reason": ""})  # 사유 없으면 거절
    with app.app_context():
        assert db.session.get(PackageSend, sid).doc_counts["pending"] == 2
    client.post(f"/reloc/sends/{sid}/doc/0", data={"status": "rework", "reason": "영문 이름 철자 다름", "checks": ["이름 표기"]})
    client.post(f"/reloc/sends/{sid}/doc/1", data={"status": "ok"})
    with app.app_context():
        s = db.session.get(PackageSend, sid)
        assert s.doc_counts == {"pending": 0, "ok": 1, "rework": 1} and s.status == "sent"
        assert PersonNote.query.filter(PersonNote.content.like("서류 보완 요청%")).count() == 1
    client.post(f"/reloc/sends/{sid}/doc/0", data={"status": "ok"})
    with app.app_context():
        assert db.session.get(PackageSend, sid).status == "closed"


def test_reloc_record_classify_and_preferences(app, client):
    from app.models import PersonNote
    from app.reloc.records import classify_rule, detect_preferences

    text = "오늘 통화함. 오전에는 통화가 어렵고 영어 메일이 편하다고 함. 배우자 비자도 같이 알아봐 달라고 요청. 다음 주까지 재직증명서 보내기."
    rows = classify_rule(text)
    assert [r["note_type"] for r in rows] == ["history", "caution", "request", "next"]
    assert rows[2]["requester"] == "family" and rows[3]["due_date"] == date.today() + timedelta(days=7)
    assert detect_preferences(text) == {"language": "en", "contact_channel": "email"}
    login(client)
    with app.app_context():
        emp = Employee.query.filter_by(emp_no="EMP006").first()
        eid = emp.id
        assert emp.language == "ko"
    html = client.post(f"/reloc/person/{eid}/classify", data={"text": text}).get_data(as_text=True)
    assert "분류 초안 4건" in html and "규칙(키워드) 분류" in html
    data = {"step": "save", "count": "2", "method": "rule", "keep_0": "1", "type_0": "caution", "content_0": "영어 메일 선호",
            "req_0": "self", "type_1": "history", "content_1": "저장 안 함", "apply_language": "en", "apply_channel": "email"}
    client.post(f"/reloc/person/{eid}/classify", data=data)
    with app.app_context():
        emp = db.session.get(Employee, eid)
        assert emp.language == "en" and emp.contact_channel == "email"  # ③ → ② 자동 반영
        assert PersonNote.query.filter_by(employee_id=eid, content="영어 메일 선호").count() == 1
        assert PersonNote.query.filter_by(employee_id=eid, content="저장 안 함").count() == 0
    assert "영어 메일 선호" in client.get(f"/reloc/panel/{eid}").get_data(as_text=True)  # 패널 맨 위 고정
    assert "English" in client.get(f"/reloc/package/{eid}?t=ADDRESS").get_data(as_text=True)
    assert "영어 메일 선호" in client.get(f"/reloc/handover/{eid}").get_data(as_text=True)


def test_reloc_excel_roundtrip(app, client):
    from openpyxl import load_workbook

    login(client)
    data = client.get("/reloc/export.xlsx").data
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["기준일", "기한", "기록 카드"]
    ws = wb.active
    no = ws.cell(row=2, column=1).value
    ws.cell(row=2, column=16).value = "2031-01-31"  # 여권 만료일
    ws.append(["EMP999"])  # 없는 사번
    ws.append([no])  # 중복
    ws.cell(row=3, column=10).value = "날짜아님"
    buf = io.BytesIO()
    wb.save(buf)
    html = client.post("/reloc/import", data={"file": (io.BytesIO(buf.getvalue()), "t.xlsx")},
                       content_type="multipart/form-data").get_data(as_text=True)
    assert "등록되지 않은 사번" in html and "중복" in html and "날짜 형식 오류" in html
    m = re.search(r'name="payload" value="([^"]*)"', html)
    import html as h

    client.post("/reloc/import", data={"step": "apply", "payload": h.unescape(m.group(1))})
    with app.app_context():
        assert Employee.query.filter_by(emp_no=no).first().passport_expiry == date(2031, 1, 31)
    r = client.post("/reloc/import", data={"file": (io.BytesIO(b"a,b\n1,2"), "x.csv")}, content_type="multipart/form-data")
    assert "사번" in r.get_data(as_text=True)


def test_reloc_excel_import_new_people(app, client):
    import html as h

    from openpyxl import Workbook

    from app.models import Client

    login(client)
    wb = Workbook()
    ws = wb.active
    ws.append(["사번", "이름", "고객사", "영문 이름", "국적", "비자", "입사일", "입국 예정일", "체류 만료일"])
    ws.append(["", "새사람", "새고객사", "New Person", "베트남", "E-7", "2026-12-01", "2027-01-05", "2029-12-31"])
    ws.append(["", "누락", "새고객사", "", "", "", "", "", ""])
    buf = io.BytesIO()
    wb.save(buf)
    html = client.post("/reloc/import", data={"file": (io.BytesIO(buf.getvalue()), "n.xlsx")},
                       content_type="multipart/form-data").get_data(as_text=True)
    assert "신규 등록" in html and "새 고객사" in html and "신규 등록에 국적 필요" in html
    m = re.search(r'name="payload" value="([^"]*)"', html)
    r = client.post("/reloc/import", data={"step": "apply", "payload": h.unescape(m.group(1))}, follow_redirects=True)
    assert "신규 임직원 1명" in r.get_data(as_text=True)
    with app.app_context():
        e = Employee.query.filter_by(name_ko="새사람").one()
        assert e.client.name == "새고객사" and e.planned_entry_date == date(2027, 1, 5)
        assert Client.query.filter_by(name="새고객사").count() == 1
        assert User.query.filter_by(employee_id=e.id).count() == 1


def test_reloc_client_card_feeds_deadlines(app, client):
    from app.models import Client
    from app.reloc import engine

    login(client)
    with app.app_context():
        c = Client.query.filter_by(name="대성로지스").first()
        cid = c.id
        emp = c.employees[0]
        eid = emp.id
        assert not any(d.code == "CLIENT_VISA_NOTICE" for d in engine.deadlines_for(emp))
    client.post(f"/reloc/client/{cid}", data={"visa_notice_days": "45", "housing_limit": "450000", "cost_policy": "실비"})
    with app.app_context():
        emp = db.session.get(Employee, eid)
        d = next(d for d in engine.deadlines_for(emp) if d.code == "CLIENT_VISA_NOTICE")
        assert d.due == emp.visa_expiry - timedelta(days=45)
    assert "450,000원" in client.get(f"/reloc/package/{eid}?t=HOUSING&lang=ko").get_data(as_text=True)


def test_demo_dates_one_overdue_rest_about_a_week(app):
    from app.models import Employee
    from app.reloc import engine
    from app.reloc.seed import rebalance_demo_dates

    with app.app_context():
        assert rebalance_demo_dates() is False  # 시작할 때 이미 한 번 적용됨
        open_ = [d for e in Employee.query.filter_by(direction="inbound", is_active=True).all()
                 for d in engine.deadlines_for(e) if not d.missing and not d.done and d.days_left <= 30]
        assert sum(d.days_left < 0 for d in open_) == 1
        assert all(d.days_left >= 5 for d in open_ if d.days_left >= 0)


def test_housing_requirements_board(app, client):
    from app.models import Employee, HousingPreset, HousingReq

    login(client, "admin", "manager1")
    with app.app_context():
        emp = Employee.query.filter_by(emp_no="EMP001").first()
        eid = emp.id
        assert HousingPreset.query.count() > 10  # 기본 항목이 들어가 있음
    html = client.get(f"/reloc/package/{eid}?t=HOUSING").get_data(as_text=True)
    assert 'id="housing"' in html and "자주 쓰는 항목 편집" in html and "세탁기" in html
    # 자주 쓰는 항목 여러 개 + 직접 입력
    client.post(f"/reloc/person/{eid}/housing", data={"preset": ["세탁기", "침대"], "must": "1"})
    client.post(f"/reloc/person/{eid}/housing", data={"content": "욕조 있는 집", "category": "other", "must": "0", "cost": "1,000,000"})
    client.post(f"/reloc/person/{eid}/housing", data={"preset": ["세탁기"]})  # 중복은 무시
    with app.app_context():
        reqs = HousingReq.query.filter_by(employee_id=eid).order_by(HousingReq.id).all()
        assert [r.content for r in reqs] == ["세탁기", "침대", "욕조 있는 집"]
        assert reqs[0].category == "appliance" and reqs[2].cost == 1000000 and not reqs[2].must
        rid = reqs[1].id
    r = client.post(f"/reloc/housing/{rid}", data={"status": "no", "memo": "침대 대신 매트리스 지원"},
                    headers={"X-Requested-With": "fetch"}).get_json()
    assert r["status"] == "no" and r["summary"]["no"] == 1 and r["summary"]["must_open"] == 2
    client.post(f"/reloc/housing/{rid}", data={"content": "퀸 침대"}, headers={"X-Requested-With": "fetch"})
    # 안내문 본문에 확인 결과가 들어간다 + 패널·사람 카드 요약
    html = client.get(f"/reloc/package/{eid}?t=HOUSING&lang=ko").get_data(as_text=True)
    assert "요청하신 집 요구사항 확인 결과" in html and "✕ 퀸 침대" in html
    assert "필수 미충족 2" in client.get(f"/reloc/panel/{eid}").get_data(as_text=True)
    assert "집·인테리어 요구사항" in client.get(f"/reloc/person/{eid}").get_data(as_text=True)
    assert client.post(f"/reloc/housing/{rid}", data={"delete": "1"}, headers={"X-Requested-With": "fetch"}).get_json()["deleted"]
    # 담당자가 자주 쓰는 항목을 관리
    client.post("/reloc/housing/presets", data={"action": "add", "category": "appliance", "content": "식기세척기\n건조기"})
    with app.app_context():
        p = HousingPreset.query.filter_by(content="식기세척기").first()
        assert p and HousingPreset.query.filter_by(content="건조기").count() == 1
        pid = p.id
    client.post("/reloc/housing/presets", data={"action": "save", "id": pid, "content": "식기세척기(빌트인)", "category": "appliance"})
    client.post("/reloc/housing/presets", data={"action": "toggle", "id": pid})
    assert "식기세척기(빌트인)" not in client.get(f"/reloc/package/{eid}?t=HOUSING").get_data(as_text=True).split('class="hb-presets"')[1]
    client.post("/reloc/housing/presets", data={"action": "delete", "id": pid})
    with app.app_context():
        assert HousingPreset.query.get(pid) is None


def test_first_person_on_housing_page_has_requirements(app, client):
    from app.models import Employee

    login(client, "admin", "manager1")
    with app.app_context():
        first = Employee.query.filter_by(is_active=True, direction="inbound").order_by(Employee.name_ko).first()
        assert first.housing_reqs, "집 계약 화면 첫 번째 사람에게 요구사항 예시가 있어야 함"
        fid = first.id
    html = client.get(f"/reloc/package/{fid}?t=HOUSING").get_data(as_text=True)
    assert html.count('class="hr-row') >= 5


def test_dashboard_bands_phase_filter_and_grouped_people(app, client):
    login(client, "admin", "manager1")
    html = client.get("/reloc/?scope=all").get_data(as_text=True)
    assert 'class="band-h band-late"' in html and 'id="boardSearch"' in html and 'class="ph-chips"' in html
    assert html.index("band-h band-late") < html.index("band-h band-soon")  # 급한 묶음이 위
    only = client.get("/reloc/?scope=all&ph=EXIT").get_data(as_text=True)
    assert only.count('data-open-emp=') < html.count('data-open-emp=')
    cards = client.get("/reloc/cards").get_data(as_text=True)
    assert 'class="cgroup"' in cards and "data-filter-target" in cards
    pk = client.get("/reloc/packages").get_data(as_text=True)
    assert "<optgroup" in pk


def test_emp012_has_prayer_room_done(app):
    from app.models import Employee, HousingReq

    with app.app_context():
        e = Employee.query.filter_by(emp_no="EMP012").first()
        r = HousingReq.query.filter_by(employee_id=e.id, content="기도실").first()
        assert r and r.status == "ok" and r.must and r.checked_at

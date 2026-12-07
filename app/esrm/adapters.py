"""ESRM 연동 어댑터.

- ESRMAdapter      : 인터페이스(추상 클래스)
- MockESRMAdapter  : 실제 ESRM 대신 가짜 응답 (instance/esrm_mock.json 에 상태 저장)
- RealESRMAdapter  : 실제 ESRM REST API 호출 (ESRM_BASE_URL, ESRM_API_KEY 필요)

get_adapter() 가 config 값을 보고 자동으로 고른다.
실제 API 의 엔드포인트 경로·필드명이 다르면 RealESRMAdapter 의 ENDPOINTS 와 _map_* 만 고치면 된다.
"""
import json
import random
import threading
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path

import requests
from flask import current_app


class ESRMError(Exception):
    pass


class ESRMAdapter(ABC):
    name = "base"

    @abstractmethod
    def get_employee(self, esrm_id: str) -> dict: ...

    @abstractmethod
    def create_employee(self, data: dict) -> str: ...

    @abstractmethod
    def update_employee(self, esrm_id: str, data: dict) -> bool: ...

    @abstractmethod
    def push_checklist_status(self, item: dict) -> bool: ...

    @abstractmethod
    def push_task_result(self, task: dict) -> bool: ...

    @abstractmethod
    def fetch_changes(self, since: datetime, known_ids=None) -> list: ...

    @abstractmethod
    def health_check(self) -> bool: ...


class MockESRMAdapter(ESRMAdapter):
    """가짜 ESRM. ESRM_MOCK_FAIL_RATE 비율로 일부러 실패해 오류 처리를 시험할 수 있다."""

    name = "mock"
    _lock = threading.Lock()

    def __init__(self, store_path: Path, fail_rate: float = 0.1):
        self.store_path = Path(store_path)
        self.fail_rate = fail_rate

    def _load(self):
        if self.store_path.exists():
            try:
                return json.loads(self.store_path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        return {"employees": {}, "checklist": {}, "tasks": {}}

    def _save(self, data):
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.store_path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    def _maybe_fail(self):
        if random.random() < self.fail_rate:
            raise ESRMError(random.choice([
                "ESRM 응답 시간 초과 (Mock)", "ESRM 503 Service Unavailable (Mock)", "ESRM 인증 토큰 만료 (Mock)",
            ]))

    def get_employee(self, esrm_id):
        self._maybe_fail()
        with self._lock:
            return self._load()["employees"].get(esrm_id, {})

    def create_employee(self, data):
        self._maybe_fail()
        esrm_id = "ESRM-" + uuid.uuid4().hex[:8].upper()
        with self._lock:
            store = self._load()
            store["employees"][esrm_id] = {**data, "updated_at": datetime.now().isoformat()}
            self._save(store)
        return esrm_id

    def update_employee(self, esrm_id, data):
        self._maybe_fail()
        with self._lock:
            store = self._load()
            store["employees"].setdefault(esrm_id, {}).update({**data, "updated_at": datetime.now().isoformat()})
            self._save(store)
        return True

    def push_checklist_status(self, item):
        self._maybe_fail()
        with self._lock:
            store = self._load()
            store["checklist"][str(item["id"])] = item
            self._save(store)
        return True

    def push_task_result(self, task):
        self._maybe_fail()
        with self._lock:
            store = self._load()
            store["tasks"][str(task["id"])] = task
            self._save(store)
        return True

    def fetch_changes(self, since, known_ids=None):
        """ESRM 쪽에서 담당자가 연락처·체류지를 바꾼 것처럼 가짜 변경을 0~2건 돌려준다."""
        self._maybe_fail()
        known_ids = [k for k in (known_ids or []) if k]
        if not known_ids or random.random() < 0.4:
            return []
        changes = []
        for esrm_id in random.sample(known_ids, k=min(len(known_ids), random.randint(1, 2))):
            field, value = random.choice([
                ("phone", f"010-{random.randint(1000, 9999)}-{random.randint(1000, 9999)}"),
                ("address", random.choice(["경기도 안산시 단원구 원곡동", "경기도 화성시 향남읍", "충남 아산시 둔포면",
                                           "서울특별시 구로구 가리봉동", "경기도 평택시 포승읍"])),
                ("email", f"user{random.randint(10, 99)}@example.com"),
            ])
            changes.append({
                "entity": "employee", "esrm_id": esrm_id, "fields": {field: value},
                "updated_at": (datetime.now() - timedelta(seconds=random.randint(0, 60))).isoformat(),
            })
        return changes

    def health_check(self):
        return True


class RealESRMAdapter(ESRMAdapter):
    """실제 ESRM REST API. 명세가 확정되면 ENDPOINTS 와 매핑 함수만 맞춘다."""

    name = "real"
    ENDPOINTS = {
        "employee": "/api/v1/employees",
        "employee_one": "/api/v1/employees/{esrm_id}",
        "checklist": "/api/v1/checklists/status",
        "task": "/api/v1/tasks/result",
        "changes": "/api/v1/changes",
        "health": "/api/v1/health",
    }

    def __init__(self, base_url, api_key, timeout=10):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})

    def _call(self, method, key, payload=None, params=None, **fmt):
        url = self.base_url + self.ENDPOINTS[key].format(**fmt)
        try:
            resp = self.session.request(method, url, json=payload, params=params, timeout=self.timeout)
        except requests.RequestException as e:
            raise ESRMError(f"ESRM 연결 실패: {e}") from e
        if resp.status_code >= 400:
            raise ESRMError(f"ESRM {resp.status_code}: {resp.text[:200]}")
        return resp.json() if resp.content else {}

    def get_employee(self, esrm_id):
        return self._call("GET", "employee_one", esrm_id=esrm_id)

    def create_employee(self, data):
        return self._call("POST", "employee", data).get("id", "")

    def update_employee(self, esrm_id, data):
        self._call("PUT", "employee_one", data, esrm_id=esrm_id)
        return True

    def push_checklist_status(self, item):
        self._call("POST", "checklist", item)
        return True

    def push_task_result(self, task):
        self._call("POST", "task", task)
        return True

    def fetch_changes(self, since, known_ids=None):
        return self._call("GET", "changes", params={"since": since.isoformat()}).get("items", [])

    def health_check(self):
        try:
            self._call("GET", "health")
            return True
        except ESRMError:
            return False


def get_adapter() -> ESRMAdapter:
    cfg = current_app.config
    if cfg.get("ESRM_MODE") == "real" and cfg.get("ESRM_BASE_URL") and cfg.get("ESRM_API_KEY"):
        return RealESRMAdapter(cfg["ESRM_BASE_URL"], cfg["ESRM_API_KEY"], cfg.get("ESRM_TIMEOUT", 10))
    return MockESRMAdapter(Path(current_app.instance_path) / "esrm_mock.json", cfg.get("ESRM_MOCK_FAIL_RATE", 0.1))

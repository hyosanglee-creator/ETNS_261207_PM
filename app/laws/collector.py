"""법령 자동 수집기 자리.

국가법령정보센터 Open API(https://open.law.go.kr) 인증값(OC)을 config.LAW_API_OC 에 넣으면
KoreaLawOpenAPICollector 가 선택된다. 실제 응답 파싱(fetch_updates)은 API 명세에 맞춰 구현해야 한다.
"""
from abc import ABC, abstractmethod
from datetime import date

import requests
from flask import current_app


class LawCollector(ABC):
    name = "base"

    @abstractmethod
    def fetch_updates(self, laws) -> list:
        """[{external_id, amended_on(date), summary(optional), source_url(optional)}] 형태로 반환."""


class MockLawCollector(LawCollector):
    """키가 없을 때: 아무 변경도 돌려주지 않는다 (화면 흐름 확인용)."""

    name = "mock"

    def fetch_updates(self, laws):
        return []


class KoreaLawOpenAPICollector(LawCollector):
    name = "law.go.kr"
    SEARCH_URL = "https://www.law.go.kr/DRF/lawSearch.do"

    def __init__(self, oc):
        self.oc = oc

    def fetch_updates(self, laws):
        """법령명으로 검색해 공포·시행일이 바뀐 법령을 찾는다.

        TODO: 실제 운영 시 응답 필드(공포일자, 시행일자, 법령ID)를 확인해 매핑하고,
        조문 단위 비교가 필요하면 lawService.do 로 조문을 받아 요약과 비교한다.
        """
        updates = []
        for name in sorted({l.name for l in laws}):
            try:
                resp = requests.get(self.SEARCH_URL, params={"OC": self.oc, "target": "law", "type": "JSON",
                                                             "query": name}, timeout=10)
                resp.raise_for_status()
                data = resp.json()
            except (requests.RequestException, ValueError) as e:
                current_app.logger.warning("법령 수집 실패(%s): %s", name, e)
                continue
            items = (data.get("LawSearch") or {}).get("law") or []
            if isinstance(items, dict):
                items = [items]
            for it in items:
                if it.get("법령명한글") != name:
                    continue
                raw = str(it.get("시행일자") or "")
                if len(raw) == 8:
                    enforced = date(int(raw[:4]), int(raw[4:6]), int(raw[6:]))
                    for l in laws:
                        if l.name == name and (l.amended_on or l.enforced_on or date.min) < enforced <= date.today():
                            updates.append({"law_id": l.id, "amended_on": enforced})
        return updates


def get_collector() -> LawCollector:
    oc = current_app.config.get("LAW_API_OC")
    return KoreaLawOpenAPICollector(oc) if oc else MockLawCollector()

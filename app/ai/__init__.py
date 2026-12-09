"""(선택) AI 요약·추천 어댑터.

AI_API_KEY 가 설정되어 있고 `pip install anthropic` 이 되어 있을 때만 ClaudeAdvisor 가 동작한다.
그 외에는 NullAdvisor 가 사용되어 화면에 AI 영역이 나타나지 않는다.
"""
from abc import ABC, abstractmethod

from flask import current_app


class AIAdvisor(ABC):
    enabled = False

    @abstractmethod
    def summarize(self, text: str) -> str: ...

    @abstractmethod
    def recommend_path(self, situation, playbook, cases, laws) -> str: ...

    def classify_notes(self, text: str) -> list:
        return []


class NullAdvisor(AIAdvisor):
    enabled = False

    def summarize(self, text):
        return ""

    def recommend_path(self, situation, playbook, cases, laws):
        return ""


NOTE_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "note_type": {"type": "string", "enum": ["caution", "request", "history", "next"]},
                    "content": {"type": "string"},
                    "requester": {"type": "string", "enum": ["self", "family", "client_hr", "manager"]},
                    "due_hint": {"type": "string"},
                },
                "required": ["note_type", "content", "requester", "due_hint"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


class ClaudeAdvisor(AIAdvisor):
    enabled = True

    def __init__(self, api_key, model):
        import anthropic  # 선택 의존성: 키를 넣을 때만 설치

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def _ask(self, system, prompt):
        import anthropic

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": prompt}],
            )
        except anthropic.APIStatusError as e:
            current_app.logger.warning("AI API 오류(%s): %s", e.status_code, e.message)
            return ""
        except anthropic.APIConnectionError:
            current_app.logger.warning("AI API 연결 실패")
            return ""
        if response.stop_reason == "refusal":
            return ""
        return "".join(b.text for b in response.content if b.type == "text")

    def classify_notes(self, text):
        """기록 붙여넣기 → 유의사항·요구사항·처리 기록·다음 할 일 (구조화 출력). 실패하면 [] → 규칙 분류로 대체"""
        import json

        import anthropic

        system = (
            "당신은 외국인 임직원 릴로케이션 담당자의 기록 정리를 돕습니다. 붙여 넣은 통화·메일 메모를 한 가지 사실씩 나눠 분류하세요.\n"
            "- caution(유의사항): 앞으로 응대할 때 늘 조심할 점. 연락 방법·시간·언어 선호, 건강·종교·식단, 민감한 사정\n"
            "- request(요구사항): 본인·가족·고객사가 해 달라고 한 것\n"
            "- history(처리 기록): 이미 한 일, 있었던 일\n"
            "- next(다음 할 일): 담당자가 앞으로 해야 할 일\n"
            "requester 는 말한 사람(self 본인, family 가족, client_hr 고객사 인사 담당, manager 담당자 본인 메모)입니다. "
            "due_hint 에는 원문에 날짜 표현이 있으면 그대로(예: '12월 20일', '다음 주'), 없으면 빈 문자열을 넣으세요. "
            "content 는 원문의 뜻을 바꾸지 말고 한국어 한 문장으로 쓰세요. 날짜를 계산하거나 지어내지 마세요."
        )
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=4000,
                system=system,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": NOTE_SCHEMA}},
                messages=[{"role": "user", "content": text}],
            )
        except anthropic.APIStatusError as e:
            current_app.logger.warning("AI 분류 오류(%s): %s", e.status_code, e.message)
            return []
        except anthropic.APIConnectionError:
            current_app.logger.warning("AI 분류 연결 실패")
            return []
        if response.stop_reason in ("refusal", "max_tokens"):
            return []
        raw = next((b.text for b in response.content if b.type == "text"), "")
        try:
            items = json.loads(raw).get("items", [])
        except (ValueError, AttributeError):
            return []
        return [i for i in items if isinstance(i, dict) and i.get("content")]

    def summarize(self, text):
        return self._ask(
            "당신은 외국인 임직원 인사·출입국 업무 담당자를 돕는 보조자입니다. 한국어로 3문장 이내로 요약하세요.",
            f"다음 상황 설명을 요약해 주세요.\n\n{text}",
        )

    def recommend_path(self, situation, playbook, cases, laws):
        steps = "\n".join(f"{s.get('order')}. {s.get('title')}" for s in (playbook.steps if playbook else []))
        case_txt = "\n".join(f"- {c.title}: {c.result}" for c in cases)
        law_txt = "\n".join(f"- {l.full_name}: {l.deadline_rule or ''}" for l in laws)
        prompt = (
            f"상황 유형: {situation.situation_type}\n직원 비자: {situation.employee.visa_type}, 국적: {situation.employee.nationality}\n"
            f"상황 설명: {situation.description}\n\n플레이북 단계:\n{steps}\n\n유사 사례:\n{case_txt}\n\n관련 법령:\n{law_txt}\n\n"
            "위 내용을 바탕으로 담당자가 지금 해야 할 일을 우선순위대로 5줄 이내로 정리하고, 법정 기한이 있으면 강조하세요. "
            "법령 해석이 불확실하면 전문가 확인이 필요하다고 적으세요."
        )
        return self._ask("당신은 외국인 임직원 인사·출입국 업무 전문가입니다. 한국어로 간결하게 답하세요.", prompt)


def get_advisor() -> AIAdvisor:
    key = current_app.config.get("AI_API_KEY")
    if not key:
        return NullAdvisor()
    try:
        return ClaudeAdvisor(key, current_app.config.get("AI_MODEL", "claude-opus-5-5"))
    except ImportError:
        current_app.logger.warning("AI_API_KEY 가 있지만 anthropic 패키지가 없습니다: pip install anthropic")
        return NullAdvisor()

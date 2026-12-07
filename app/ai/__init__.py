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


class NullAdvisor(AIAdvisor):
    enabled = False

    def summarize(self, text):
        return ""

    def recommend_path(self, situation, playbook, cases, laws):
        return ""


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

from app.agent.context import render_thread
from app.agent.llm import LLM
from app.agent.prompts import TRIAGE_SYSTEM
from app.agent.schemas import TriageResult
from app.models import Thread


def triage_thread(llm: LLM, thread: Thread, dj_name: str) -> TriageResult:
    prompt = f"{render_thread(thread, dj_name)}\n\nClassify this conversation."
    result = llm.parse(system=TRIAGE_SYSTEM, prompt=prompt, schema=TriageResult, effort="low",
                       max_tokens=2000)
    result.confidence = min(max(result.confidence, 0.0), 1.0)
    return result

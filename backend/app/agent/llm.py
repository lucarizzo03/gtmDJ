"""LLM access for the agent. Tests inject a fake that implements `LLM`."""

from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model could not produce a usable structured answer."""


class LLM(Protocol):
    def parse(self, *, system: str, prompt: str, schema: type[T], effort: str = "medium",
              max_tokens: int = 4000) -> T: ...


class ClaudeLLM:
    """Structured outputs from Claude via the Anthropic SDK."""

    def __init__(self, model: str = "claude-opus-5-5", client=None):
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.model = model

    def parse(self, *, system: str, prompt: str, schema: type[T], effort: str = "medium",
              max_tokens: int = 4000) -> T:
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            thinking={"type": "adaptive"},
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            raise LLMError("model declined the request")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise LLMError(f"no structured output (stop_reason={response.stop_reason})")
        return response.parsed_output

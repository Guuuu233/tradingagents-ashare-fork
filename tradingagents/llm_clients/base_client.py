from abc import ABC, abstractmethod
from typing import Any, Optional

from .proxy_guard import check_llm_proxy_guard

# 推理过程块不属于正文：Anthropic extended thinking 为 "thinking"，
# OpenAI Responses API（codex/* 等模型被 langchain-openai 自动切过去）为 "reasoning"。
_NON_TEXT_BLOCK_TYPES = ("thinking", "reasoning")


def _extract_text_from_content(content):
    """Join the answer text of list-form message content into a string.

    Anthropic extended thinking and the OpenAI Responses API return content as
    a list of blocks, e.g. [{"type": "reasoning", ...}, {"type": "text", "text": "..."}].
    Every role concatenates streamed content as str, so callers get only the
    answer text here.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") not in _NON_TEXT_BLOCK_TYPES:
                    parts.append(block.get("text", ""))
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts)
    return str(content)


class BaseLLMClient(ABC):
    """Abstract base class for LLM clients."""

    def __init__(self, model: str, base_url: Optional[str] = None, **kwargs):
        self.model = model
        self.base_url = base_url
        self.kwargs = kwargs
        if self.base_url:
            check_llm_proxy_guard(self.base_url)

    @abstractmethod
    def get_llm(self) -> Any:
        """Return the configured LLM instance."""
        pass

    @abstractmethod
    def validate_model(self) -> bool:
        """Validate that the model is supported by this client."""
        pass

    def evaluate_model(
        self,
        *,
        discovered_models: Optional[list] = None,
        strict: bool = False,
    ) -> Any:
        """Evaluate model support against advisory policy, returning ModelValidationResult."""
        from .validators import evaluate_model_policy

        provider = getattr(self, "provider", "unknown")
        return evaluate_model_policy(
            provider=provider,
            model=self.model,
            base_url=self.base_url,
            discovered_models=discovered_models,
            strict=strict,
        )

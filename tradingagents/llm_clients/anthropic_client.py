from typing import Any, Optional

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessageChunk

from .base_client import BaseLLMClient, _extract_text_from_content
from .validators import validate_model


class NormalizedChatAnthropic(ChatAnthropic):
    """ChatAnthropic with normalized content output.

    Claude models with extended thinking return content as a list of blocks.
    This normalizes to string for consistent downstream handling.
    """

    def _normalize_content(self, response):
        response.content = _extract_text_from_content(response.content)
        return response

    def invoke(self, input, config=None, **kwargs):
        return self._normalize_content(super().invoke(input, config, **kwargs))

    async def ainvoke(self, input, config=None, **kwargs):
        return self._normalize_content(await super().ainvoke(input, config, **kwargs))

    def _normalize_chunk(self, chunk):
        if isinstance(chunk, AIMessageChunk) and isinstance(chunk.content, list):
            chunk.content = _extract_text_from_content(chunk.content)
        return chunk

    def stream(self, input, config=None, **kwargs):
        for chunk in super().stream(input, config, **kwargs):
            yield self._normalize_chunk(chunk)

    async def astream(self, input, config=None, **kwargs):
        async for chunk in super().astream(input, config, **kwargs):
            yield self._normalize_chunk(chunk)


class AnthropicClient(BaseLLMClient):
    """Client for Anthropic Claude models."""

    def __init__(self, model: str, base_url: Optional[str] = None, **kwargs):
        super().__init__(model, base_url, **kwargs)
        self.provider = "anthropic"

    def get_llm(self) -> Any:
        """Return configured ChatAnthropic instance."""
        llm_kwargs = {"model": self.model}

        if self.base_url:
            # ChatAnthropic auto-appends /v1, so strip it if present
            base = self.base_url.rstrip("/")
            if base.endswith("/v1"):
                base = base[:-3]
            llm_kwargs["base_url"] = base

        for key in ("timeout", "max_retries", "api_key", "max_tokens", "callbacks"):
            if key in self.kwargs:
                llm_kwargs[key] = self.kwargs[key]

        # DAV-1314: 与 UnifiedChatOpenAI 同一账本 —— Anthropic 角色同样挂用量回调
        from .usage_hook import attach_usage_logger

        llm_kwargs = attach_usage_logger(llm_kwargs)
        return NormalizedChatAnthropic(**llm_kwargs)

    def validate_model(self) -> bool:
        """Validate model for Anthropic."""
        return validate_model("anthropic", self.model, base_url=self.base_url)

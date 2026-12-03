"""codex/* 模型被 langchain-openai 自动切到 Responses API，内容以块列表返回。

2026-12-03 日批：研究总监绑定 codex/gpt-6.2-sol 后，每次流式输出都在
``full_content += chunk.content`` 处抛 ``TypeError: can only concatenate str
(not "list") to str``。所有角色都按字符串拼接，所以 UnifiedChatOpenAI 必须把
块列表规整成纯文本（只取正文，不混入推理摘要）。
"""

import asyncio
import json

import httpx

from tradingagents.llm_clients.openai_client import OpenAIClient

_MODEL = "codex/gpt-test"
_RESPONSE_BASE = {
    "id": "resp_1",
    "object": "response",
    "created_at": 1,
    "model": _MODEL,
    "parallel_tool_calls": True,
    "tool_choice": "auto",
    "tools": [],
}


def _event(payload: dict) -> bytes:
    return f"event: {payload['type']}\ndata: {json.dumps(payload)}\n\n".encode()


def _stream_body(deltas: list[str]) -> bytes:
    text = "".join(deltas)
    message = {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed",
               "content": [{"type": "output_text", "text": text, "annotations": []}]}
    reasoning = {"id": "rs_1", "type": "reasoning", "summary": [
        {"type": "summary_text", "text": "内部推理摘要"}]}
    events = [
        {"type": "response.created", "sequence_number": 0,
         "response": {**_RESPONSE_BASE, "status": "in_progress", "output": []}},
        {"type": "response.output_item.added", "sequence_number": 1, "output_index": 0,
         "item": {"id": "rs_1", "type": "reasoning", "summary": []}},
        {"type": "response.reasoning_summary_text.delta", "sequence_number": 2,
         "item_id": "rs_1", "output_index": 0, "summary_index": 0, "delta": "内部推理摘要"},
        {"type": "response.output_item.done", "sequence_number": 3, "output_index": 0,
         "item": reasoning},
        {"type": "response.output_item.added", "sequence_number": 4, "output_index": 1,
         "item": {**message, "status": "in_progress", "content": []}},
    ]
    seq = 5
    for delta in deltas:
        events.append({"type": "response.output_text.delta", "sequence_number": seq,
                       "item_id": "msg_1", "output_index": 1, "content_index": 0,
                       "delta": delta, "logprobs": []})
        seq += 1
    events.append({"type": "response.output_item.done", "sequence_number": seq,
                   "output_index": 1, "item": message})
    events.append({"type": "response.completed", "sequence_number": seq + 1,
                   "response": {**_RESPONSE_BASE, "status": "completed",
                                "output": [reasoning, message],
                                "usage": {"input_tokens": 3, "output_tokens": 4,
                                          "total_tokens": 7,
                                          "input_tokens_details": {"cached_tokens": 0},
                                          "output_tokens_details": {"reasoning_tokens": 1}}}})
    return b"".join(_event(e) for e in events)


def _handler(deltas):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/responses")
        if json.loads(request.content).get("stream"):
            return httpx.Response(200, content=_stream_body(deltas),
                                  headers={"content-type": "text/event-stream"})
        completed = _stream_body(deltas).split(b"\n\n")[-2].split(b"data: ", 1)[1]
        return httpx.Response(200, json=json.loads(completed)["response"])
    return handler


def _llm(handler):
    return OpenAIClient(
        model=_MODEL, base_url="http://127.0.0.1:3425/v1", api_key="sk-test", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        http_async_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    ).get_llm()


def test_astream_yields_plain_text_for_responses_api():
    llm = _llm(_handler(["结论：", "买入"]))

    async def collect():
        full = ""
        async for chunk in llm.astream("hi"):
            assert isinstance(chunk.content, str)
            full += chunk.content
        return full

    assert asyncio.run(collect()) == "结论：买入"


def test_stream_yields_plain_text_for_responses_api():
    llm = _llm(_handler(["持有", "观望"]))
    full = ""
    for chunk in llm.stream("hi"):
        assert isinstance(chunk.content, str)
        full += chunk.content
    assert full == "持有观望"


def test_invoke_and_ainvoke_return_plain_text_for_responses_api():
    llm = _llm(_handler(["减持"]))
    assert llm.invoke("hi").content == "减持"
    assert asyncio.run(llm.ainvoke("hi")).content == "减持"

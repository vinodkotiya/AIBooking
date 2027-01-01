"""Chat booking agent: function-calling loop, tenant binding and errors (model is faked)."""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import httpx
import pytest

from app.agent import llm as llm_mod
from app.agent.llm import AzureOpenAIChat, LlmError, get_llm
from app.agent.store import ConversationStore, trim
from app.config import Settings, get_settings
from app.email.sender import set_email_sender
from app.ratelimit import default_limiter
from app.routers import agent as agent_router
from tests.conftest import make_client, make_repos
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_provider, seed_service_v2, seed_tenant

DATE = "2035-06-12"


def _call(name: str, args: dict, cid: str = "c1") -> dict:
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class ScriptedLlm:
    """Plays a booking: list services, check the day, book, then answer."""

    def __init__(self) -> None:
        self.seen: list[list[dict]] = []

    async def chat(self, messages, tools):
        self.seen.append(messages)
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        last = messages[-1]
        if last["role"] == "user":
            return {"role": "assistant", "content": None, "tool_calls": [_call("list_services", {})]}
        name = json.loads(tool_msgs[-1]["content"])
        if "services" in name:
            svc = name["services"][0]
            return {"role": "assistant", "content": None, "tool_calls": [
                _call("get_availability", {"service_id": svc["service_id"], "duration_minutes": 30, "date": DATE})
            ]}
        if "slots" in name:
            svc_id = json.loads(tool_msgs[-2]["content"])["services"][0]["service_id"]
            return {"role": "assistant", "content": None, "tool_calls": [
                _call("create_booking", {
                    "service_id": svc_id, "duration_minutes": 30, "start_datetime": name["slots"][0],
                    "customer_name": "Sam", "customer_email": "sam@example.com", "customer_phone": "555",
                })
            ]}
        return {"role": "assistant", "content": f"All set. Reference {name['booking_ref']}."}


@pytest.fixture
def env(monkeypatch):
    default_limiter.reset()
    agent_router._chat_limiter.reset()
    set_email_sender(FakeEmailSender())
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://oai.example")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
    get_settings.cache_clear()
    repos = make_repos()
    weekly = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]

    async def seed():
        tid = await seed_tenant(repos, "acme", name="Acme")
        pid = await seed_provider(repos, tid, name="Pat", weekly_hours=weekly)
        await seed_service_v2(
            repos, tid, pid, name="Cut", description="d", session_type="in_person",
            meeting_link=None, location="Room 1",
            duration_prices=[{"duration_minutes": 30, "price": Decimal("20")}],
        )
        tid2 = await seed_tenant(repos, "other", name="Other")
        return tid2

    asyncio.run(seed())
    client = make_client(repos)
    fake = ScriptedLlm()
    client.app.dependency_overrides[get_llm] = lambda: fake
    yield client, fake, repos
    set_email_sender(None)
    get_settings.cache_clear()


def test_chat_books_through_tools(env):
    c, fake, _ = env
    r = c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": "Book me a cut on the 12th"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tools_used"] == ["list_services", "get_availability", "create_booking"]
    assert body["reply"].startswith("All set. Reference ")
    assert "Acme" in fake.seen[0][0]["content"] and "Europe" not in fake.seen[0][0]["content"]

    # Follow-up reuses the stored conversation.
    cid = body["conversation_id"]
    r2 = c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": "thanks", "conversation_id": cid})
    assert r2.json()["conversation_id"] == cid
    assert len(fake.seen[-1]) > 3


def test_conversation_is_bound_to_tenant(env):
    c, _, _ = env

    class Plain:
        async def chat(self, messages, tools):
            return {"content": "Hello!"}

    c.app.dependency_overrides[get_llm] = lambda: Plain()
    cid = c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": "hi"}).json()["conversation_id"]
    other = c.post("/api/v1/agent/chat?tenant_slug=other", json={"message": "hi", "conversation_id": cid})
    assert other.status_code == 200 and other.json()["conversation_id"] != cid


def test_bad_tool_arguments_reach_the_model_not_the_user(env):
    c, _, _ = env

    class Bad:
        n = 0

        async def chat(self, messages, tools):
            self.n += 1
            if self.n == 1:
                return {"content": None, "tool_calls": [_call("create_booking", {"service_id": "x"})]}
            assert "Invalid arguments" in messages[-1]["content"]
            return {"content": "Could you share your details?"}

    c.app.dependency_overrides[get_llm] = lambda: Bad()
    r = c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": "book"})
    assert r.status_code == 200 and r.json()["reply"] == "Could you share your details?"


def test_errors(env, monkeypatch):
    c, _, _ = env
    assert c.post("/api/v1/agent/chat", json={"message": "hi"}).status_code == 400
    assert c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": ""}).status_code == 422

    class Down:
        async def chat(self, messages, tools):
            raise LlmError("network")

    c.app.dependency_overrides[get_llm] = lambda: Down()
    assert c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": "hi"}).status_code == 502

    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "")
    get_settings.cache_clear()
    assert c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": "hi"}).status_code == 503
    assert c.get("/api/v1/agent/health").json()["configured"] is False


def test_tool_loop_is_bounded(env):
    c, _, _ = env

    class Loop:
        async def chat(self, messages, tools):
            return {"content": None, "tool_calls": [_call("list_services", {})]}

    c.app.dependency_overrides[get_llm] = lambda: Loop()
    r = c.post("/api/v1/agent/chat?tenant_slug=acme", json={"message": "hi"})
    assert r.status_code == 200 and r.json()["reply"] == agent_router.FALLBACK_REPLY
    assert len(r.json()["tools_used"]) == get_settings().agent_max_tool_rounds


def test_azure_client_request_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("api-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "hi"}}]})

    s = Settings(azure_openai_endpoint="https://oai.example/", azure_openai_api_key="k",
                 azure_openai_deployment="gpt-4o")
    client = AzureOpenAIChat(s, transport=httpx.MockTransport(handler))
    msg = asyncio.run(client.chat([{"role": "user", "content": "x"}], [{"type": "function"}]))
    assert msg["content"] == "hi"
    assert seen["url"].startswith("https://oai.example/openai/deployments/gpt-4o/chat/completions?api-version=")
    assert seen["key"] == "k" and seen["body"]["tool_choice"] == "auto"

    bad = AzureOpenAIChat(s, transport=httpx.MockTransport(lambda r: httpx.Response(429, text="slow")))
    with pytest.raises(LlmError):
        asyncio.run(bad.chat([], []))


def test_azure_client_v1_endpoint_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]})

    s = Settings(azure_openai_endpoint="https://f.services.ai.azure.com/openai/v1", azure_openai_api_key="k",
                 azure_openai_deployment="Phi-4-mini-instruct")
    client = AzureOpenAIChat(s, transport=httpx.MockTransport(handler))
    asyncio.run(client.chat([{"role": "user", "content": "x"}], []))
    assert seen["url"] == "https://f.services.ai.azure.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer k" and seen["body"]["model"] == "Phi-4-mini-instruct"


def test_store_trim_and_ttl():
    msgs = [{"role": "assistant", "content": "a"}] + [
        {"role": "user" if i % 2 == 0 else "assistant", "content": str(i)} for i in range(60)
    ]
    assert trim(msgs)[0]["role"] == "user" and len(trim(msgs)) <= 40
    s = ConversationStore(ttl=-1)
    s.put("c", "t", [{"role": "user", "content": "x"}])
    assert s.get("c", "t") is None

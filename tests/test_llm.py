"""The model client, tested with a fake Ollama so no model is needed."""
import json

import pytest

import extract
import llm

SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "total": {"type": "number"},
        "items": {"type": "array", "items": {
            "type": "object",
            "properties": {"sku": {"type": "string"}, "qty": {"type": "number"}},
            "required": ["sku", "qty"],
        }},
    },
    "required": ["name", "total", "items"],
}
GOOD = {"name": "x", "total": 1.5, "items": [{"sku": "a", "qty": 2}]}


def test_skeleton_shows_the_exact_keys():
    assert llm.skeleton(SCHEMA) == {"name": "", "total": 0, "items": [{"sku": "", "qty": 0}]}


def test_skeleton_of_the_real_invoice_schema_has_every_required_key():
    shape = llm.skeleton(extract.SCHEMA)
    assert set(extract.SCHEMA["required"]) <= set(shape)
    assert llm.missing_keys(shape, extract.SCHEMA) == []


def test_missing_keys_reports_dotted_paths():
    reply = {"name": "x", "items": [{"sku": "a", "qty": 1}, {"sku": "b"}]}
    assert llm.missing_keys(reply, SCHEMA) == ["total", "items[1].qty"]
    assert llm.missing_keys(["not", "an", "object"], SCHEMA) == ["(top level)"]


@pytest.mark.parametrize("reply", [
    json.dumps(GOOD),
    "```json\n" + json.dumps(GOOD) + "\n```",
    "Here is the invoice:\n" + json.dumps(GOOD, indent=2) + "\nLet me know if you need more.",
])
def test_parse_json_reply_accepts_fences_and_chatter(reply):
    assert llm.parse_json_reply(reply) == GOOD


def test_parse_json_reply_rejects_text_without_an_object():
    with pytest.raises(ValueError):
        llm.parse_json_reply("Sorry, I can't read this document.")


class FakeOllama:
    """Stands in for llm._post: answers /api/show, then plays back the given chat replies."""

    def __init__(self, replies, capabilities=("completion", "vision", "thinking")):
        self.replies = list(replies)
        self.capabilities = list(capabilities)
        self.chats = []

    def __call__(self, path, payload, timeout):
        if path == "/api/show":
            return {"capabilities": self.capabilities}
        self.chats.append(payload)
        return {"message": {"content": self.replies.pop(0)}}


@pytest.fixture
def fake(monkeypatch):
    def install(replies, **kw):
        server = FakeOllama(replies, **kw)
        monkeypatch.setattr(llm, "_post", server)
        monkeypatch.setattr(llm, "_caps", {})
        return server
    return install


def test_extract_json_first_try(fake):
    server = fake([json.dumps(GOOD)])
    assert llm.extract_json("sys", "prompt", SCHEMA, model="m") == GOOD
    sent = server.chats[0]
    assert sent["think"] is False  # thinking models must have it switched off
    assert '"sku"' in sent["messages"][1]["content"]  # the key skeleton is in the prompt


def test_extract_json_retries_once_with_the_reason(fake):
    server = fake(['{"name": "x", "total": 1}', json.dumps(GOOD)])
    assert llm.extract_json("sys", "prompt", SCHEMA, model="m") == GOOD
    retry = server.chats[1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": '{"name": "x", "total": 1}'}
    assert "missing these keys: items" in retry[-1]["content"]


def test_extract_json_gives_up_after_the_retry(fake):
    fake(["not json", "still not json"])
    with pytest.raises(llm.LLMError, match="unusable after 2 tries"):
        llm.extract_json("sys", "prompt", SCHEMA, model="m")


def test_images_need_a_vision_model(fake):
    fake([], capabilities=("completion",))
    with pytest.raises(llm.LLMError, match="can't read images"):
        llm.extract_json("sys", "prompt", SCHEMA, images=["aGk="], model="m")


def test_no_think_flag_for_models_without_thinking(fake):
    server = fake([json.dumps(GOOD)], capabilities=("completion",))
    llm.extract_json("sys", "prompt", SCHEMA, model="m")
    assert "think" not in server.chats[0]

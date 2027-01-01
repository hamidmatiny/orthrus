"""ADR-0050: model provider from the base-URL host, then a model prefix, then the module."""

from __future__ import annotations

from orthrus.discover.static.scope import Scope, url_host
from tests.discover.helpers import parse, policy, raw

ERNIE_HELD = ("ernie",)
HELD_PROVIDERS = ("baichuan", "01ai", "yi")


def _scope() -> Scope:
    return Scope.from_policy(policy())


def _loop(client: str, model: str) -> str:
    """A Python OpenAI SDK tool loop (ADR-0015) with the given client line and model name."""
    return (
        "import os\nfrom openai import OpenAI\n"
        f"client = {client}\n\ndef run(messages):\n"
        "    while True:\n"
        f'        reply = client.chat.completions.create(model="{model}", messages=messages, tools=T)\n'
        "        msg = reply.choices[0].message\n"
        "        if not msg.tool_calls:\n            return msg.content\n"
        "        for call in msg.tool_calls:\n"
        '            messages.append({"role": "tool", "tool_call_id": call.id, "content": go(call)})\n'
    )


def _provider(client: str, model: str) -> str:
    (f,) = raw("a.py", _loop(client, model))
    return f.provider


# ---------------------------------------------------------------- rule 1: base URL first
def test_listed_base_url_host_sets_the_vendor() -> None:
    assert _provider('OpenAI(base_url="https://api.deepseek.com")', "deepseek-v4-pro") == "deepseek"


def test_base_url_host_beats_another_vendors_model_name() -> None:
    client = 'OpenAI(base_url="https://qianfan.baidubce.com/v2")'
    assert _provider(client, "deepseek-v3.1-250821") == "baidu"


def test_host_is_matched_without_case_and_trailing_dot() -> None:
    assert _provider('OpenAI(base_url="https://API.DeepSeek.com./v1")', "x") == "deepseek"


def test_documented_pattern_matches_a_workspace_host() -> None:
    client = 'OpenAI(base_url="https://ws-1.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1")'
    assert _provider(client, "x") == "alibaba"


# ---------------------------------------------------------------- rule 4: exact hosts only
def test_lookalike_host_containing_a_vendor_host_does_not_match() -> None:
    client = 'OpenAI(base_url="https://api.deepseek.com.proxy.example.net/v1")'
    assert _provider(client, "deepseek-v4-pro") == "openai"


def test_pattern_is_anchored_at_both_ends() -> None:
    client = 'OpenAI(base_url="https://w.ap-southeast-1.maas.aliyuncs.com.example.net/v1")'
    assert _provider(client, "x") == "openai"


def test_url_host_needs_a_scheme() -> None:
    assert url_host("api.deepseek.com/v1") is None
    assert url_host("//api.deepseek.com/v1") is None
    assert url_host("https://api.deepseek.com/v1") == "api.deepseek.com"


# ---------------------------------------------------------------- rule 2: model name second
def test_model_prefix_sets_the_vendor_when_there_is_no_base_url() -> None:
    assert _provider("OpenAI()", "deepseek-v4-pro") == "deepseek"


def test_model_prefix_never_overrides_an_explicit_unlisted_base_url() -> None:
    assert _provider('OpenAI(base_url="http://localhost:8000/v1")', "qwen3:8b") == "openai"


def test_todays_prefixes_still_apply_with_an_unlisted_base_url() -> None:
    client = 'OpenAI(base_url="https://gateway.example.net/v1")'
    assert _provider(client, "claude-opus-5-5") == "anthropic"


# ---------------------------------------------------------------- rule 5: environment variables
def test_environment_base_url_is_not_guessed_and_blocks_the_model_prefix() -> None:
    client = 'OpenAI(base_url=os.environ["OPENAI_BASE_URL"])'
    assert _provider(client, "deepseek-v4-pro") == "openai"


def test_two_listed_vendors_in_one_file_name_neither() -> None:
    src = 'from openai import OpenAI\na = OpenAI(base_url="https://api.deepseek.com")\n'
    src += 'b = OpenAI(base_url="https://api.moonshot.cn/v1")\n'
    url = _scope().base_url(parse("a.py", src).calls)
    assert (url.present, url.provider) == (True, None)


# ---------------------------------------------------------------- the other languages' clients
def test_typescript_base_url_key() -> None:
    src = 'import OpenAI from "openai";\nconst c = new OpenAI({ baseURL: "https://api.moonshot.cn/v1" });\n'
    assert _scope().base_url(parse("a.ts", src).calls).provider == "moonshot"


def test_typescript_router_base_url_keeps_the_model_name_out() -> None:
    src = 'import OpenAI from "openai";\nconst c = new OpenAI({ baseURL: "https://openrouter.ai/api/v1" });\n'
    url = _scope().base_url(parse("a.ts", src).calls)
    assert (url.present, url.provider) == (True, None)
    assert _scope().provider_for_model("kimi-k3", base_url=url.present) is None


def test_go_with_base_url_option() -> None:
    src = (
        'package p\nimport ("github.com/openai/openai-go/v3"; "github.com/openai/openai-go/v3/option")\n'
        'func f() { c := openai.NewClient(option.WithBaseURL("https://open.bigmodel.cn/api/paas/v4/")); _ = c }\n'
    )
    assert _scope().base_url(parse("a.go", src).calls).provider == "zhipu"


def test_java_builder_base_url_link() -> None:
    src = (
        "package a;\nimport dev.langchain4j.model.openai.OpenAiChatModel;\n"
        'class A { void f() { var m = OpenAiChatModel.builder().baseUrl("https://api.minimax.io/v1")'
        '.modelName("MiniMax-M4").build(); } }\n'
    )
    assert _scope().base_url(parse("A.java", src).calls).provider == "minimax"


# ---------------------------------------------------------------- held families stay out
def test_held_families_have_no_entry() -> None:
    entries = policy().get("surfaces/scope.yaml").entries
    assert not [e for e in entries if e.get("provider") in HELD_PROVIDERS]
    prefixes = [e["prefix"].lower() for e in entries if e["type"] == "provider_model_prefix"]
    assert not [p for p in prefixes if p.startswith(ERNIE_HELD)]
    assert _scope().provider_for_model("ERNIE-4.5-21B-A3B") is None

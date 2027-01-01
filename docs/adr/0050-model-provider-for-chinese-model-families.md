# ADR-0050: Model provider for Chinese model families

## Context

When an agent calls a Chinese vendor's model through the OpenAI SDK, ORTHRUS reports the wrong `model_provider`.

- **What ORTHRUS reads today.** It infers `model_provider` from the SDK module a file imports (`provider_module`, `policy/surfaces/scope.yaml:32–49`) and from a model-name prefix (`provider_model_prefix`, `:50–58`).
- **Why Chinese vendors are reported wrong.**
  - Alibaba (Qwen), DeepSeek, Moonshot (Kimi), Zhipu (GLM), MiniMax and Baidu (ERNIE, through Qianfan) each document their chat API as OpenAI-compatible.
  - Each docs page shows the OpenAI SDK with the vendor's own base URL and none names a vendor SDK package (see Sources).
  - So an agent built that way imports `openai` and is reported as `openai`, though its prompts and data go to another company.
- **Where the right information already is.** The runtime endpoint list already names some of these hosts (`policy/endpoints/llm_api.yaml`: `deepseek`, `moonshot`, `alibaba-model-studio`, `minimax`, and `api.z.ai`), but the static scanner doesn't use it.
- **How often it happens.** The audit of 2027-01-01 (`docs/audits/2027-01-01-security-and-origin.md`, section 4) lists the dev-set repositories that name these families in code or config. The list is facts only, with no judgement.
- **This ADR changes only the reported `model_provider` attribute.** It never changes which agents are found, where, or of what kind. So it changes no true positive, false positive or false negative on any set, and it does not touch recall, precision or the ADR-0003 release gate. The only number it can move is the reported `model_provider` attribute rate.

## The rule

1. **Base URL first.**
   - If the model client's construction carries the base URL as a string literal, in the same file, and the URL's host is listed below, the provider is that vendor.
   - Examples: `OpenAI(base_url="…")`, `new OpenAI({ baseURL: "…" })`, `openai.NewClient(option.WithBaseURL("…"))`, `OpenAiChatModel.builder().baseUrl("…")`, or `langchain_openai.ChatOpenAI(base_url="…")`.
   - The host is the party that receives the prompts.
2. **Model name second.**
   - Only if the client has **no** base URL at all, a model-name literal with a listed prefix sets the provider.
   - An explicit base URL whose host is not listed (localhost, a proxy, another vendor, a local runtime such as Ollama or Foundry Local) keeps today's attribution. The model name never overrides it, because a Qwen model served locally is not sent to Alibaba.
3. **Module last**, as today.
4. **Hosts are matched exactly, or by a documented pattern.** A host that merely contains a vendor name (`api.deepseek.com.example.net`) does not match.
5. **Environment-variable base URLs** (`OPENAI_BASE_URL`) are not read: the value is not in the code. This is left out, and known.

## The entries (each cites the vendor's own API docs, accessed 2027-01-01)

| Family | Provider | Base-URL hosts (rule 1) | Model prefixes (rule 2) | Source |
|---|---|---|---|---|
| Qwen | `alibaba` | `dashscope.aliyuncs.com`, `dashscope-intl.aliyuncs.com`, `cn-hongkong.dashscope.aliyuncs.com` (the docs say "The existing domains remain usable"); pattern `{WorkspaceId}.{region}.maas.aliyuncs.com` ("Singapore: https://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1", and Virginia, Beijing, Hong Kong, Tokyo) | `qwen` ("qwen4-max", "qwen-plus", "qwen3.5-flash") | https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope ; https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope |
| DeepSeek | `deepseek` | `api.deepseek.com` ("base_url (OpenAI) \| `https://api.deepseek.com`") | `deepseek-` ("deepseek-flash", "deepseek-v4-pro") | https://api-docs.deepseek.com/ ; https://api-docs.deepseek.com/quick_start/pricing |
| Kimi | `moonshot` | `api.moonshot.ai`, `api.moonshot.cn` (`base_url="https://api.moonshot.ai/v1"`, `base_url="https://api.moonshot.cn/v1"`) | `kimi-` ("kimi-k3", "kimi-k3.1-pro") | https://platform.kimi.ai/docs/api/chat ; https://platform.kimi.com/docs/api/chat (redirect targets of platform.moonshot.ai and platform.moonshot.cn) |
| GLM | `zhipu` | `open.bigmodel.cn` (`base_url="https://open.bigmodel.cn/api/paas/v4/"`), `api.z.ai` (`base_url="https://api.z.ai/api/paas/v4/"`) | `glm-` ("glm-5.4", "glm-5.3-flash") | https://docs.bigmodel.cn/cn/guide/develop/openai/introduction ; https://docs.z.ai/guides/develop/openai/python |
| MiniMax | `minimax` | `api.minimax.io`, `api-us.minimax.io`, `api.minimax.cn` (`OPENAI_BASE_URL=https://api.minimax.io/v1`, and the US and China variants) | `minimax-` ("MiniMax-M4", "MiniMax-M3", matched without case) | https://platform.minimax.io/docs/api-reference/text-openai-api ; https://platform.minimax.cn/docs/api-reference/text-openai-api |
| ERNIE | `baidu` | `qianfan.baidubce.com` (`base_url="https://qianfan.baidubce.com/v2"`) | `ernie-`: **held**. The model names seen so far ("ERNIE-4.5-21B-A3B", "ERNIE-4.0-Turbo-8K") came from a truncated page's summary, not verbatim text. The model-list page (https://cloud.baidu.com/doc/qianfan-docs/s/7m95lyy43) must be read first. | https://cloud.baidu.com/doc/qianfan-docs/s/Mm8r1mejk ; https://cloud.baidu.com/doc/qianfan-docs/s/1m9l6eex1 |
| Baichuan | `baichuan` | **held** | **held** | The vendor's docs (https://platform.baichuan-ai.com/docs/api) render in the browser and returned no content to the fetcher. No entry is written until the vendor's own text can be quoted. |
| Yi | `01ai` | **held** | **held** | https://platform.lingyiwanwu.com/docs returned no content, and `platform.01.ai` does not resolve. No entry is written until the vendor's own text can be quoted. |

**Notes on the entries.**
- Qianfan also serves other vendors' models (the page's own example is `model="deepseek-v3.1-250821"`). Under rule 1, a Qianfan base URL reports `baidu`, because Baidu's host receives the prompts, whatever the model name says.
- No vendor docs page names a vendor SDK package, so no `provider_module` entry is added.
- Every entry carries `source: {url, accessed}` under the existing schema. The new entry type is `provider_base_url_host` (exact host) with an optional `pattern`, in `policy/surfaces/scope.yaml`, under its JSON Schema.

## Fixtures (labelled before any code, at a label stop)

- **Where and how.** Each family gets one positive and one nearest negative in `bench/dev/`. Each is an agent that ORTHRUS already finds today: a framework or raw-SDK tool loop. So the label's `kind` and lines are unchanged by this ADR, and only `attributes.model_provider` is under test.
- **The families and their pairs**, as written at the label stop (2027-01-01). Each label is a positive agent label. A nearest negative is a negative for the *provider*, not for the agent: it must not report the family's provider.
  - Qwen (`bench/dev/python/providers/`):
    - L0059 `qwen_agent.py`: LangChain `create_agent` on `ChatOpenAI(base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1", model="qwen-plus")`, labelled `alibaba`;
    - L0060 `qwen_local.py`: the same agent with `base_url="http://localhost:8000/v1"` and `model="qwen3:8b"`. The server is self-hosted, with no enum value, so `model_provider` is left unassessed; it must not report `alibaba`.
  - DeepSeek (Python, an OpenAI SDK tool loop):
    - L0061 `deepseek_loop.py`: `OpenAI(base_url="https://api.deepseek.com")`, labelled `deepseek`;
    - L0062 `deepseek_lookalike.py`: `base_url="https://api.deepseek.com.proxy.example.net/v1"`. The operator of that host is unknown, so this is unassessed; it must not report `deepseek` (rule 4).
  - Kimi (`bench/dev/ts_js/src/providers/`):
    - L0020 `kimi-agent.ts`: `new OpenAI({ baseURL: "https://api.moonshot.cn/v1" })` with `model: "kimi-k3"`, labelled `moonshot`;
    - L0021 `kimi-via-router.ts`: the same code with `baseURL: "https://openrouter.ai/api/v1"`, labelled `openrouter`. Rule 2 must not let `kimi-k3` override an explicit non-vendor host.
  - GLM:
    - L0009 `bench/dev/go/internal/providers/glm.go`: `openai.NewClient(option.WithBaseURL("https://open.bigmodel.cn/api/paas/v4/"))`, labelled `zhipu`;
    - L0065 `bench/dev/python/providers/glm_stats.py`: an OpenAI tool loop whose tool is `fit_glm`, a generalised linear model, with no base URL, labelled `openai`.
  - MiniMax (`bench/dev/java/src/main/java/com/acme/providers/`):
    - L0008 `MiniMaxAssistant.java`: LangChain4j `OpenAiChatModel.builder().baseUrl("https://api.minimax.io/v1")`, labelled `minimax`;
    - L0009 `GameAssistant.java`: the OpenAI default, with a `minimax` game-tree tool, labelled `openai`.
  - ERNIE, host only (Python):
    - L0063 `qianfan_loop.py`: `OpenAI(base_url="https://qianfan.baidubce.com/v2")` with `model="deepseek-v3.1-250821"`, labelled `baidu` (rule 1 over the model name);
    - L0064 `ernie_lookalike.py`: `OpenAI()` with `model="ernie-lookalike"`, labelled `openai`, while the ERNIE prefix is held.
  - Baichuan and Yi: no fixtures until their entries can be cited.
- **Tests and breaks.** Each rule and each negative gets a unit test and a named break (host matched by substring; model name overriding an explicit base URL; an environment-variable base URL guessed; a held family added without a source).
- **A guard on the claim of no effect on findings.** The fix's delta line must show dP = dR = dF1 = 0 in every stratum of every dev set. A test also compares the finding set, with `model_provider` removed, before and after on all dev sets. If any finding changes, the change is reverted.

## Options considered

- **(a) Base URL, then model name, then module, with only documented hosts and prefixes. Chosen.**
- (b) Model-name prefixes only. Rejected: it reports `alibaba` for a Qwen model served on a laptop, and it misses every client whose model name is a variable.
- (c) Also infer from environment-variable names (`DASHSCOPE_API_KEY`, `DEEPSEEK_API_KEY`). Rejected for now: a variable's name says what it is called, not where requests go. The docs do name them, so this could be a later, separate proposal.
- (d) No change. The provider stays `openai` for these agents, which is wrong for where the data goes.

## Decision

Option (a), accepted as drafted (operator, 2027-01-01), before the draw #2 freeze.

- **Reported:** `alibaba`, `deepseek`, `moonshot`, `zhipu`, `minimax` (by host and model prefix), and `baidu` (by host only). These six values join the label schema's `model_provider` enum.
- **Not covered:** Baichuan, 01.AI (Yi), and ERNIE's model prefix. They stay held until their vendors' docs can be quoted, and the README lists them as not covered.
- **Order:** the label stop for the fixtures comes first, then the code. The delta line must show every dP, dR and dF1 exactly 0.

## Consequences

- Only `model_provider` can change. No finding is added, removed or moved. Recall, precision, F1, every dF1 and the ADR-0003 gate stay unchanged, and the delta-line guard above enforces it.
- The reported attribute rate for `model_provider` (dev, dev-2) can move, because some labels may need a provider other than `openai`.
  - Any such label change is a relabel (R-line), made at a label stop from the vendor docs and the code, never from the tool's output.
- The new entries belong to the static scanner. The runtime endpoint list (`policy/endpoints/llm_api.yaml`) stays as it is, though the two lists overlap. One test could check that every static host also appears in the runtime list.
- Baichuan, Yi and ERNIE's model prefix stay held until their vendor docs are quoted.

## Sources

All accessed 2027-01-01. Quotes are from the fetched pages as the fetch tool extracted them.

- Alibaba Cloud Model Studio, OpenAI compatibility: https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope ; https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope
- DeepSeek API docs: https://api-docs.deepseek.com/ ; https://api-docs.deepseek.com/quick_start/pricing
- Moonshot AI (Kimi) API, chat: https://platform.kimi.ai/docs/api/chat ; https://platform.kimi.com/docs/api/chat
- Zhipu AI, OpenAI compatibility: https://docs.bigmodel.cn/cn/guide/develop/openai/introduction ; Z.AI: https://docs.z.ai/guides/develop/openai/python
- MiniMax, OpenAI API: https://platform.minimax.io/docs/api-reference/text-openai-api ; https://platform.minimax.cn/docs/api-reference/text-openai-api
- Baidu AI Cloud Qianfan: https://cloud.baidu.com/doc/qianfan-docs/s/Mm8r1mejk ; https://cloud.baidu.com/doc/qianfan-docs/s/1m9l6eex1
- Baichuan: https://platform.baichuan-ai.com/docs/api (no content returned). 01.AI: https://platform.lingyiwanwu.com/docs (no content returned).
- ADR-0010 (provider inference), ADR-0003 (gate), ADR-0034 (the runtime endpoint list), and the audit of 2027-01-01.

## Relabel line R18 (2027-01-01, labels committed in `7d660c7`, before any ADR-0050 code)

- dev: 96 of 98 positives found, false positives 1. All twelve new labels are found by today's code (tp +12, fn +0), so the fixtures test only `model_provider`.
- The dev `model_provider` rate is 59 of 68 assessed: today only the three `openai` labels among the new ones match.
- dev-2 and dev3 unchanged (138/146, 12/19); scoring runs 64 and 65. The null detector finds 0 of 98.
- The ADR-0050 code delta line is measured against this state, and every dP, dR and dF1 in it must be exactly 0.

## Result (2027-01-01, code committed in `0da550f`, delta line F18)

- The ledger accepts only fix (F) or relabel (R) ids, and this is a detector change, so its line is F18. It is an attribute change, not an accuracy fix.
- Every dP, dR and dF1 in F18 is exactly +0.0000, in all 29 strata and the dev-2 per-repository average, and every stratum's counts are the same before and after.
- dev-2 and dev3 findings, with `model_provider` removed, are identical before (scoring runs 66 and 67, at `d41390b`) and after (runs 68 and 69, at `0da550f`). No dev-2 or dev3 finding changed its provider. On `bench/dev`, the guard test finds the same and only the provider fixtures move.
- **The rules did not fire on real code.** For each dev-2 and dev3 row of the audit's model-family table (section 4), from the logged listings (runs 66 to 69) and the cached source, the reason no provider changed:
  - Base URL from configuration or a variable: leestott/agentframework--foundrylocal (`base_url=conn.endpoint`, a Foundry Local endpoint), wangxijie001/yoji (`baseURL: stored.baseURL`), OpenCoworkAI/open-codesign (the agent's model comes from the connection settings), Derek-yyang/mathmover (`baseURL: config.baseURL`), elbruno/mafclaw (`config["Foundry:ProjectEndpoint"]`).
  - Base URL from an environment variable: GenSI-THUAIR/FLEX (`api_base=os.getenv("BASE_URL", "")`), Zhu1Li/li-code (the DeepSeek host is the default of `ANTHROPIC_BASE_URL`, passed to a Claude Code launch, not a client construction).
  - The client is built in another file: ruanrongman/IntelliConnect (`llmDiyUtility.getDiyLlm(...)`; the hosts are in `DeepSeek.java` and `LLMFactory.java`), hexinfo/dat (the model factories), antvis/AVA (the model is passed in; the host is a default in `model-settings.ts`), c362305404-dot/wechat-group-ai (a provider table in `llm_client.py`).
  - The host is not on the list: travisjeffery/radar (GLM served by Fireworks AI, which receives the prompts), cagataycali/strands-mlx (`mlx-community/Qwen3-1.7B-4bit`, run locally with MLX, no base URL and no `qwen` prefix).
  - No agent finding at the site: cdayAI/Agent-Shield, pidifa/code-trace-tree-jetbrains and solid-shuwen/shuttleslide (no findings), kongxiaoan/kdev (an MCP config finding only), alkhatibdev/dpolens (a Qwen Code CLI launch, with no model client).
  - So ADR-0050 has changed a reported provider only on the hand-written `bench/dev` fixtures. It reads a base URL only as a literal in the same file as the agent, which none of these repositories writes.
- The dev `model_provider` rate went from 59 of 68 to 65 of 68. L0021 (`openrouter`) still reads `openai`, as rule 2 intends: an explicit base URL on an unlisted host keeps today's attribution.

## Status

Accepted 2027-01-01 (operator: "ADR-0050: accepted, as drafted").

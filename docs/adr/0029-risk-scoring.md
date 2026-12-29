# ADR-0029: Risk scoring: weights, permission evidence, approval gates and owners

## Context

Phase 9 (BUILD_PROMPT §6, §10 P9-A1 and P9-A2) adds a risk score per agent:

$$B = 1 - \prod_{c \in C} (1 - w_c x_c), \qquad R = 100 \cdot \min\big(1,\; B \cdot A \cdot (1 - \eta H) \cdot (1 + \omega (1 - O))\big)$$

§6 fixes the formula, the classes `C = {exec, fs_write, net, secrets, msg, pay, cloud}`, the evidence values `x_c ∈ {0, ½, 1}`, the autonomy values `A ∈ {¼, ½, 1}` and the bands. It leaves these open:
- the weights `w_c`, the damping `η` and the unowned penalty `ω`, each to be justified with a citation;
- where `x_c`, `H` and `O` come from.

Today every inventory has empty `permission_classes`, no approval gates, `owner.source = none` and `risk: null` (ADR-0023, ADR-0025).

**The inputs matter more than the weights.** A precise formula over guessed inputs is still a guess. This ADR therefore says, for each input, what evidence sets it, and it states what the score cannot see.

## Options considered

### O1. Weights `w_c`
Every weight is a judgement. The sources rank kinds of harm; none gives numbers. They are kept on a coarse grid of quarters, so no weight claims more precision than its source.

- **(a) A tiered weight by worst plausible outcome. Chosen.**

  | Class | `w_c` | Why |
  |---|---|---|
  | `exec` | 1 | Arbitrary code runs with the agent's privileges. OWASP LLM06 names "run a shell command" as the first open-ended extension to avoid; CWE-250 "Execution with Unnecessary Privileges" lists "Excessive Agency" as an alternate term. |
  | `cloud` | 1 | Control-plane access can create, change or delete infrastructure, the same blast radius as `exec` across a whole account. |
  | `pay` | 1 | Moves money; often irreversible. |
  | `secrets` | ¾ | Reading credentials enables every class the credential grants, but is not itself an action. |
  | `fs_write` | ½ | OWASP LLM06: "the ability to modify and delete documents". Bounded by the file system the agent can reach. |
  | `msg` | ½ | OWASP LLM06 lists "sending messages" as functionality to remove. Sending in the organisation's name reaches outside it. |
  | `net` | ¼ | An outbound channel: an exfiltration path and a server-side request forgery path (the MCP Fetch server warns that it "can access local/internal IP addresses"), but on its own it changes nothing. |

- (b) Equal weights. Rejected: shell execution and a read-only web fetch would count the same.
- (c) Weights fitted to incident data. Rejected: there is no labelled incident corpus. This would invent precision.

### O2. Damping `η`, penalty `ω` and autonomy `A`
- **`η = ½`. Chosen.** OWASP LLM06 mitigation 6: "require a human to approve high-impact actions before they are taken". A gate does not remove the capability: approval fatigue and a mistaken approval remain. So it halves the score instead of zeroing it.
- **`ω = ¼`. Chosen.** An agent with no accountable owner scores a quarter higher. Ownership does not change what an agent can do, so it is the smallest adjustment. §6 defines `O` as "an accountable owner is resolved". No cited source weighs ownership numerically, so this value is a judgement.
- **`A` as in §6.**
  - interactive ¼, triggered ½, continuous 1.
  - Detectors already set autonomy (ADR-0010).
  - A continuous agent acts with nobody watching, which OWASP LLM06 calls "excessive autonomy".
- Rejected: `η = 1`, where a gate zeroes the risk, and `ω = 0`, where ownership is ignored.

### O3. Bands and serialisation
- Bands, from §6: low `R < 25`, medium `25 ≤ R < 50`, high `50 ≤ R < 75`, critical `R ≥ 75`.
- The band is computed from the exact `Fraction`, not from the rounded string.
- The score is written as a decimal with one place, rounded half to even. The inventory schema already requires `^(100\.0|[0-9]{1,2}\.[0-9])$`.
- All arithmetic uses `Fraction`, so the output is the same on every machine (§0.7).

### O4. Permission evidence `x_c`
`x_c` is the strongest evidence for class `c` over all the agent's tools: confirmed = 1, possible = ½, none = 0. Evidence comes from `policy/risk/permission_taxonomy.yaml`, in four kinds of entry. Every entry cites its source.

- **(a) Calls in a function tool's body. Confirmed.**
  - **Where:** for a tool defined as a function in the agent's file, the calls inside that function (the IR's `func`).
  - **How it matches:** on the import-resolved name. Examples: `subprocess.run` → exec; `requests.post` → net; `smtplib.SMTP` → msg; `boto3.client` → cloud; `open` with a write mode → fs_write; `os.environ` reads of a credential-shaped name → secrets.
  - **Cited from:** each library's documentation.
- **(b) MCP server packages. Confirmed.**
  - **How it matches:** the package in a server's `command` and `args`.
  - `@modelcontextprotocol/server-filesystem` → fs_write: `write_file`, `edit_file` and `move_file` are its tools.
  - `mcp-server-git` → fs_write: `git_commit` and `git_checkout`.
  - `mcp-server-fetch` → net: it "reaches arbitrary hosts".
  - **Cited from:** each server's README.
- **(c) Tool names. Possible.**
  - **How it matches:** the tool name is split into words (snake and camel case) and matched against keywords. Examples: `shell`, `exec` → exec; `send_email` → msg; `refund`, `payment` → pay; `deploy`, `kubectl` → cloud; `write_file`, `delete` → fs_write; `fetch`, `browse`, `web_search` → net; `secret`, `credential` → secrets.
  - **Why only possible:** a name states intent, not capability.
  - **Cited from:** the examples in OWASP LLM06 and this ADR.
- **(d) Built-in tools of agent CLIs. Possible.**
  - **What it covers:** a coding-agent CLI launched in CI or a script (ADR-0016, ADR-0017) gets `builtin` tools for shell, file edits and web fetch, as its documentation lists them. Claude Code's permissions page lists "Bash commands", "File modification" and "Web fetch".
  - **Why only possible:** the flags that grant them vary by launch.
  - **Where they go:** built-in tools are added to the inventory agent, not to the detector's finding. The benchmark's `tools` attribute scores what detectors found (ADR-0021); adding policy-derived tools to findings lowered dev-2's `tools` rate in a trial run, so they are kept out of it.

**Unclassified tools.** A tool that matches nothing contributes `x = 0` and is counted in the risk output as `unclassified_tools`.
- **Why not "possible" for every class:** that would rank every unknown tool critical, so the score would say nothing.
- **The cost:** the score is a lower bound wherever tools are unclassified. The risk output says how many there are.

**Rejected:**
- Credential names as permission evidence, for example `AWS_ACCESS_KEY_ID` → cloud. Holding a credential is not the same as a tool using it, and the mapping is too coarse for v1. Credentials still appear in playbooks (ADR-0030).
- Model-based classification. §0.10 rules out LLM calls.

### O5. Approval gates `H`
`H = 1` when every high-impact class the agent holds (exec, secrets, msg, pay, cloud) is held only by gated tools. When it holds none, `H = 1` vacuously.
- **Why the vacuous case doesn't break the properties:** adding a high-impact class can only turn `H` from 1 to 0, so the score still never falls when evidence rises.
- **Gate signatures:** they live in `policy/risk/hitl.yaml`, each with a scope.
- **Tool-level gates:**
  - OpenAI Agents SDK, `needs_approval=True` on `function_tool`. Only the literal `True` counts: "provide an async function that decides per call" may approve everything.
  - LangGraph, a call to `interrupt()` inside the tool's own function. The docs: "pause before a critical action and ask for approval".
- **Agent-level gates:** LangGraph `interrupt_before` on `compile`, naming a node. The docs say static interrupts "are not recommended for human-in-the-loop workflows", but they do pause before the node. An agent-level gate covers all the agent's function tools.
- **Coding-agent CLIs in CI are never gated.** No human is there to answer a prompt.
- **The inventory:** `hitl.gates` lists what was found, as `<signature id>:<tool or *>`.
- Rejected: any gate anywhere means `H = 1`. One gated tool would damp an agent whose other tools run unchecked.

### O6. Owner `O`
`O = 1` when an owner is resolved.
- **The source in v1 is CODEOWNERS.** It follows GitHub's rules:
  - **Location:** the first file found in `.github/`, the repository root or `docs/`, in that order.
  - **Matching:** gitignore-like patterns, where "the last matching pattern takes the most precedence".
  - **Unsupported syntax:** `!` negation and `[ ]` ranges are not supported.
  - **A line that doesn't parse** is skipped.
  - **A matching pattern with no owners** means no owner.
- **The value:** the owners of the agent's first location, sorted and joined with a space. `owner.source = codeowners`.
- **Limits:** the file is read under the usual file-size limit (GitHub's own limit is 3 MB). Whether a listed user or team exists or has write access cannot be checked offline, so an owner is "resolved", not verified.
- **Manifest owners:** `orthrus manifest verify` already compares a manifest's declared owner with the scanned one (ADR-0025). The manifest's owner is not used to score, because the score is computed from the scan alone.

### O7. Where scoring runs
- **(a) `orthrus scan` scores every agent and writes `risk` into the inventory. `orthrus risk INVENTORY.json` rescores an existing inventory and writes a risk report. Chosen.** Both use one function and the same policy.
  - The report is `schemas/risk-v1.schema.json`. Per agent it holds the score, the band, each factor as an exact fraction string, `unclassified_tools`, and the policy versions used.
  - SARIF levels follow the band (ADR-0023).
- **Exit codes.** `--fail-on BAND` makes `risk` and `scan` exit 1 when any agent is at or above that band.
  - It is opt-in, so existing pipelines keep exit 0. ADR-0023's promise of exit 1 for findings is met this way.
- **`--as-of`.** The score does not depend on the date. `risk` accepts `--as-of` (§3.4) only to stamp the report.
- (b) Scoring only in `orthrus risk`. Rejected: SARIF and the HTML report would keep showing "not scored".

### O8. Measuring the inputs
No benchmark labels yet assess `permission_classes` (ADR-0007).
- **Withdrawn (operator, 2026-12-29), before any fresh-set labelling:** permission classes are **not** labelled on the fresh set, to keep the labeller's task small. The fresh-set labelling prompt tells the labeller never to include `permission_classes` (ADR-0037 O5). The risk score's inputs therefore stay unvalidated against labels, and the README's Limitations section says so.
- *Superseded:* **Operator decision (2026-12-14):** permission classes are labelled on the Phase 13 fresh set, before any scan of it.
  - The labelling uses the same independent labeller process as the set's other attributes (ADR-0002, ADR-0003 Amendment A2).
  - The labels name classes from this taxonomy's seven classes, not from what the classifier can see (§0.11: labels describe ground truth).
  - They are committed alone, with the set's other labels, before any scan (§0.11, label commits are a mid-phase stop).
  - The results are reported **next to the release gate and outside it**. They add no gate condition to ADR-0003.
- **Why not the dev sets now:** relabelling them would edit labels the labeller wrote. Those sets have also already been scanned, so the classifier's output would precede its labels.

Until labels exist, the README keeps the limitation that the score's inputs are unvalidated.

## Decision

- O1(a) weights, O2 `η = ½`, `ω = ¼`, and §6's `A`.
- O3 bands and serialisation.
- O4 the four evidence kinds, in `policy/risk/permission_taxonomy.yaml`.
- O5 tool-level and agent-level gates, in `policy/risk/hitl.yaml`.
- O6 CODEOWNERS owners.
- O7 scoring in `scan` and `risk`, with opt-in `--fail-on`.
- O8 permission classes labelled on the Phase 13 fresh set by the independent labeller process, before any scan; reported next to the release gate, outside it (operator, 2026-12-14). **Withdrawn by the operator on 2026-12-29**, before any fresh-set labelling: no permission-class labels.

Weights live in `policy/risk/weights.yaml`, each with its source.

**Tests:**
- S9 property tests (§6): monotone in permissions, a gate never raises the score, resolving the owner never raises it, the score stays in `[0, 100]`, and no permissions scores 0.
- Mutation M11 drops the gate term.

## Consequences

- **What the score is:** a ranking aid built from static evidence. It is not a measure of harm. A tool whose body is in another file, an unknown MCP server or a remote one, and dynamic tool lists all lower the score. `unclassified_tools` shows how much of the score rests on missing evidence.
- **Changes in the scan output:**
  - every agent gets `risk`;
  - tools get `permission_classes`;
  - owners appear where CODEOWNERS covers a location;
  - SARIF levels now vary by band.

  Golden files change once.
- **The weights can move without code changes,** because they are policy. Each change is a policy-version bump, recorded in every output.

## Sources

- BUILD_PROMPT §6 (risk model), §9 S9 and M11, §10 Phase 9.
- OWASP Top 10 for LLM Applications, LLM06:2025 Excessive Agency (description; "excessive functionality; excessive permissions; excessive autonomy"; mitigations 2, 3, 4, 6): https://raw.githubusercontent.com/OWASP/www-project-top-10-for-large-language-model-applications/main/2_0_vulns/LLM06_ExcessiveAgency.md (accessed 2026-12-14). The genai.owasp.org page refused automated access on that date.
- MITRE CWE-250, Execution with Unnecessary Privileges (CWE 5.0; alternate term "Excessive Agency"): https://cwe.mitre.org/data/definitions/250.html (accessed 2026-12-14).
- MCP reference servers: https://raw.githubusercontent.com/modelcontextprotocol/servers/main/README.md; Filesystem, Fetch and Git server READMEs under `src/filesystem`, `src/fetch`, `src/git` of the same repository (accessed 2026-12-14).
- LangGraph interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts (accessed 2026-12-14).
- OpenAI Agents SDK, human-in-the-loop (`needs_approval`): https://openai.github.io/openai-agents-python/human_in_the_loop/ (accessed 2026-12-14).
- Claude Code, configure permissions (tool types needing approval; permission modes): https://code.claude.com/docs/en/permissions (accessed 2026-12-14).
- GitHub Docs, About code owners (locations, precedence, syntax limits, size limit): https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners (accessed 2026-12-14).
- ADR-0002 (labels), ADR-0007 (attributes not assessed), ADR-0010 (autonomy), ADR-0016 and ADR-0017 (agent CLIs), ADR-0023 (SARIF levels), ADR-0025 (manifest owner).

## Status

Accepted, 2026-12-14 (Phase 9). Amended 2026-12-29: O8's permission-class labelling withdrawn by the operator.

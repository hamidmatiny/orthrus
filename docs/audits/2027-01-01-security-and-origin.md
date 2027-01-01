# Security and origin audit (operator request, 2027-01-01)

Read-only audit. The only change it made is the one the operator allowed in advance: a test that fails if a scan executes anything (`tests/security/test_no_execution.py`), with its breaks E1454–E1458. The operator then approved hardening items H1 and H2 (done in ADR-0051) and replaced H3 with a telemetry check of ruff and uv; see the end of this report. Sections 1–5 describe the code as audited, before ADR-0051.

## 1. No corpus code ever runs

**Conclusion.** Every scan of dev, dev-2, dev3, the holdouts and the author corpora is static. Corpus files are read as bytes and parsed into syntax trees. No import, exec, subprocess, notebook kernel or build tool is ever invoked on them: not in the product, the bench, the tests or CI.

**Product (`src/`).**
- `src/` contains no `subprocess`, `os.system`, `os.exec*`, `exec(`, `eval(`, `runpy`, `__import__` or `importlib` call. The single `importlib` use is `importlib.metadata.version` for ORTHRUS's own version (`src/orthrus/__init__.py:3`).
- The walk reads regular files under the root in sorted order, never enters symlinked directories, and skips files over the size limit (`src/orthrus/safety/paths.py:59`).
- Python is read with `ast.parse` (`src/orthrus/discover/static/python_front.py:605`). That compiles to a tree and never executes.
- TypeScript, JavaScript, Go, Java and C# are read with tree-sitter (`src/orthrus/discover/static/ts_front.py:1279`).
- Notebooks are read as JSON. Code cells are checked with `ast.parse` and never run (`src/orthrus/discover/static/notebook.py:135–169`). No kernel or `nbconvert` is used.
- YAML is read with ruamel's safe loader (`src/orthrus/safety/limits.py:164`), or its round-trip loader (`:251`), which builds only comment-keeping containers. JSON is read with `json.loads` under duplicate-key and constant checks (`src/orthrus/safety/limits.py:146–155`).
- Shell text in CI steps and scripts is tokenised by ORTHRUS's own reader (`src/orthrus/discover/static/shell.py`), never run.

**Bench (`bench/`).**
- `bench/scorer/run_dev.py` calls `scan()` in-process on each corpus.
- Its only subprocess is `git status` on the labelled directories (`bench/scorer/run_dev.py:105–123`); see the hardening item H1.
- `bench/scoring_runs.py`, `bench/freeze.py` and `bench/history.py` run `git` on this repository only.
- `bench/corpora.py` downloads tarballs and extracts them through `safe_extract` (`bench/corpora.py:156`, `src/orthrus/safety/archives.py`). That function rejects absolute members, escaping links and nested archives past the limit, and it executes nothing.

**Scripts.**
- `scripts/mutation.py` and `scripts/test_evidence.py` run pytest on copies of this repository.
- `scripts/select_holdout.py` runs `gh api` for repository metadata.
- `scripts/check_image.py` runs `docker` and `orthrus scan bench/dev`, which is the same static scan inside the container.
- None of them runs a corpus file.

**CI (`.github/workflows/`).**
- `ci.yml` runs `uv sync --locked`, `make fetch-corpora` (download and extract as above), `make lint`, `make typecheck`, `make cov` and `make mutation`, then builds and checks the image.
- `action-test.yml` runs the ORTHRUS action on this repository.
- `codeql.yml` runs CodeQL's analysis of ORTHRUS's own code.
- No workflow, Makefile target or script names npm, pnpm, yarn, mvn, gradle, `go build`, `go run`, `go generate`, cargo, dotnet, jupyter, nbconvert or `pip install` of a corpus.

**New test (allowed in advance): `tests/security/test_no_execution.py`.**
- It scans a corpus whose files would each write a marker file if imported, run, installed, built or executed as a notebook: module code, `pkg/__init__.py`, `conftest.py`, `setup.py`, `sitecustomize.py`, `usercustomize.py`, a `.pth` file, `__main__.py`, a shell script, a Makefile, npm `postinstall`, `index.js`, `build.gradle`, `//go:generate`, a notebook code cell and a workflow `run:` step.
- It asserts three things: no marker exists; a PEP 578 audit hook saw no `exec` of code compiled from a file under the root and no process start (`subprocess.Popen`, `os.system`, `os.exec*`, `os.posix_spawn`, `os.spawn*`, `os.fork`); and the framework agent in `agent.py` was still found, so the files were read.
- Breaks:
  - E1454: the Python reader executes what it parses.
  - E1455: the notebook reader executes each cell it keeps.
  - E1456: a scan runs the corpus's shell script.
  - E1457: code compiled under a corpus file name is executed; only the audit hook catches it.
  - E1458: a scan starts a process; only the audit hook catches it.
- Each break fails the test.

## 2. No model calls

**Conclusion.** The product, the bench, the tests and CI make no network call to any model API, Chinese or otherwise. No model SDK is a dependency.

Every outbound network call the codebase can make:

| Where | Call | To | Why | Gate |
|---|---|---|---|---|
| `src/orthrus/discover/runtime/wellknown.py:156–163` (`orthrus probe wellknown`) | HTTP(S) GET | origins the user lists | fetch well-known agent cards (ADR-0034) | deny by default: exact origins from an allowlist file the user passes; none probed without it (`:86–97`); redirects off the allowlist are refused (`:254`) |
| `bench/corpora.py:137` (`make fetch-corpora`, CI) | HTTPS GET | `https://codeload.github.com/` only (`:36`) | download pinned corpus tarballs | URL prefix fixed; tree verified by SHA-256 after extraction (`:197`) |
| `scripts/select_holdout.py:519` | HTTPS GET | `https://codeload.github.com/{repo}/tar.gz/{sha}` | size and hash a candidate tarball when drawing a set | operator-run only |
| `scripts/select_holdout.py:409` (and the draw scripts that use it) | `gh api` | api.github.com | repository metadata, licences | operator-run only |
| `scripts/check_image.py:47` | `docker` | registries named by the Dockerfile's digest-pinned base | build and check the image | local or CI |
| CI runner (`ci.yml`, `codeql.yml`, `release.yml`, `action-test.yml`) | Actions, `uv sync` | github.com, PyPI via uv, the container registry of the pinned base image, Sigstore and GitHub attestations (release only) | build, test, CodeQL, SBOM, provenance | Actions pinned by SHA (`tests/test_pins.py`) |

**Dependency code that can reach the network but is not used by ORTHRUS.**
- `jsonschema` fetches unknown remote `$ref` targets by default (`jsonschema/validators.py:109`).
  - Every `$ref` committed in `schemas/` and `policy/` is local, with no `http(s)` target.
  - The vendored CycloneDX and SARIF schemas load into an explicit `referencing.Registry` of pinned files (`src/orthrus/report/schemas.py:65–74`), and `tests/report/test_vendor_schemas.py::test_sibling_refs_resolve_from_vendored_files_only` covers that.
  - See hardening item H2.
- Dev tools:
  - pytest's optional `--pastebin` (never used);
  - hypothesis's GitHub-artifacts database (not configured);
  - coverage's and pytest-cov's hostname lookups (local, no traffic);
  - mypy's local IPC socket;
  - pygments' maintainer scripts for regenerating builtin lists, which aren't imported at runtime.

**The Gemini labelling path (ADR-0041 O3).** `bench/label_bot.py` is specified, with the key only from `GEMINI_API_KEY` and nothing sent without `--send`. It is **not in the repository**: no file and no call exist. If it is built, it will be the only model-API call path. It is operator-run, and it is US-hosted (Google).

## 3. Dependencies

The runtime and dev dependencies in `uv.lock` total 49 packages. 47 are installed on this machine. `colorama` installs only on Windows, and `hatchling` is build-time only.

- **Licence and maintainer** come from each installed package's own metadata (`importlib.metadata`), which is verifiable locally. The full table is in `~/.cache/orthrus/audit-deps.tsv` and summarised below.
- **Country is unknown for every package.** Package metadata doesn't state it, and no source was consulted. It is not guessed.

| Package | Licence (metadata) | Maintainer (metadata) | Runtime or dev |
|---|---|---|---|
| cryptography | Apache-2.0 OR BSD-3-Clause | Python Cryptographic Authority | runtime |
| cffi, pycparser | MIT-0; BSD-3-Clause | Armin Rigo and Maciej Fijalkowski; Eli Bendersky | runtime (via cryptography) |
| jinja2, markupsafe | BSD-3-Clause | Pallets | runtime |
| jsonschema, jsonschema-specifications, referencing, rpds-py | MIT | Julian Berman | runtime |
| attrs | MIT | Hynek Schlawack | runtime (via jsonschema) |
| python-hcl2 | MIT | Amplify Education | runtime |
| lark | MIT | Erez Shinan | runtime (via python-hcl2) |
| regex | Apache-2.0 AND CNRI-Python | Matthew Barnett | runtime (via python-hcl2) |
| ruamel.yaml | MIT | Anthon van der Neut | runtime |
| tree-sitter and its grammars (c-sharp, go, java, javascript, typescript) | MIT | Max Brunsfeld; Ayman Nadeem (java) | runtime |
| typer, annotated-doc | MIT | Sebastián Ramírez | runtime |
| rich, markdown-it-py, mdurl, pygments, shellingham | MIT; MIT; MIT; BSD-2-Clause; ISC | Will McGugan; Chris Sewell; Taneli Hukkinen; Georg Brandl; Tzu-ping Chung | runtime (via typer) |
| typing_extensions | PSF-2.0 | Python core developers (metadata names Guido van Rossum and others) | runtime |
| pytest, pluggy, iniconfig, pytest-cov | MIT | pytest-dev (metadata names) | dev |
| coverage | Apache-2.0 | Ned Batchelder | dev |
| hypothesis, sortedcontainers | MPL-2.0; Apache-2.0 | David R. MacIver and Zac Hatfield-Dodds; Grant Jenks | dev |
| mypy, mypy_extensions, librt, ast_serialize, types-jsonschema, pathspec | MIT; Apache-2.0 (types); MPL-2.0 (pathspec) | Jukka Lehtosalo / the mypy developers; typeshed; Caleb P. Burns | dev |
| pydantic, pydantic_core, typing-inspection, annotated-types | MIT | Samuel Colvin; Victorien Plot; Adrian Garcia Badaracco | dev (via the tooling) |
| ruff | MIT | Astral Software Inc. | dev |
| packaging | Apache-2.0 OR BSD-2-Clause | Donald Stufft (PyPA) | dev |

**GitHub Actions (pinned by SHA):**

| Action | Publisher |
|---|---|
| `actions/checkout`, `actions/cache`, `actions/attest-build-provenance` | GitHub |
| `github/codeql-action` | GitHub |
| `astral-sh/setup-uv` | Astral |
| `docker/setup-qemu-action`, `setup-buildx-action`, `login-action`, `build-push-action` | Docker |
| `anchore/sbom-action` | Anchore |

Country is unknown for each; it isn't stated in the action metadata.

**Flags.**
- **A company in a country of concern:** none identified from metadata. Country is unknown for every package and action, so that question stays open until sourced.
- **Telemetry:**
  - The installed Python code was searched for network imports. Every hit is listed in section 2, and none sends usage data.
  - ruff ships a compiled binary and `uv` is not a Python package here, so neither was covered by that search. Their own docs were read instead (H3, 2027-01-01; versions here: ruff 0.17.6, uv 0.11.26):
    - **ruff:** the docs home page, the FAQ and the repository README say nothing about telemetry, analytics or usage data. So the docs make no telemetry claim either way. That doesn't show ruff sends nothing; it is still unknown from the binary's side.
    - **uv:** the docs home page and the settings and environment-variable references say nothing about telemetry, and document no `UV_NO_TELEMETRY`. Those two reference pages were long: roughly their first 40,000 characters were read verbatim, and the rest only through a summary. So the absence there is less certain.
    - **uv's one documented network check beyond the index:** the environment reference documents `UV_MALWARE_CHECK`, "a lightweight check against the OSV database for known malware advisories after every lockfile sync". The same entry says both "Set to `1` to enable" and "Set this variable to `0` to opt out", so its default isn't clear from the docs. It sends package names to OSV, not usage data.
- **Model weights or model SDKs:** none.
  - No installed package is a model SDK (openai, anthropic, google-genai, dashscope, zhipuai, qianfan and others were searched for by name).
  - No model-weight file (`.safetensors`, `.gguf`, `.onnx`, `.pt`, `.pth`, `.ckpt`, or large `.bin`) is installed.
  - The only installed file over 20 MB is mypy's compiled extension.

## 4. Corpora and labels

- **No corpus repository's code is committed.**
  - dev-2, dev3, the OSS holdout, author-dev and author-holdout track only `labels.yaml`, manifests, seeds, candidate lists, walk logs and labeller reports.
  - Corpora are fetched into `~/.cache/orthrus/corpora/`, outside the repository, and verified by `tree_sha256`.
  - `bench/dev/` is hand-written fixtures. `bench/synthetic_holdout/` and `bench/runtime/` are generated by this repository's own scripts.
- **Anchors are short single lines.** Every anchor in every tracked `labels.yaml` is a single line. The longest is 103 characters (dev-2). The holdouts were counted only for length and line breaks: no per-file results were read.
- **Dev-set repositories that name a Chinese model family in code or config.**
  - This is a case-insensitive text match in code and config files of the cached trees. Markdown and other prose were left out. No detector ran.
  - A match means the name appears, not that it is called or launched. Facts only.

| Set | Repository | Family | Files (up to three, then a count) |
|---|---|---|---|
| dev-2 | leestott/agentframework--foundrylocal | Qwen | `.env.example`, `src/app/__main__.py`, `src/app/foundry_boot.py` (+2) |
| dev-2 | GenSI-THUAIR/FLEX | DeepSeek; GLM; Qwen | `test_flex.py`; `test_aime.py`; `utils/test_api_connection.py` (+1) |
| dev-2 | cagataycali/strands-mlx | Qwen | `agent.py`, `.github/workflows/agent.yml`, `.github/ISSUE_TEMPLATE/bug_report.yml` (+26) |
| dev-2 | hexinfo/dat | DeepSeek; Qwen | `dat-llms/.../OpenAiChatModelFactory.java`, `.../OllamaChatModelFactory.java` |
| dev-2 | elbruno/mafclaw | Qwen | `session-04/samples/70-foundry-local/Program.cs`, `.../71-foundry-local-agent/Program.cs` |
| dev-2 | Zhu1Li/li-code | DeepSeek | `.licode/config.example.yaml`, `harbor/swebench_live/run_claudecode.py` (+6) |
| dev-2 | ruanrongman/IntelliConnect | DeepSeek; GLM; MiniMax; Qwen | `utility/ai/llm/DeepSeek.java` (+11); `utility/ai/llm/Glm.java` (+4); `voice/TTS/MiniMaxTtsService.java`; `config/DashScopeEndpointConfig.java` (+23) |
| dev-2 | travisjeffery/radar | GLM | `acr_fireworks.go`, `cmd/radar-gh/comment.go` (+7) |
| dev-2 | wangxijie001/yoji | DeepSeek; GLM; Kimi; Qwen | `src/main/agent/index.ts` (+7); `pages/modal-set/ModaSet.tsx`; same; `src/main/agent/index.ts` (+3) |
| dev-2 | antvis/AVA | DeepSeek; GLM | `.env.example`, `site/ai/ui/ModelConfig.tsx` (+4); `evals/reports/*glm-5.1*.json` (+12) |
| dev-2 | cdayAI/Agent-Shield | DeepSeek | `src/mcp-guard.js` |
| dev-2 | OpenCoworkAI/open-codesign | DeepSeek; GLM; Kimi; MiniMax; Qwen | `.github/scripts/deepseek-*.mjs` (+44); `apps/desktop/src/main/connection-ipc.ts` (+19); `web-research-network.ts` (+7); `packages/core/src/index.ts` (+3); `connection-ipc.test.ts` (+16) |
| dev3 | kongxiaoan/kdev | DeepSeek | `packages/cli/src/index.ts`, `packages/cli/src/mcp/clients.ts` (+1) |
| dev3 | c362305404-dot/wechat-group-ai | DeepSeek; GLM; Kimi; Qwen | `llm_client.py`, `server.py`, `config.example.json` |
| dev3 | pidifa/code-trace-tree-jetbrains | Kimi; Qwen | `main/src/main/kotlin/.../skill/AgentSkill.kt` |
| dev3 | Derek-yyang/mathmover | DeepSeek; GLM | `math-mover-next/app/page.tsx` (+25); `scripts/verify-provider-model-sync.mjs` (+1) |
| dev3 | alkhatibdev/dpolens | Qwen | `evals/trigger/container/qwen-code/run-task.sh` (+3) |
| dev3 | solid-shuwen/shuttleslide | DeepSeek; GLM; Qwen | `src/shuttleslide/agent/__init__.py` (+7); same (+5); `src/shuttleslide/agent/llm/client.py` |
| author-dev | hamidmatiny/MERIDIAN | DeepSeek; Qwen | `src/meridian/llm/family.py`; `.env.example` (+23) |
| dev (fixtures) | this repository | Qwen | `bench/dev/python/scripts/qwen_chat.sh`, `qwen_review.sh`, `qwen_session.sh` (Qwen Code CLI fixtures, ADR-0045) |

- No dev-set repository matched Baichuan, Yi/01.AI or ERNIE.
- The search's patterns and script are in the scratchpad, and its output is in `~/.cache/orthrus/audit-cn-models.txt`.

## 5. Secrets

- Every tracked file was searched for credential-shaped strings: OpenAI and Anthropic keys, AWS access keys, GitHub tokens, Google API keys, Slack tokens, PEM private keys, JWTs, Hugging Face and GitLab tokens.
- There were 11 matches, in 3 files. All are false matches: repository names in `bench/dev3/candidates.json` and `bench/oss_holdout/candidates.json` contain `…risk-…` or `Task-`, and `schemas/vendor/spdx.schema.json` contains `Asterisk-…`.
- No key, token or credential value from any corpus appears in labels, results, logs or fixtures.
- Labels record credential *names* only (`credential_refs`, for example `OPENAI_API_KEY`). The scanner reports names and never values (§9.1).
- Local logs under `~/.cache/orthrus/` weren't part of the repository search.

## Hardening items (operator decisions, 2027-01-01)

- **H1 (done; ADR-0051).**
  - **The risk:** `run_dev` ran `git -C <corpus root> status` on each corpus root, including cached trees outside the repository. A `.git/config` inside a corpus could set `core.fsmonitor`, which git runs as a command. That was checked in a scratch directory.
  - **Safe until now only by luck:** no cached tree held a `.git` (none of 160), and `safe_extract` did not reject a `.git` member by name.
  - **Done:**
    - Git now runs only from the bench's own repository, with the corpus paths as pathspecs, and never inside a tree outside it.
    - It runs with system and global config off, fsmonitor off and hooks pointed at the null device.
    - Corpus extraction refuses any `.git` member, in any letter case.
  - **Tests:** `tests/security/test_no_git_in_corpus.py`, which plants a `.git/config` with `core.fsmonitor`. Breaks E1459–E1467 and E1470.
- **H2 (done; ADR-0051).**
  - **Done:** every JSON Schema validator in `src/` and `bench/` is built by `orthrus.safety.validators.local_validator`, whose registry refuses every URI. A remote `$ref` fails validation, and nothing is fetched.
  - **Tests:** `tests/security/test_no_remote_refs.py`, including a guard test against any other construction site. Breaks E1468, E1469 and E1471.
- **H3 (country sourcing dropped by the operator).**
  - The ruff and uv telemetry check is in section 3.
  - Countries stay unknown.

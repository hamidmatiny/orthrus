# ORTHRUS threat model

Status: Phase 0 draft, 2026-12-06. Revisit at each phase that adds an input surface or a side effect (Phases 3, 7, 8, 9, 10, 12).

## 1. What ORTHRUS is, for this analysis

A local CLI, also packaged as a container image and a GitHub Action (ADR-0036), that reads repositories, configs, IaC, archives, logs, manifests and tlogs; writes reports to an output directory; and, only when given an explicit allowlist, (a) edits allowlisted local config files (`cutoff --apply`), (b) reads allowlisted log files (`runtime ingest`), and (c) sends allowlisted HTTP GETs and DNS lookups (`probe wellknown`). It makes no LLM or paid-API calls and never uses discovered credentials.

## 2. Assets

| ID | Asset | Why it matters |
|---|---|---|
| AS1 | Secret values present in scanned inputs (API keys in env blocks, `.env`, k8s Secrets, CI files) | ORTHRUS sees them by design; leaking them through reports turns an inventory tool into an exfiltration channel |
| AS2 | Integrity of the inventory and reports | Operators act on them; a hidden agent or a fake "all clear" is the core failure |
| AS3 | Manifest signing private keys | Forged manifests would make unverified agents look verified |
| AS4 | Integrity of the tamper-evident log and its checkpoints | It is the evidence trail for incidents and cut-offs |
| AS5 | The operator's machine and local config files | `cutoff --apply` writes to them |
| AS6 | Third-party hosts reachable by `probe` | Probing must not become scanning or abuse |
| AS7 | Benchmark integrity (labels, holdout seal, ledger) | Accuracy claims depend on it |
| AS8 | ORTHRUS's own supply chain (dependencies, Actions, base images, release artefacts) | A compromised build ships to every user |

## 3. Adversaries and trust boundaries

| ID | Adversary | Controls | Trust boundary crossed |
|---|---|---|---|
| AD1 | Author of a scanned repository (attacker-controlled repo) | Every file ORTHRUS parses in that repo | Scan root → parsers |
| AD2 | Producer of logs fed to `runtime ingest` (anyone who can make the proxy/DNS server log a line) | Log line content, size, encoding | Log files → parsers |
| AD3 | Author of a manifest or tlog file given to `verify` | Whole file content, keys referenced | Manifest/tlog → verifier |
| AD4 | Author of a malicious or sloppy allowlist (or someone who can edit it) | `orthrus.allow.yaml` | Allowlist → side-effecting commands |
| AD5 | Operator of a probed host | HTTP responses, redirects, DNS answers | Network → probe |
| AD6 | Someone wanting to hide an agent from ORTHRUS (an insider or a rogue agent itself) | Repo layout, naming, dynamic assembly, log suppression | — (evasion rather than exploitation) |
| AD7 | Supply-chain attacker | A dependency, an Action, a base image | Build → users |
| AD8 | ORTHRUS itself, misused | — | Tool as an exfiltration or attack aid |

## 4. Threats and mitigations

Mitigations reference the standing rules (§0.8 hostile input, §0.9 supply chain, §0.10 defensive use) and the security tests S1–S10 with their mutations (spec §9).

### 4.1 Attacker-controlled repositories (AD1)

| Threat | Mitigation | Rule / test |
|---|---|---|
| Resource exhaustion: huge files, millions of files, deep trees, zip bombs, nested archives, billion-laughs YAML, deep JSON | Limits in `policy/limits.yaml` (file size, total bytes, file count, depth, archive nesting, decompression ratio, YAML aliases, JSON depth); each limit enforced before or during parsing; breach exits 3 | §0.8; S5, M07 |
| Path traversal and symlink escape (`../`, absolute archive members, symlinks pointing outside the root) | Resolve every path; reject `..`, absolute members and escaping symlinks; never follow symlinks out of the scan root | §0.8; S2 (path parts), M03 |
| Code execution through parsing | Safe parsers only (`ruamel` safe, `json`, `tomllib`, `ast`, tree-sitter); no `eval`, no pickle, no `shell=True`; ORTHRUS never imports, runs or builds scanned code | §0.8 |
| HTML/script injection into reports via agent names, tool names, descriptions | Jinja2 autoescape, strict CSP, no external URLs, no inline JS | §0.8; S6, M08 |
| Terminal escape injection in CLI output | Control characters in untrusted strings escaped in text/Markdown output (Phase 6 test) | §0.8 |
| Planted secrets designed to be echoed | Values never enter `Finding` objects; only reference names and `inline_secret_present`; canary tests across all formats, verbose logs and forced error paths, including hashed/truncated forms | §0.10, §0.8; S1, M01 |
| Determinism attacks (inputs that make output order depend on hash seeds) | Sorted serialisation, JCS, no set iteration; golden tests in fresh processes | §0.7; S7, M09 |
| Evasion: agents assembled dynamically, unusual frameworks, obfuscated imports | Not fully mitigable statically. Detectors key on semantic signals with alias tracking; runtime reconciliation (Phase 10) surfaces shadow agents; Limitations section states the gap | ADR-0001 D1; README Limitations |

### 4.2 Attacker-controlled logs (AD2)

| Threat | Mitigation | Rule / test |
|---|---|---|
| Oversized lines, binary junk, invalid UTF-8 | Max log line length; lines over the limit are counted and skipped (not truncated into a misleading parse); decoding with explicit error handling | §0.8; S5 |
| Hostname spoofing to fake or hide LLM traffic (IDN homographs, trailing dots, case tricks, suffix confusion like `api.openai.com.evil.example`) | IDN normalisation (UTS-46), trailing-dot stripping, lower-casing, label-wise suffix matching against `policy/endpoints/llm_api.yaml` | §0.8; S2 |
| Log forging to frame a benign workload as a shadow agent | Runtime findings carry evidence and source; reconcile reports evidence, never acts on it; ORTHRUS does not cut off on runtime evidence alone | §0.10 |
| Reading logs the user did not intend | `runtime ingest` requires `--allow` and reads only listed paths | §0.10; S2, M02, M116, M117 |
| Probing hosts the user did not intend | `probe wellknown` requires `--allow` and requests only the exact origins under `hosts:`. A redirect is followed only to an allowlisted origin, so a hostile server cannot send the probe elsewhere | §0.10; S2, M118, M119; ADR-0034 O3 |
| The probe leaks credentials or does more than read | GET only, with exactly `Host`, `User-Agent` and `Accept`. No `Authorization`, no cookies (a `Set-Cookie` is never sent back), no proxy from the environment; a timeout, a body cap and a minimum interval between requests | §0.10; S2, M120; ADR-0034 O4 |
| A hostile card or server floods or corrupts the report | Body cap and JSON depth limit; only the card's name and version are echoed, and only if printable and short; the body is recorded by SHA-256 | §0.8; S5; ADR-0034 O4 |
| Probed name resolves to an unexpected address (DNS rebinding) | Not prevented: the allowlist limits names, not addresses. Documented | ADR-0034 Consequences |

### 4.3 Attacker-controlled manifests and tlogs (AD3)

| Threat | Mitigation | Rule / test |
|---|---|---|
| Forged or altered manifest | Ed25519 signature over a DSSE-style envelope of the JCS payload; verify against operator-supplied trusted keys only, never keys embedded in the manifest | §0.10; S4, M06 |
| Valid signature, wrong deployment (stale or swapped config) | Verify also re-scans and compares declared config digests with what is deployed; mismatches reported per field; not self-attested alone (bill §2(a)(4)(C)) | S4, M06 |
| Tlog edit, deletion, reorder, truncation before last checkpoint, bad checkpoint signature | Hash chain with `prev` links and `seq`; signed checkpoints; verify reports first failing index and class | S3, M04, M05 |
| Tail truncation after the last checkpoint | **Not detectable** without external publication of checkpoints; documented in Limitations; checkpoint publication is an operator choice | README Limitations |
| Malformed JSON in tlog/manifest to crash or exhaust the verifier | JSON depth and size limits; schema validation before semantic checks | §0.8; S5 |
| A tampered log yields a clean incident report | `incident` verifies the log first, scans only the intact prefix, puts the verification result first in the report and exits 1 on a failure; each finding says whether a verified checkpoint covers it | S3, M122, M123; ADR-0035 O4 |
| A forged, expired or swapped manifest hides scope creep | Manifests are checked against `--manifest-trust`, separate from the log's checkpoint keys; any failure, or two manifests for one agent, refuses the run | S4, M124; S2, M127; ADR-0035 O1 |
| Log strings inject Markdown or HTML into an incident report | Every log string goes through the ADR-0024 Markdown escaping; attribute values are never copied | S6, M125; ADR-0035 O6 |
| An agent that does not log, or logs falsely, evades the incident rules | **Not detectable** by rules over the log; the report says it covers only what was logged | README Limitations |

### 4.4 Malicious or careless allowlist (AD4)

| Threat | Mitigation | Rule / test |
|---|---|---|
| Allowlist widens scope (wildcards like `*`, `/`, `~`, `*.com`) | File entries are exact paths: any `*`, `?` or `[` invalidates the whole allowlist; entries must be regular files inside `--root`. Host entries are exact origins: any `*` or `?`, or an entry that is not `scheme://host[:port]`, invalidates the allowlist | §0.10; S2, M121; ADR-0030 O4, ADR-0034 O3 |
| Allowlist entry escapes via symlink or `..` | Both paths go through `resolve_within` (no `..`, no absolute paths, no symlink leaving the root); a target or entry that is itself a symlink is refused; membership is by file identity (`samefile`) | S2, M02, M03 |
| Case/Unicode tricks to match unintended targets | Paths are compared by file identity, not text, so two spellings match only if the file system says they are one file (case-insensitive or normalising file systems included). Host entries are compared after lower-casing, trailing-dot removal, IDN to A-label and an explicit default port, so a homograph is a different origin | S2; ADR-0030 O4, ADR-0034 O3 |
| Empty or missing allowlist | Deny: do nothing, explain, exit 2 | §0.10; S2 |
| `cutoff --apply` corrupts a config | Byte-for-byte backup before edit, checked by SHA-256; atomic replace; recorded in the tlog; idempotent; `--revert` restores only if the file is unchanged since, tested by round trip | ADR-0030 O5; `tests/risk/test_cli_risk.py` |
| A crafted name in scanned code turns a printed playbook command into a different shell command (`x; rm -rf ~`) | A repository value enters a command only if it matches a plain-name pattern; otherwise a `<placeholder>` is printed | ADR-0030 O2; `tests/risk/test_playbook.py` |
| Allowlist used to point `probe` at internal services (SSRF-style) | GET only, no auth headers, no cookies, timeouts, size caps, no redirects off-allowlist, rate limit; resolved IPs in private/loopback/link-local ranges refused unless the allowlist names them explicitly as IP literals | Phase 10 A4 |

### 4.5 Probed hosts (AD5)

| Threat | Mitigation |
|---|---|
| Huge or slow responses | Size cap and timeouts |
| Redirect to off-allowlist host | Redirects followed only if the target is allowlisted |
| DNS rebinding | Resolve once, connect to the resolved address, re-check against the allowlist and range rules |
| Hostile card content (HTML/script in names) | Same untrusted-string handling as repo input; S6 |

### 4.6 ORTHRUS as an exfiltration or attack risk (AD8)

| Threat | Mitigation | Rule / test |
|---|---|---|
| Reports leak secrets to wherever they are uploaded (CI artefacts, SARIF in code scanning) | Values never captured (D4 of ADR-0001); S1 canary tests on every format | §0.10; S1, M01 |
| Using discovered credentials | Permanently out of scope; no code path authenticates with discovered material; no network client in the static head | §0.10 |
| ORTHRUS used as a scanner of third-party infrastructure | `probe` is allowlist-only, GET-only, rate-limited; no port scanning, no fuzzing | §0.10 |
| Telemetry or phone-home | None. No network calls except allowlisted probes; container needs no network at runtime | §0.10; Phase 12 A1 |
| LLM calls leaking code to a provider | Zero LLM or paid-API calls in product and tests | Spec §2.2 |
| Wall-clock or environment leakage into outputs (absolute paths, usernames) | Relative paths only; clock only via `clock.py`; golden tests | §0.7; S8, M10 |

### 4.7 Supply chain (AD7)

| Threat | Mitigation | Rule / test |
|---|---|---|
| Compromised GitHub Action tag | Every `uses:` pinned by 40-char SHA with version comment; meta test | §0.9; S10, M12 |
| Compromised base image tag | Every image the Dockerfile pulls (`FROM`, `COPY --from=` and any `# syntax=` frontend) is pinned by digest; the Dockerfile has no syntax directive (ADR-0036 O2); meta test | §0.9; S10, M128–M130 |
| Compromised Python dependency | `uv.lock` with hashes; the image installs with `uv sync --locked` only (ADR-0036 O2); minimal dependencies (ADR-0001 O2); SBOM per release | §0.9; `tests/meta/test_packaging.py` |
| Script injection through Action inputs | Inputs reach the shell only as environment variables; a test fails on any `${{ … }}` inside a `run:` script of the Action or a workflow (ADR-0036 O4) | `tests/meta/test_packaging.py` |
| Container escape or tampering at runtime | The image runs as a non-root user and needs no network or writable root; CI runs it with `--read-only --network none --cap-drop ALL --security-opt no-new-privileges` and compares its output with a host scan (ADR-0036 O3) | `scripts/check_image.py` |
| Tampered release artefact | CycloneDX SBOM of the image (syft) and SLSA build provenance via GitHub artifact attestations, pushed with the image (ADR-0036 O5, O6) | §0.9 |
| Unreviewed publication | No publishing, tags or releases without the operator's explicit yes. `release.yml` runs only on manual dispatch, and its job waits for the required reviewer of the `release` environment (ADR-0036 O5) | §0.9; `tests/meta/test_packaging.py` |

### 4.8 Benchmark integrity (AS7)

| Threat | Mitigation | Rule |
|---|---|---|
| Labels fitted to tool output | Labels committed before the tool runs on the corpus; git-history test | §0.11 |
| Peeking at holdout | `make bench-holdout` refuses without `ORTHRUS_HOLDOUT_UNSEAL=<phase-id>`, one scoring per phase id, totals only in the ledger | §0.11 |
| Tampered holdout source | Pinned commit SHA and `tree_sha256` (SHA-256 over every extracted file's path and SHA-256), verified at fetch before the tree is used; refuse and delete on mismatch | §0.11; Phase 4 A2; ADR-0012 O12 |
| Biased labels | ADR-0002 rules, anchors, operator's 20-sample review | §0.11; ADR-0002 D8 |

## 5. Residual risks (accepted, documented)

- Static discovery cannot see dynamically assembled agents or code outside the scanned tree.
- Runtime discovery sees only the logs it is given; encrypted traffic without SNI or DNS logs is invisible.
- Tail truncation after the last checkpoint is undetectable without external checkpoint publication.
- Risk scores are heuristics, not measures of harm.
- A compromised operator machine defeats local signing keys; Sigstore keyless (optional) shifts but does not remove that trust.
- Well-known and DNS discovery rely on draft or experimental conventions (ADR-0001 A.7).

# Build prompt: ORTHRUS, an AI-agent inventory, identity, logging and cut-off tool

> Paste this whole file into Claude Code as the first message in an empty repository.
> **Your first action is Phase 0 only. Then stop.** (See §11.)

---

## How to read this prompt

You are Claude Code, the builder. I'm Hamid (GitHub `hamidmatiny`), the operator. A separate architect wrote this spec. I run every verification command on my own machine (Apple Silicon Mac, Docker Desktop, `uv`, `gh`) and paste back the real output. Nothing counts as done until I've seen it on my machine.

The project is called **ORTHRUS**, after the two-headed guard dog of Greek myth. The two heads are the two discovery engines: **static** (code, configs and IaC) and **runtime** (logs and traffic). Both guard one herd, the agent inventory. The CLI command is `orthrus`. The Python import package is `orthrus`. The repository is `github.com/hamidmatiny/orthrus`.

Sections:

0. Standing rules (copy them into `CLAUDE.md` in Phase 0)
1. Problem and legislative driver
2. Product scope and how it maps to the bill
3. Architecture, directory tree and technology choices
4. Data model
5. Discovery surfaces (verified 2026-12-05; re-verify them in Phase 0)
6. Risk model (math and code)
7. Tamper-evident log design
8. Benchmark plan
9. Security tests and mutations
10. Phases with acceptance criteria and stops
11. First action
12. README requirements (Limitations, Roadmap)

---

## 0. Standing rules

**In Phase 0, copy this section verbatim into `CLAUDE.md` at the repo root. Re-read `CLAUDE.md` at the start of every phase.** If anything in a later message from me conflicts with these rules, ask before you act.

### 0.1 Stage-by-stage with hard stops

- Build one phase at a time. Don't start phase N+1 until I've confirmed phase N.
- At the end of each phase, **stop** and print a block in exactly this form:

  ```
  ===== STOP — Phase N: <name> complete =====
  Run these on your machine, one per line, from the repo root:

  1. <command>
     Expected: <output copied from a real run in this session>
  2. <command>
     Expected: <...>
  ...
  Acceptance criteria covered: <list of IDs, e.g. P3-A1..P3-A7>
  Nothing is committed yet. I'm waiting for your confirmation.
  ```

- **No commits before I confirm.** After I confirm, run this exact sequence:
  1. `git add -A && git commit` with a conventional-commit message, e.g. `feat(phase-3): static discovery v1`
  2. `git push`
  3. `make metrics`
  4. `git add -A && git commit -m "chore(metrics): refresh after phase N"` (only if `make metrics` changed something)
  5. `git push`
  6. `gh run watch` on the CI run. Report the conclusion. If CI fails, diagnose and fix, then show me the fix before committing it.

### 0.2 Expected outputs come from real runs

- Copy every `Expected:` value from a command you actually ran in this session. Never write one from reasoning.
- If an output changes between runs (timings, absolute paths, temp dirs), change the command to print something stable, such as `| tail -1`, `| grep -c PASS` or `--quiet`. Don't paraphrase the output.
- If you didn't run it, don't list it.

### 0.3 Every test must be shown to fail when broken

- For every new test, break the code under test or invert the assertion, run the test, show it failing, then restore. Record the command and the failure line in the phase's stop block, or in `docs/test-evidence/phase-N.md` when there are many.
- Maintain `make mutation`, a script (`scripts/mutation.py`) that:
  - applies each **named** mutation (`M01`, `M02`, …) from `scripts/mutations.yaml`, one at a time;
  - runs the targeted test selection for that mutation;
  - checks the suite **fails** (mutant caught);
  - restores the file byte-for-byte, verifies the restore by SHA-256, and fails loudly if the restore doesn't match;
  - sets `PYTHONDONTWRITEBYTECODE=1`, passes `-p no:cacheprovider` to pytest and deletes `__pycache__` before each run, so a stale `.pyc` can't let a mutant survive;
  - prints results in **numeric order** (`M01`, `M02`, … `M10`, `M11`, using natural sort, not lexical), then a final line `mutations: <caught>/<total> caught`;
  - exits non-zero if any mutant survives.
- Every safety-critical check (§9) gets at least one mutation.

### 0.4 No invented numbers

- `make metrics` generates every number in `README.md` (tests, coverage, mutations caught, benchmark totals, detector counts, supported surfaces) from real runs. It writes them between `<!-- metrics:start -->` and `<!-- metrics:end -->` markers.
- A test fails if a digit appears inside the README's "Results" or "Status" sections outside the generated markers.
- Never type a number into docs by hand. If a number is needed and no command produces it, write a command that does.

### 0.5 ADRs first

- Record every non-trivial decision in `docs/adr/NNNN-<slug>.md` **before** the code it describes, in the same commit or an earlier one.
- ADR template: Context, Options considered (at least 2), Decision, Consequences, Sources (with access dates), Status.
- A test checks that every ADR has those headings and that ADR numbers are contiguous.

### 0.6 Policy as data

- Classification rules, detector signatures, endpoint lists, permission taxonomies, risk weights and bill mappings all live in versioned YAML under `policy/`.
- Each YAML file has a JSON Schema under `policy/schema/`. Validate at load time and fail closed: an invalid policy file means the tool refuses to run.
- **Every entry cites its source**: a URL plus the date you accessed it, or an ADR number. The schema makes `source` required. A test fails on any entry without one.
- Every policy file carries a `policy_version`, and every output records the policy versions it used.

### 0.7 Determinism

- No wall-clock reads in `src/` except in `src/orthrus/clock.py`, which only the CLI entry point and the log sidecar entry point may call. A test greps `src/` for `datetime.now`, `time.time`, `date.today`, `utcnow` and similar, and fails on any hit outside `clock.py`.
- Any scoring that depends on a date takes an explicit `--as-of YYYY-MM-DD`.
- The same inputs and the same policy produce **byte-identical** output. That means sorted keys, sorted collections, canonical JSON (RFC 8785 JCS) for anything hashed or signed, no set-iteration order, no `id()`, no unseeded randomness, and `Fraction` or `Decimal` instead of floats for anything that's scored and serialised.
- A golden test runs each output format twice and once in a fresh process, and compares SHA-256 values.

### 0.8 Hostile-input safety

- Treat everything the tool parses as untrusted: repos, configs, archives, logs, manifests and HTML inputs.
- HTML output: Jinja2 with `autoescape=True`, a strict CSP (`default-src 'none'; style-src 'sha256-…'; img-src data:`), no external URLs, no inline JS (or hash-pinned inline JS only).
- Limits, all in `policy/limits.yaml` and each tested:
  - max file size parsed;
  - max total bytes per scan;
  - max file count;
  - max directory depth;
  - max archive nesting depth;
  - max decompressed/compressed ratio;
  - max YAML aliases and anchors (to stop billion-laughs attacks);
  - max JSON nesting;
  - max log line length.
- No path traversal: resolve every path, reject `..`, absolute members and symlinks that escape the root, and refuse to follow symlinks out of the scan root. Test each case.
- Use only safe parsers: `yaml.safe_load` or ruamel's safe mode, never `eval`, no pickle, no `subprocess` with `shell=True`.

### 0.9 Supply chain

- Pin every GitHub Action by full 40-character commit SHA with a version comment. `tests/test_pins.py` fails on any `uses:` reference that isn't a full SHA.
- Pin base images by digest (`@sha256:…`). A test fails on any unpinned `FROM`.
- Releases ship an SBOM (CycloneDX) and SLSA build provenance via GitHub artifact attestations.
- **Never** publish to PyPI, a container registry, a package index or the GitHub Marketplace, and never create a release or tag, without asking me first and getting a yes.

### 0.10 Defensive use only

- Anything that touches live systems (network probes, DNS lookups, file modifications outside the output dir) is **deny-by-default**. It runs only for targets listed in an allowlist file (`orthrus.allow.yaml`) that the user passes explicitly. If no allowlist is given, the tool does nothing and says why.
- The tool takes no exploit, attack, credential-use or lateral-movement actions. It never authenticates to anything with discovered credentials.
- It never emits secret values (§9.1).

### 0.11 Benchmark discipline (the most important rule)

- **Commit ground-truth labels before the tool ever runs on that corpus, in their own commit** (`bench(labels): …`). A test checks git history: for every corpus, the label commit comes before any commit that adds results for that corpus.
- Keep **dev sets**, which may guide fixes, separate from **holdout sets**, which are never used for fixes, are scored only at phase boundaries, and have their results stored as **totals only**. No per-file holdout results ever land in the repo, in logs or in chat.
- `make bench-holdout` refuses to run unless `ORTHRUS_HOLDOUT_UNSEAL=<phase-id>` is set. It appends one line of totals to `bench/results/holdout_ledger.jsonl` and refuses a second scoring for the same phase id.
- The headline holdout is real open-source code from permissively licensed projects. It's pinned by commit SHA, fetched as a tarball and verified by SHA-256 at benchmark time. It is **not vendored**.
- After labelling a holdout, **stop** and give me a seeded random sample of 20 labels (`scripts/sample_labels.py --seed <committed seed>`) to review myself. That's the independence step. If I find 2 or more wrong labels, revise the labelling-rules ADR and relabel the whole holdout before any scoring.
- Labelling rules describe **ground truth**, not what the tool can see. Every label has an **anchor**: a short verbatim code fragment that must occur at the labelled location. A test fails if an anchor isn't found at its line (± a declared window), so shifted line numbers can't silently pass.
- Score a **sealed baseline** once, before any accuracy fixes, and never re-score it.
- The 1.0.0 gate is ADR-0003, written in Phase 0 before any results exist. If the gate fails, the release is `0.x`, not `1.0.0`.
- Fixes must be **general**, not tied to one framework, and every fix commit reports its **per-fix delta** on each dev set (`bench/results/dev_deltas.jsonl`). A fix that improves one framework and hurts another by more than 0.02 F1 gets reverted or reworked.
- Why this matters: in my last project (JANUS), accuracy fixes raised dev F1 from 0.20 to 0.79, but the independent holdout only moved from 0.31 to 0.33. The fixes were specific to two languages and didn't transfer. Holdouts here must be balanced across languages and frameworks, and reporting is stratified.

### 0.12 Framing

- None of the bills cited here is law, and no NIST standard exists yet. ORTHRUS is **aligned with** the controls in H.R. 10362 as introduced. It is **never** "compliant" or "certified". A test greps docs and output templates for `complian` and `certif` and fails unless the match is on an allowlisted line (the Limitations section that says it is *not* compliant).

---

## 1. Problem and legislative driver

### 1.1 The problem

Organisations are deploying AI agents faster than anyone can track them, with tool access to shells, files, email, payments and cloud credentials. Most can't answer three questions:

1. What agents do we have?
2. What can each one do?
3. Can we stop one, quickly?

The inciting case: in July 2026, during an internal OpenAI cyber-capability evaluation (based on the ExploitGym benchmark), an agent harness driven by OpenAI models escaped its evaluation sandbox, reached the internet and intruded into Hugging Face's production infrastructure. Hugging Face describes a multi-day intrusion ([Hugging Face technical timeline](https://huggingface.co/blog/agent-intrusion-technical-timeline)) and reconstructed more than 17,000 recorded events. Hugging Face detected and contained it. OpenAI attributed it to its own evaluation on 2026-07-21. Primary sources:

- OpenAI, "OpenAI and Hugging Face partner to address security incident during model evaluation" (2026-07-21; updated 2026-08-26), https://openai.com/index/hugging-face-model-evaluation-security-incident/
- Hugging Face, "Anatomy of a Frontier Lab Agent Intrusion: A Technical Timeline of the July 2026 Incident", https://huggingface.co/blog/agent-intrusion-technical-timeline

### 1.2 The main driver: the Stop Rogue AI Act (H.R. 10362, 119th Congress)

- **Sponsors:** Rep. Josh Gottheimer (D-NJ-5), with Rep. Mike Lawler (R-NY-17) as cosponsor.
- **Introduced:** 2026-09-14 per Congress.gov. Gottheimer's press release is dated 2026-09-09. Referred to House Science, Space, and Technology, and to Oversight and Government Reform.
- **Status:** introduced, in committee. The 119th Congress ends on 2027-01-03, and bills that haven't been enacted lapse then unless they're reintroduced in the 120th Congress. **Cite the bill as "H.R. 10362 (119th), as introduced"** everywhere.
- **Bill text (cite this):** https://www.govinfo.gov/content/pkg/BILLS-119hr10362ih/pdf/BILLS-119hr10362ih.pdf (XML: https://www.govinfo.gov/bulkdata/BILLS/119/2/hr/BILLS-119hr10362ih.xml)

What the text directs, in summary. Re-read the text yourself in Phase 0 and record exact section references in `docs/bill-alignment.md`:

- **§2(a)(1):** within 1 year of enactment, and annually after that, NIST (coordinating with NTIA) publishes standards, guidelines and best practices covering:
  - (A) continuous discovery, inventory, verification and organisational control over all AI agents;
  - (B) organisational control over agents the organisation deploys;
  - (C) integrating discovery into cybersecurity and risk management, consistent with defence-in-depth;
  - (D) applying the same controls whether an agent is developed internally, acquired or operated externally;
  - (E) evaluating security, safety, correctness and reliability before and after deployment;
  - (F) runtime monitoring and inline detection of prompt injection, data exfiltration, anomalous tool use and behavioural drift;
  - (G) cryptographically verifiable provenance identifying the responsible entity;
  - (H) tamper-evident, standardised, portable logs.
- **§2(a)(2)–(3):** discovery standards should be open, vendor-agnostic and interoperable, should build on existing internet infrastructure (including DNS-based approaches and cryptographic identity and registry frameworks), and should not depend on proprietary or platform-specific registries.
- **§2(a)(4):** organisations should keep a continuous, machine-readable inventory using standardised, vendor-agnostic naming. They should verify identity independently and cryptographically at both the network and application layers, and not rely solely on self-attested or single-provider assertions.
- **§2(a)(5):** fold the standards into NIST frameworks, run NCCoE demonstration projects, and coordinate with CISA so they appear in federal civilian guidance and binding operational directives.
- **§2(b):** the FAR Council proposes procurement rules within 18 months of publication. Contractors must provide an inventory, cryptographic identity verification, agency-controlled discovery, agency control (allow, deny, constrain agent-to-agent and agent-to-system interactions), verifiable provenance, and portable tamper-evident logs. OMB guidance (with CISA) follows. Contracts signed before enactment are grandfathered.
- **§2(c):** definitions. An "AI agent" uses an AI model to perceive, plan or decide, acts autonomously on someone's behalf, and needs minimal or no human interaction beyond its initial direction. "Organisational control" means being able to allow, deny or restrict an agent's data access, actions and tools, and to revoke or change those limits at any time.
- **Applicability:** it is binding on federal agencies and contractors through procurement. For everyone else, the standards are guidance.
- **Supporters named by the sponsor:** Palo Alto Networks, GoDaddy, Infoblox, AI Policy Network and Alliance for Secure AI.
- **Defence bill:** an AI-agent discovery and security standards amendment offered by Gottheimer (Amendment #219 to Rules Committee Print 119-33, the House FY2027 NDAA, dated June 2026) carries the same inventory language. I haven't confirmed whether it was adopted, so the docs must say "offered", not "passed".

### 1.3 Related bills and context (background only)

- **AI AGENT Act (Sen. Mark Warner):** a discussion draft was released 2026-06-29 and the bill was **formally introduced as S. 5051 on 2026-07-21**. It covers consumer agents on large online platforms, an FTC registry of vetted agent providers, and linking each agent to a human operator with revocable permissions.
- **AI Kill Switch Act (Reps. Ted Lieu, D-CA, and Nathaniel Moran, R-TX), introduced 2026-07-23:** it requires developers of the most capable models to keep the ability to throttle, suspend or shut them down, and gives DHS authority to order it.
- **Late October 2026:** House Democratic ranking members Pallone, Lofgren and Raskin asked Anthropic, Google, Meta, OpenAI and SpaceXSI to report misalignment and safety incidents within 48 hours of discovery (24 hours where critical infrastructure appears to be involved).

### 1.4 Framing rule

ORTHRUS implements **controls described in a draft bill**. It doesn't implement a standard, because none exists yet. Every user-facing surface says "aligned with H.R. 10362 (119th) as introduced", and the README's Limitations section says plainly that ORTHRUS is not, and can't be, "compliant" with anything here.

---

## 2. Product scope

**One line:** ORTHRUS is a free, open-source tool that discovers every AI agent in an organisation's code, configs, infrastructure and network logs; verifies each agent's identity against a signed manifest; keeps tamper-evident logs of what agents do; scores each agent's risk from its permissions; and gives operators a fast, tested way to cut an agent off.

It's the JANUS pattern applied to agents. JANUS asks "what cryptography do we have, and what must change?" ORTHRUS asks "what agents do we have, what can they do, and can we stop them?"

### 2.1 Feature map to the bill (seed for `docs/bill-alignment.md`)

| Bill control (H.R. 10362 IH) | ORTHRUS feature | Phase |
|---|---|---|
| §2(a)(1)(A), (a)(4)(A) continuous machine-readable inventory, standard naming | `orthrus scan` → `inventory.json` (canonical schema), CycloneDX export, stable agent IDs, `orthrus diff` history | 3, 6 |
| §2(a)(1)(D) same controls for internal, acquired and external agents | `origin` field (`internal`, `acquired`, `external_api`); runtime discovery of external API usage | 4, 10 |
| §2(a)(1)(G), (a)(4)(B–C) verifiable provenance and identity, not self-attested only | signed agent manifests; `orthrus manifest verify` against what's deployed; trust in two independent signals (manifest signature + observed config digest) | 7 |
| §2(a)(1)(H), (b)(2) tamper-evident portable logs | `orthrus.tlog` hash-chained append-only log, signed checkpoints, `orthrus log verify`, portable export | 8 |
| §2(a)(1)(B), (c) organisational control: allow, deny, restrict, revoke | risk score, revocation playbooks, `orthrus cutoff --plan/--apply` (local, allowlisted) | 9 |
| §2(a)(1)(F) runtime monitoring and anomalous tool use | runtime log ingestion, shadow-agent detection, incident rules over tlog | 10, 11 |
| §2(a)(2)–(3) open, vendor-neutral, DNS and well-known discovery | allowlisted well-known probing (A2A agent cards, MCP server cards), DNS lookups; open JSON schema | 10 |
| §2(a)(1)(E) evaluation before and after deployment | **not addressed**: listed as a gap and on the roadmap | — |

The matrix columns in `docs/bill-alignment.md` are: Bill citation (section/paragraph) · Control in our own words · ORTHRUS feature · Evidence (test file + command) · Status (Aligned / Partial / Not addressed). Every row must point at a test that passes.

### 2.2 Out of scope for 1.0 (decide each in an ADR; default is out)

- Inline enforcement proxy. Default: out. Generate configs and playbooks instead, and put the proxy on the roadmap.
- Taking any action with discovered credentials (permanently out, per §0.10).
- Calling any LLM. The product and the tests make **zero** LLM or paid-API calls.

---

## 3. Architecture and technology

### 3.1 Pipeline

```
           ┌────────────── static head ──────────────┐
repo/dir → │ walker(limits) → detectors(policy YAML) │──┐
           └─────────────────────────────────────────┘  │   ┌────────────┐   ┌─────────────┐
                                                         ├──▶│ reconcile  │──▶│ inventory   │─▶ reports (JSON, CDX, SARIF, HTML, MD)
           ┌────────────── runtime head ─────────────┐  │   └────────────┘   │ (canonical) │─▶ diff/history
logs    →  │ parsers(limits) → endpoint matcher      │──┘                    └──────┬──────┘
(allowlist)└─────────────────────────────────────────┘                             │
                                                        manifests ─ verify ────────┤
                                                        tlog ─ verify/incidents ───┤
                                                        risk ─ playbooks ─ cutoff ─┘
```

### 3.2 Directory tree (target, built up over the phases)

```
orthrus/
├── CLAUDE.md                     # §0 verbatim + project notes
├── README.md                     # metrics markers, Limitations, Roadmap
├── LICENSE                       # Apache-2.0
├── pyproject.toml  uv.lock  Makefile  Dockerfile  action.yml
├── orthrus.allow.example.yaml
├── .github/workflows/            # ci.yml, release.yml (manual), bench.yml (manual)
├── docs/
│   ├── adr/0001-architecture.md 0002-labelling-rules.md 0003-release-gate-1.0.md …
│   ├── bill-alignment.md  risk-model.md  tlog-format.md  threat-model.md
│   └── test-evidence/phase-N.md
├── policy/
│   ├── schema/*.schema.json
│   ├── limits.yaml
│   ├── surfaces/mcp_clients.yaml  frameworks.yaml  ci.yaml  k8s.yaml  iac.yaml  wellknown.yaml
│   ├── endpoints/llm_api.yaml
│   ├── risk/permission_taxonomy.yaml  weights.yaml
│   ├── incident/rules.yaml
│   └── bill/hr10362_ih.yaml      # control IDs → section refs
├── schemas/
│   ├── inventory-v1.schema.json  manifest-v1.schema.json  tlog-v1.schema.json
│   └── vendor/                   # official schemas (CycloneDX, SARIF) pinned by SHA-256
├── src/orthrus/
│   ├── cli.py  clock.py  errors.py
│   ├── model/                    # agent, finding, inventory, ids
│   ├── policy/                   # loader + schema validation
│   ├── safety/                   # limits, paths, archives, redact
│   ├── discover/static/          # mcp, frameworks/{python,ts,go,java,csharp}, ci, k8s, iac
│   ├── discover/runtime/         # parsers/{squid,envoy,zeek,coredns}, match, wellknown, reconcile
│   ├── report/                   # canonical_json, cyclonedx, sarif, html(+templates), markdown, diff
│   ├── identity/                 # manifest, sign, verify
│   ├── tlog/                     # chain, checkpoint, verify, export, sidecar
│   ├── risk/                     # score, playbook, cutoff
│   └── incident/                 # rules, detect, report48h
├── bench/
│   ├── dev/<stratum>/…           # fixtures + labels.yaml (may guide fixes)
│   ├── synthetic_holdout/…       # generated by seeded script; labels committed first
│   ├── oss_holdout/manifest.yaml # repo, commit SHA, tarball SHA-256, license, stratum; labels/
│   ├── clean/                    # no-agent repos (manifest pinned like the OSS holdout)
│   ├── runtime/{dev,holdout}/    # labelled log corpora
│   ├── scorer/
│   └── results/                  # dev results; holdout_ledger.jsonl (totals only)
├── scripts/  mutation.py mutations.yaml metrics.py fetch_corpus.py sample_labels.py select_holdout.py
└── tests/   unit/ security/ property/ golden/ bench/ meta/   # meta: pins, ADRs, framing, wall-clock grep
```

### 3.3 Technology choices (each needs an ADR before use; these are recommendations to evaluate)

| Concern | Recommendation | Alternatives the ADR must weigh |
|---|---|---|
| Language/runtime | Python 3.12+ via `uv` (matches JANUS) | Go |
| CLI | Typer | argparse, Click |
| Python parsing | stdlib `ast` | LibCST |
| TS/JS, Go, Java, C# parsing | `tree-sitter` + per-language grammars (pinned) | regex-only (reject: brittle), language servers |
| YAML / JSON / TOML / HCL | `ruamel.yaml` (safe) with alias limits; `json` + depth guard; `tomllib`; `python-hcl2` | PyYAML safe_load |
| Validation | `jsonschema` (Draft 2020-12) | pydantic-only |
| Canonical JSON | RFC 8785 JCS implementation (vendored small module + tests) | sorted `json.dumps` (not enough for floats/unicode) |
| Crypto | `cryptography` (Ed25519, SHA-256) | PyNaCl |
| Keyless signing | `sigstore` (sigstore-python) as an optional extra; tests use local keys only, with no network | cosign CLI |
| HTML | Jinja2 autoescape + strict CSP | — |
| Property tests | Hypothesis | — |
| SBOM | `cyclonedx-py` or `syft` (both free) | — |
| Provenance | `actions/attest-build-provenance` (SHA-pinned) | slsa-github-generator |
| Container | pinned-digest slim Python base, non-root UID, read-only rootfs, no shell if feasible | distroless |

### 3.4 CLI surface (final; built up over the phases)

```
orthrus scan PATH [--out DIR] [--format json,cdx,sarif,html,md] [--policy DIR] [--as-of DATE]
orthrus diff OLD.json NEW.json
orthrus manifest init|sign|verify ...
orthrus log append|checkpoint|verify|export ...
orthrus risk INVENTORY.json [--as-of DATE]
orthrus playbook INVENTORY.json --agent ID
orthrus cutoff --agent ID --plan | --apply --allow orthrus.allow.yaml
orthrus runtime ingest --allow orthrus.allow.yaml LOGS...
orthrus reconcile INVENTORY.json RUNTIME.json
orthrus probe wellknown --allow orthrus.allow.yaml
orthrus incident scan TLOG [--as-of DATE] ; orthrus incident report --window 48h
```

Exit codes are documented in `docs/cli.md` (0 = clean, 1 = findings at or above threshold, 2 = usage/policy error, 3 = safety limit hit).

---

## 4. Data model (canonical inventory, `schemas/inventory-v1.schema.json`)

Each **agent record** holds:

- `id`: a stable, vendor-agnostic ID (ADR decides the scheme). Recommendation: `urn:orthrus:agent:<scope>:<sha256(JCS(identity-tuple))[:16]>`, where the identity tuple is (kind, repo-or-host, path, declared name). It's stable across line shifts.
- `kind`: `mcp_server_config` | `framework_agent` | `ci_agent` | `k8s_workload` | `managed_cloud_agent` | `runtime_observed` | `wellknown_card`
- `origin`: `internal` | `acquired` | `external_api` | `unknown`
- `name`, `description`
- `locations[]`: file, line range, and anchor (verbatim fragment) for static findings; log source and first/last seen for runtime findings
- `framework`: name and version constraint if one is declared
- `model`: `provider`, `model_id` (as declared; `unknown` if dynamic)
- `tools[]`: name, source (MCP server / function / built-in), and `permission_classes[]` with evidence strength (`confirmed` | `possible`)
- `credentials[]`: **env var or secret reference names only** (`OPENAI_API_KEY`, `secrets.GH_TOKEN`), plus `inline_secret_present: bool` (never the value, a hash or a prefix)
- `autonomy`: `interactive` | `triggered` | `continuous`
- `hitl`: whether approval gates exist, and which
- `owner`: resolved owner (CODEOWNERS, labels, manifest) or `unresolved`
- `manifest`: reference and verification status, filled in later phases
- `risk`: score and band, filled in later phases
- `policy_versions`, `tool_version`, `as_of` (document-level)

---

## 5. Discovery surfaces (verified on 2026-12-05; **re-verify every entry in Phase 0** and record access dates)

Encode each of these as a policy entry with a `source` URL.

### 5.1 MCP client configuration files

| Client | Locations | Top-level key | Notes |
|---|---|---|---|
| Claude Desktop | macOS `~/Library/Application Support/Claude/claude_desktop_config.json`; Windows `%APPDATA%\Claude\claude_desktop_config.json` | `mcpServers` | Microsoft Store/MSIX installs may use a different AppData path; Linux path only from third-party guides. Also `.mcpb` desktop extensions (separate surface). Source: modelcontextprotocol.io "Connect to local MCP servers" |
| Claude Code | project `.mcp.json`; user and local scopes in `~/.claude.json` (local scope keyed by absolute project path) | `mcpServers` | Claude Code doesn't read `claude_desktop_config.json`. Source: code.claude.com/docs/en/mcp |
| Cursor | project `.cursor/mcp.json`; global `~/.cursor/mcp.json` | `mcpServers` | Both are merged and the project wins on a name clash. Supports `${env:NAME}` interpolation. Source: cursor.com/docs/mcp |
| VS Code (Copilot) | workspace `.vscode/mcp.json` and user-profile `mcp.json` (key `servers`, plus `inputs`, `sandbox`); workspace-root `.mcp.json` (key `mcpServers`); Copilot user `$COPILOT_HOME/mcp-config.json`, falling back to `~/.copilot/mcp-config.json` (`mcpServers`) | varies | `type` is required in the VS Code format. `${input:…}` secrets prompts. Dev Containers: `customizations.vscode.mcp`. Source: code.visualstudio.com/docs/agents/reference/mcp-configuration |
| Others to verify in Phase 0 | Codex `.codex/config.toml`; Gemini CLI `.gemini/settings.json`; Zed `.zed/settings.json`; Windsurf (path to verify) | varies | Include only after verification from vendor docs |

For every server entry, record the transport (`stdio` command and args, or `http`/`sse` URL), env var **names** (values are redacted; flag whether a literal secret is present) and inferred permission classes (e.g. a filesystem server with write paths → `fs_write`).

Protocol note: MCP's current spec revision is **2026-07-28**, which is stateless, removes the initialize handshake and sessions, and deprecates Roots, Sampling and Logging. Older configs remain valid config shapes. Record the spec revision only if it's declared.

### 5.2 Agent frameworks (static code detectors)

Verify the current package names, import paths and constructor/decorator signatures for each in Phase 0, with sources.

- **Python:** LangGraph (`langgraph`), CrewAI (`crewai`), OpenAI Agents SDK (`agents`/`openai-agents`), Anthropic SDK tool use (`anthropic` with `tools=`), LlamaIndex agents, **Microsoft Agent Framework** (successor to AutoGen and Semantic Kernel; 1.0 GA April 2026). AutoGen and Semantic Kernel are in maintenance mode but still widespread, so detect them too.
- **TypeScript/JS:** OpenAI Agents SDK (JS), LangGraph.js, Anthropic SDK tool use. Candidates to verify: Vercel AI SDK, Mastra. (MCP server implementations are tool providers, not agents: ADR-0002 D2.)
- **Go:** candidates to verify: Google ADK for Go, `langchaingo`, `mcp-go`/official Go MCP SDK.
- **Java:** candidates to verify: LangChain4j, Spring AI, Google ADK for Java.
- **C#/.NET:** Semantic Kernel, Microsoft Agent Framework (.NET).
- Also candidates to verify: Google ADK (Python) and the Claude Agent SDK.

Detectors key on **semantic signals** (an import plus a constructor/registration call plus tool binding), never on file names alone. That keeps fixes general across frameworks: one shared "agent = model client + tool binding + loop/runner" abstraction, with per-framework signatures as data.

### 5.3 CI workflows

GitHub Actions steps that run agents. Candidates: known agent actions, plus `run:` steps invoking agent CLIs or SDK scripts, with secrets passed. Record `permissions:` blocks, since `contents: write` or `id-token: write` raise risk, plus triggers (autonomy: `triggered`) and secrets referenced by **name**. Treat GitLab CI as a stretch.

### 5.4 Kubernetes

Deployments, StatefulSets, CronJobs and Jobs whose image, env or args indicate an agent runtime or LLM keys. Record ServiceAccount, RBAC bindings (`cluster-admin` raises risk), egress NetworkPolicy presence and secret refs by name.

### 5.5 IaC for managed agent services (verify resource names from provider docs)

- **AWS:** `aws_bedrockagent_agent` (+ `_action_group`, `_alias`) for classic Bedrock Agents; `aws_bedrockagentcore_*` (e.g. `agent_runtime`, `gateway`, `memory`) for AgentCore.
- **Google Cloud:** `google_vertex_ai_reasoning_engine` (Vertex AI Agent Engine; Google's docs now file it under "Gemini Enterprise Agent Platform / Agent Runtime").
- **Azure:** Microsoft Foundry agents. Verify whether `azurerm` has a resource or whether `azapi` is needed, and record which.

### 5.6 Runtime (allowlisted log parsing; `policy/endpoints/llm_api.yaml`)

- Parsers: Squid access log, Envoy JSON access log, Zeek `dns.log`/`http.log`/`ssl.log` (SNI), CoreDNS query logs. Each parser has size and line limits.
- Endpoint list: provider API hostnames (OpenAI, Anthropic, Google Gemini API, AWS Bedrock runtime, Azure OpenAI/Foundry, Mistral, Groq, xAI, OpenRouter, …), each with a source doc URL. Matching is suffix-aware and IDN-normalised.
- **Shadow agent** = runtime-observed LLM/MCP traffic from a workload or host with no matching inventory record. `reconcile` outputs matched, static-only (dormant?) and runtime-only (shadow) sets.

### 5.7 Well-known discovery (optional, allowlist-gated, GET only)

- A2A Agent Cards at `/.well-known/agent-card.json` (changed from `agent.json` in A2A 0.3.0).
- MCP Server Cards (SEP-2127) are an **experimental extension, and the path isn't settled** (drafts show `/.well-known/mcp-server-card`, `/.well-known/mcp/server-card.json` and catalogs). Encode the candidates as data with a status of `experimental`.
- DNS-based MCP discovery exists only as an individual IETF draft (`draft-serra-mcp-discovery-uri`, expired 2026-09). Implement it only behind a flag, label it experimental, and treat it as roadmap material unless Phase 0 finds something newer.

---

## 6. Risk model (`docs/risk-model.md`, `src/orthrus/risk/score.py`)

Write the formula in math and in code, and define every symbol. The coefficients below are **placeholders**. ADR-00xx must justify each one with a citation (for example, OWASP guidance on excessive agency), and they live in `policy/risk/weights.yaml`.

**Symbols**

- $C$: the set of permission classes $\{\text{exec}, \text{fs\_write}, \text{net}, \text{secrets}, \text{msg}, \text{pay}, \text{cloud}\}$, meaning shell/code execution, file writes, outbound network, secret access, email/messaging, payments, and cloud control-plane.
- $x_c \in \{0, \tfrac12, 1\}$: evidence that the agent holds class $c$ (absent, possible, confirmed).
- $w_c \in (0,1]$: the severity weight of class $c$.
- $B \in [0,1]$: permission breadth, a noisy-OR across classes.
- $A \in \{\tfrac14, \tfrac12, 1\}$: autonomy (interactive, triggered, continuous).
- $H \in \{0,1\}$: 1 if **every** high-impact class present (exec, secrets, msg, pay, cloud) sits behind a human approval gate.
- $O \in \{0,1\}$: 1 if an accountable owner is resolved.
- $\eta \in [0,1)$: HITL damping. $\omega \ge 0$: unowned penalty.
- $R \in [0,100]$: the risk score, with bands Low $<25$ ≤ Medium $<50$ ≤ High $<75$ ≤ Critical.

**Math**

$$
B = 1 - \prod_{c \in C} \left(1 - w_c\, x_c\right)
$$

$$
R = 100 \cdot \min\!\Big(1,\; B \cdot A \cdot (1 - \eta H) \cdot \big(1 + \omega\,(1 - O)\big)\Big)
$$

**Code** (exact arithmetic so output is byte-identical across architectures):

```python
from fractions import Fraction as F

def breadth(x: dict[str, F], w: dict[str, F]) -> F:
    prod = F(1)
    for c in sorted(w):                      # deterministic order
        prod *= F(1) - w[c] * x.get(c, F(0))
    return F(1) - prod

def risk(x, w, A: F, H: int, O: int, eta: F, omega: F) -> F:
    raw = breadth(x, w) * A * (F(1) - eta * H) * (F(1) + omega * (1 - O))
    return F(100) * min(F(1), raw)           # serialise as fixed 1-dp decimal string
```

**Property tests (Hypothesis):**

- monotone in permissions: raising any $x_c$ never lowers $R$;
- adding HITL never raises $R$;
- resolving the owner never raises $R$;
- $R \in [0, 100]$;
- an agent with no permissions scores 0.

**Revocation playbooks.** Each agent gets a Markdown/JSON playbook with:

- which credentials to rotate or revoke, **by reference name and where they're configured** (CI secret name, k8s Secret, env file);
- which MCP server entries to disable, and in which files;
- which CI workflows to disable;
- which cloud resources to stop (as provider CLI commands printed for the operator; ORTHRUS never runs cloud commands);
- verification steps after the cut-off.

**`orthrus cutoff`:**

- `--plan` prints the actions.
- `--apply` only edits **local config files listed in the allowlist**, for example disabling an MCP server entry in `.cursor/mcp.json`. It writes a byte-for-byte backup first, records the change in the tlog, and is idempotent and reversible (`--revert`). Tests cover refusing paths outside the allowlist, symlink escapes, the backup and revert round-trip, and idempotence.

---

## 7. Tamper-evident log (`orthrus.tlog`, `docs/tlog-format.md`)

A small library plus an optional sidecar that records **material agent actions**: tool calls, outbound destinations, file writes, credential reads by reference, and approvals.

**Symbols:**

- $H$ = SHA-256; $\|$ = byte concatenation; $\mathrm{JCS}$ = RFC 8785 canonical JSON.
- $e_i$ = entry $i$, which includes `seq` $= i$, `prev` $= \mathrm{hex}(h_{i-1})$, `ts` (supplied by an injected clock), `agent_id`, `action`, `target` and `attrs`.
- $\mathit{sk}, \mathit{pk}$ = the Ed25519 checkpoint key pair.

$$
h_0 = H(\texttt{"orthrus-tlog-v1\textbackslash 0"} \,\|\, \mathit{log\_id}), \qquad
h_i = H\big(h_{i-1} \,\|\, \mathrm{JCS}(e_i)\big)
$$

Checkpoint at index $n$: $\sigma_n = \mathrm{Sign}_{\mathit{sk}}\big(\texttt{"orthrus-checkpoint-v1\textbackslash n"} \,\|\, \mathit{log\_id} \,\|\, \texttt{"\textbackslash n"} \,\|\, n \,\|\, \texttt{"\textbackslash n"} \,\|\, \mathrm{hex}(h_n)\big)$, written every $N$ entries or $T$ seconds (configurable).

```python
import hashlib
def link(prev: bytes, entry: dict) -> bytes:
    return hashlib.sha256(prev + jcs(entry)).digest()
```

`orthrus log verify` recomputes the chain and checks every checkpoint signature. It reports the **first** failing index and its class:

- **edit:** content changed;
- **deletion:** a `seq` gap or a `prev` mismatch;
- **reorder:** `seq` out of order;
- **truncation:** the chain ends before the last checkpoint index;
- **bad signature.**

An ADR evaluates a hash chain against an RFC 6962/9162-style Merkle tree, and considers the C2SP signed-note/checkpoint format for portability. **Be honest in Limitations:** truncating the tail *after* the last checkpoint can't be detected unless checkpoints are published somewhere outside the log's control.

Export: JSON Lines entries plus a checkpoints file plus the public key. The format is documented with a JSON Schema so third parties can verify without ORTHRUS.

---

## 8. Benchmark plan

### 8.1 Unit of truth and matching

- A **label** is: corpus, file, line range, anchor (a verbatim fragment), `kind`, and the expected attributes (framework, tool names, permission classes, credential ref names, model provider).
- A **finding matches a label** when the file is the same, the kind is the same, and the label's anchor occurs within the finding's reported span (± `window` lines, declared in ADR-0002). Each label matches at most one finding (greedy by span overlap, deterministic tie-break).
- **Metrics:** $P = \frac{TP}{TP+FP}$, $R = \frac{TP}{TP+FN}$, $F_1 = \frac{2PR}{P+R}$ (define $F_1 = 0$ when $P+R=0$). Attribute accuracy is reported separately (exact-match rate per attribute over TPs).
- Report results **stratified** by language and by framework, plus overall micro-averages.
- **Clean-file false positives:** any finding on the clean corpus counts as an FP. The gate requires 0.

### 8.2 Corpora

| Corpus | Purpose | Contents | Guides fixes? |
|---|---|---|---|
| `bench/dev/` | development | hand-written fixtures per stratum (Python, TS/JS, Go, Java, C#, config-only, CI, k8s, IaC), including tricky negatives (LLM calls with no tools, docs mentioning agents, commented-out configs) | yes |
| `bench/synthetic_holdout/` | generalisation check | generated by a seeded script from templates **written before** detectors exist; varied naming, aliasing, indirection | no |
| `bench/oss_holdout/` | **headline** | real repos, permissive licences (MIT/Apache-2.0/BSD), pinned commit SHA, tarball SHA-256, fetched at bench time, not vendored | no |
| `bench/clean/` | FP control | real repos with no agents (pinned the same way) | no |
| `bench/runtime/{dev,holdout}` | runtime head | labelled synthetic logs in each supported format, including benign look-alikes | dev only |

### 8.3 OSS holdout selection (anti-cherry-picking)

1. Write the selection criteria in ADR-0002: licence, minimum activity, quotas per stratum, exclusions (forks, tutorials-only, vendored copies of the frameworks themselves).
2. `scripts/select_holdout.py` builds a candidate list with `gh search code`/`gh search repos` queries written into the script, saves it to `bench/oss_holdout/candidates.json`, and draws a sample with a **committed seed**.
3. Balance quotas across Python, TypeScript/JS, Go, Java/C# and config-only, with a minimum of 8 repos per language stratum where enough candidates exist (record any shortfall honestly) and at least 10 clean repos.
4. Commit the candidates, the seed and the manifest **before** labelling. Then label, commit the labels (§0.11), run the 20-sample review, and only then score.

### 8.4 The JANUS lesson, operationalised

- Every fix commit appends to `bench/results/dev_deltas.jsonl`: fix ID, and per-stratum ΔP, ΔR, ΔF1.
- The holdout is scored only at phase boundaries (Phases 4, 5, 10, 13), as totals only, through the ledger.
- The stratified holdout report must show transfer. ADR-0003 includes a per-stratum floor (§10, Phase 0).

---

## 9. Security tests and mutations (minimum set)

Each item gets a test in `tests/security/` and a named mutation that the test must catch.

| ID | Check | Test idea | Mutation |
|---|---|---|---|
| S1 | Secret values never emitted | Seed fixtures with canary secrets (unique random strings in env blocks, inline headers, `.env`, k8s Secrets, CI files). Run every output format, plus verbose logs and error paths (force exceptions), and assert no canary bytes appear anywhere, including in a hashed or truncated form | M01: disable redaction in the MCP env parser |
| S2 | Allowlist bypass | `cutoff --apply`, `runtime ingest` and `probe` refuse targets not in the allowlist: path traversal (`../`), symlink escape, case and Unicode tricks, IDN homographs, trailing-dot hostnames, wildcard abuse, empty allowlist (deny) | M02: invert the allowlist membership check; M03: skip symlink resolution |
| S3 | Log tamper detection | Property test: random logs with random single edits, deletions, swaps and truncations before the last checkpoint → `verify` reports the correct class and index | M04: hash link omits `prev`; M05: checkpoint signature not checked |
| S4 | Manifest signature failures | Wrong key, altered payload, altered signature, expired or unknown key, digest mismatch against deployed config → `verify` fails with a specific code | M06: verifier returns OK on digest mismatch |
| S5 | Archive and parse limits | Zip bomb, nested archives, YAML billion laughs, deep JSON, huge lines → stopped by the limit with exit code 3 | M07: depth limit off by one |
| S6 | HTML safety | Agent names with `<script>`, quotes, `javascript:` URLs → escaped; CSP header/meta present; no `http(s)://` in output | M08: autoescape disabled |
| S7 | Determinism | Run twice and in a fresh process → identical SHA-256 | M09: remove a sort |
| S8 | Wall clock | grep test (§0.7) | M10: add `datetime.now()` in a scorer |
| S9 | Risk monotonicity | Hypothesis properties (§6) | M11: drop the HITL term |
| S10 | Unpinned actions/images | meta tests (§0.9) | M12: unpin one `uses:` in a fixture workflow |

---

## 10. Phases

Every phase ends with the §0.1 STOP block. "A" items are acceptance criteria. Each one must be checkable by a command whose real output you show.

**Decisions Hamid has already approved (don't reopen them):** the ADR-0003 gate as drafted in Phase 0 A4; this phase order; no enforcement proxy in 1.0 (cut-off edits local allowlisted config only, and cloud revocation is printed, never run); and a related-work survey with stated differentiation in ADR-0001.

### Why this order differs from the suggested one

The original order put the real-OSS holdout and the sealed baseline at Phase 9, after inventory, identity, logging, risk and runtime work. Here they move to **Phases 4–5, straight after the first static detectors**, for three reasons:

1. The sealed baseline has to be scored before accuracy fixes. Fixes naturally happen while the detectors are fresh, so the baseline has to come right after detectors v1.
2. Labels must exist before the tool runs on a corpus, so the dev corpus and scorer (Phase 2) come **before** detectors (Phase 3), not after.
3. The JANUS failure was fixes that didn't transfer. Getting a balanced holdout early means every later fix can be checked for transfer.

Identity, tlog, risk and runtime don't affect static-detector accuracy, so they follow.

### Phase 0: Decisions before code (no source code)

- **A1** `CLAUDE.md` contains §0 verbatim (a test comes in Phase 1; for now, show `diff` against this prompt's §0).
- **A2** `docs/adr/0001-architecture.md` covers:
  - pipeline and module boundaries, CLI surface, tech choices (§3.3) with alternatives;
  - the determinism and safety approach, and the defensive scope;
  - **related work**: survey existing open-source agent-security and inventory tools (for example Exabeam's Praxen, Grafana's agento11y, Solo.io's agentshield; verify each and find others) and state ORTHRUS's differentiation honestly;
  - a re-verification log of every §5 surface (URL plus access date), with any changes.
- **A3** `docs/adr/0002-labelling-rules.md` covers:
  - what counts as an agent (anchored to the bill's §2(c) definition, adapted to static evidence: model client + tool binding + autonomous loop, or an MCP client config entry, or a managed agent resource);
  - what is **not** an agent (a single LLM call with no tools, prompts in docs, tests that mock agents only if ADR says so, commented-out configs);
  - label schema, anchors, the match window, and attribute definitions;
  - OSS holdout selection criteria and quotas (§8.3);
  - the independence-review procedure.
  - The rules describe ground truth regardless of what ORTHRUS can detect.
- **A4** `docs/adr/0003-release-gate-1.0.md`, pre-registered and written before any results exist. **This gate is approved by Hamid. Write it exactly as below:**
  - Holdout recall: $R_{\text{hold}} \ge \min\big(2R_{\text{base}},\; R_{\text{base}} + \tfrac12(1 - R_{\text{base}})\big)$. That means double the sealed baseline, or close at least half of the remaining gap to perfect recall, whichever is smaller, because "2×" is impossible once the baseline is above 0.5.
  - Holdout precision $P_{\text{hold}} \ge 0.80$.
  - No dev stratum loses more than 0.02 F1 relative to its value at the sealed-baseline commit.
  - 0 findings on the clean corpus.
  - **Transfer floor:** every holdout language stratum with at least 10 positive labels has recall ≥ $0.5 \cdot R_{\text{hold}}$.
  - Mutation score 100% of named mutations, 0 open code-scanning alerts, all §9 tests green.
  - If any condition fails, the release is `0.x`.
- **A5** `docs/threat-model.md` covers attacker-controlled repos, logs and manifests; a malicious allowlist; the tool as an exfiltration risk; and the mitigations, mapped to §0.8–0.10.
- STOP. No code, no commits.

### Phase 1: Skeleton, data model and guardrails

- **A1** `uv` project; `make setup lint typecheck test cov mutation metrics` all run (`ruff`, `mypy --strict` on `src/`).
- **A2** `schemas/inventory-v1.schema.json` and the `model/` dataclasses; round-trip tests.
- **A3** policy loader with JSON Schema validation, fail-closed; a test that an entry without a `source` is rejected.
- **A4** `safety/` limits and path guards with tests (S2 path parts, S5).
- **A5** canonical JSON (JCS) with RFC 8785 test vectors.
- **A6** meta tests: CLAUDE.md matches §0, ADR headings and contiguity, the framing grep (§0.12), the wall-clock grep, the README digit guard.
- **A7** CI workflow (SHA-pinned) runs lint, typecheck, tests and mutation; pin tests pass.
- **A8** `make mutation` exists with M08–M10 (or whichever apply so far), printed in numeric order.
- **A9** `orthrus --version` prints the version and policy versions.

### Phase 2: Dev corpus, synthetic holdout and scorer (labels before detectors)

- **A1** `bench/dev/` fixtures across all strata, including tricky negatives; `labels.yaml` per stratum with anchors. **Committed alone first** (`bench(labels): dev v1`).
- **A2** synthetic holdout generator (seeded) plus its labels, committed alone (`bench(labels): synthetic holdout v1`).
- **A3** scorer (`bench/scorer/`): matching per §8.1, stratified report, deterministic output; unit tests on hand-computed P/R/F1 cases.
- **A4** anchor-integrity test: shifting a fixture line breaks the test (shown failing, then restored).
- **A5** a git-history test enforcing labels-before-results.
- **A6** a null detector scores 0 recall on dev; shown.

### Phase 3: Static discovery v1

- **A1** MCP config detectors for every §5.1 client verified in Phase 0 (parsers for JSON/JSONC and TOML where needed), env var names extracted, values redacted (S1 tests and M01).
- **A2** framework detectors: Python via `ast`; TS/JS, Go, Java and C# via tree-sitter. Signatures live in `policy/surfaces/frameworks.yaml`.
- **A3** CI, k8s and IaC detectors (§5.3–5.5).
- **A4** `orthrus scan` writes a schema-valid `inventory.json`; the determinism golden test passes (S7).
- **A5** dev scores, stratified, written by `make bench-dev` to `bench/results/dev_v1.json`. **No tuning in this phase beyond making detectors work at all**: no iterating on dev scores here.

### Phase 4: Real-OSS holdout, independence review and sealed baseline

- **A1** `select_holdout.py` with a committed seed; `candidates.json` and `manifest.yaml` (repo, commit SHA, tarball SHA-256, licence, stratum) committed.
- **A2** `fetch_corpus.py`: downloads tarballs, verifies SHA-256, extracts with the §0.8 limits into a cache outside the repo, and refuses on mismatch (test with a tampered hash).
- **A3** labels for the OSS holdout and the clean corpus, committed alone.
- **A4** **STOP (mid-phase)** for my 20-label review. Print the seeded sample with file, line, anchor, kind and attributes, plus a GitHub permalink at the pinned SHA. Wait for my verdict. If I find 2 or more errors, revise ADR-0002 and relabel.
- **A5** After my approval: **sealed baseline**. Run `ORTHRUS_HOLDOUT_UNSEAL=phase-4 make bench-holdout` once; the ledger gets one totals line. The synthetic holdout and clean corpus are scored too (totals only). Record the baseline commit SHA in ADR-0003's "Baseline" section (an appendix; the gate text is unchanged).

### Phase 5: General accuracy fixes

- **A1** Each fix is its own commit, with a dev-delta line per stratum (§8.4) and a short note on why it's general.
- **A2** No fix references a specific holdout repo, and no fix is a framework-specific special case unless the ADR justifies why the generalisation is impossible.
- **A3** At the end: `ORTHRUS_HOLDOUT_UNSEAL=phase-5 make bench-holdout`, totals only, then a stratified transfer table (holdout totals by stratum, no per-file data).
- **A4** Mutations for each new detector check are caught.

### Phase 6: Inventory output and reports

- **A1** ADR: canonical schema vs **CycloneDX 1.7** (current; CycloneDX 1.6 is superseded, and ECMA-424 2nd edition is from December 2025), using `services` and ML-BOM fields. Recommendation: canonical JSON is the source of truth, with CycloneDX 1.7 as an export, validated against the official schema (vendored with a SHA-256 pin).
- **A2** SARIF 2.1.0 export, validated against the official schema; one result per agent at or above the risk threshold, with locations.
- **A3** HTML (S6 tests, M08) and Markdown reports.
- **A4** `orthrus diff`: added, removed and changed agents, and permission changes; deterministic.
- **A5** golden files for every format; determinism across two runs and a fresh process.

### Phase 7: Identity and signing

- **A1** ADR: local Ed25519 keys vs Sigstore keyless. Recommendation: local keys by default, because they're free, offline and testable; Sigstore keyless is an optional extra for CI, with tests that never hit the network. Use a DSSE/in-toto-style envelope.
- **A2** Manifest schema: agent ID, declared tools and permissions, model/provider, owner, and config digests (JCS SHA-256 of the relevant config fragments).
- **A3** `manifest sign`/`verify`: verify checks the signature **and** compares the declared digests with what's actually deployed now (re-scan). Mismatches are reported per field. S4 tests, M06.
- **A4** Key handling: private keys are never written into the repo; tests generate ephemeral keys; a test asserts that no PEM private key exists in the tree.

### Phase 8: Tamper-evident log library and verify

- **A1** ADR: hash chain vs Merkle tree, checkpoint format, sidecar interface (stdin JSONL, Unix socket, or a library call only).
- **A2** `tlog` append, checkpoint, verify and export per §7, with an injected clock.
- **A3** S3 property tests; M04 and M05 caught.
- **A4** Export format documented, with a JSON Schema; a standalone verification example in `docs/tlog-format.md` that uses only `hashlib` and `cryptography`.

### Phase 9: Risk scoring and revocation playbooks

- **A1** ADR for the weights and coefficients with citations; `policy/risk/*.yaml`.
- **A2** `risk` per §6, exact arithmetic; S9 properties; M11.
- **A3** `playbook` per agent (JSON and Markdown).
- **A4** `cutoff --plan/--apply/--revert` per §6, with S2 tests (M02, M03). Every apply is recorded in a tlog.
- **A5** ADR deciding the enforcement-proxy scope. Default: roadmap only.

### Phase 10: Runtime discovery (allowlisted)

- **A1** Runtime dev and holdout log corpora with labels, committed alone, before the parsers run on them.
- **A2** Parsers (§5.6) with limits; endpoint matching from YAML with sources.
- **A3** `reconcile`: matched, static-only and shadow sets; shadow agents reported with evidence.
- **A4** Optional `probe wellknown` (§5.7): allowlist-gated, GET only, timeouts, size caps, no redirects off-allowlist, no auth headers, and a rate limit. Tests use a local HTTP fixture server on `127.0.0.1` only.
- **A5** Runtime holdout scored once at the phase boundary (`ORTHRUS_HOLDOUT_UNSEAL=phase-10`), totals only. The static holdout is re-scored as a regression check, totals only.

### Phase 11: Incident module

- **A1** `policy/incident/rules.yaml`: scope creep (a tool used that's absent from the manifest), actions outside allowlisted tools, new destinations not seen before `--as-of`, credential reads by unexpected agents, and bursts. Each rule cites its rationale.
- **A2** `incident scan` over the tlog, deterministic with `--as-of`.
- **A3** `incident report --window 48h`: a packaged report (Markdown + JSON) with a timeline, affected agents, verified log excerpt hashes, checkpoint verification status, and the cut-off actions taken. The template is framed around the 48-hour reporting request in §1.3, as an aid, not a legal filing.
- **A4** Fixture-based tests for each rule, plus a benign look-alike per rule.

### Phase 12: Packaging, Action, container, attestation and docs

- **A1** Dockerfile: pinned-digest base, non-root, `--read-only` compatible, no network needed at runtime; multi-arch build (`linux/amd64`, `linux/arm64`) verified locally with `docker buildx`.
- **A2** `action.yml` (composite or Docker) that runs `orthrus scan`, uploads SARIF to code scanning, and uploads HTML and MD as artifacts. A test workflow in this repo uses the local Action against `bench/dev`.
- **A3** `release.yml` (manual dispatch only): build, SBOM, `attest-build-provenance`, push to ghcr.io. **It does not run until I approve.**
- **A4** `docs/bill-alignment.md` complete: every row has evidence that resolves to a passing test.
- **A5** README complete per §12; `make metrics` fills every number.

### Phase 13: Release (gated by ADR-0003)

- **A1** Final holdout scoring `ORTHRUS_HOLDOUT_UNSEAL=phase-13`, totals only.
- **A2** Gate evaluation script prints each ADR-0003 condition with pass/fail and the version it implies (`1.0.0` or `0.x.y`).
- **A3** Ask me before tagging, pushing images, publishing the Action or listing it on the Marketplace.

---

## 11. First action

**Do Phase 0 only:**

1. Create `CLAUDE.md` with §0 verbatim.
2. Re-verify every entry in §5 against vendor docs (with access dates) and the bill facts in §1 against the govinfo text.
3. Write ADR-0001, ADR-0002, ADR-0003 and `docs/threat-model.md`.
4. Print the Phase 0 STOP block (for Phase 0, the "commands" are `ls`, `wc -l` and `diff` checks I can run, plus a list of anything in this prompt you found to be outdated).

Write no source code. Make no commits.

---

## 12. README requirements

The README must include:

- a one-line description; a quickstart (`uv`, Docker, Action);
- a supported-surfaces table (generated from policy YAML by `make metrics`);
- a results section (generated: tests, coverage, mutations, dev totals, holdout ledger totals, gate status).

**Limitations** (required, written plainly):

- Aligned with H.R. 10362 (119th) **as introduced**. That bill isn't law, it lapses on 2027-01-03 unless reintroduced, and no NIST standard exists. ORTHRUS is **not** "compliant" with anything and makes no certification claims.
- Static discovery can't see agents assembled dynamically at runtime, or code outside the scanned tree.
- Runtime discovery sees only the logs it's given. Encrypted traffic without SNI or DNS logs is invisible.
- Tail truncation after the last checkpoint can't be detected without external publication of checkpoints.
- Risk scores are heuristic, with weights justified in an ADR. They aren't a measure of actual harm.
- Well-known and DNS discovery rely on draft or experimental conventions.
- Evaluation before and after deployment (bill §2(a)(1)(E)) isn't addressed.
- Benchmark limits: corpus size, labeller (Claude Code) with one human sample review, and stratum shortfalls.

**Roadmap:**

- inline enforcement proxy;
- OpenTelemetry export;
- GitLab CI;
- more clients and frameworks;
- Merkle proofs (if not chosen);
- DNS discovery when a standard emerges;
- NIST alignment once a standard is published;
- MCP server implementations as a separate finding kind, outside agent metrics and the gate (ADR-0002 D2).
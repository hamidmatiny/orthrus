# ADR-0035: Incident rules over the tamper-evident log, and the 48-hour report aid

## Context

Phase 11 (BUILD_PROMPT §10 Phase 11, §5 `incident/`) adds two commands over the tamper-evident log (ADR-0028):

- **P11-A1** `policy/incident/rules.yaml` with five rules: scope creep (a tool used that is absent from the agent's manifest), actions outside allowlisted tools, new destinations not seen before `--as-of`, credential reads by unexpected agents, and bursts. Each rule cites its rationale.
- **P11-A2** `incident scan`, deterministic with `--as-of`.
- **P11-A3** `incident report --window 48h`: Markdown and JSON with a timeline, the affected agents, verified log-excerpt hashes, checkpoint verification status and the cut-off actions taken. It is framed around the 48-hour reporting request in BUILD_PROMPT §1.3, as an aid, not a legal filing.
- **P11-A4** fixture tests for each rule, each with a benign look-alike.

**What the log carries** (`schemas/tlog-entry-v1.schema.json`, `docs/tlog-format.md`). Each entry has `seq`, `prev`, `ts` (UTC, to the second), `agent_id`, `action`, `target` and flat `attrs`. `action` is one of `tool_call` (target: the tool's name), `outbound` (target: the destination), `file_write`, `credential_read` (target: the credential by reference, for example `env:OPENAI_API_KEY`) or `approval`. A cut-off is a `file_write` entry whose `attrs.operation` is `cutoff_apply` or `cutoff_revert` (ADR-0030 O5).

**What the log cannot say.** It records what the caller reported. ORTHRUS cannot see an action that was never logged, and only checkpointed entries are protected against later edits (ADR-0028). Entries after the last checkpoint are reported, but as unprotected.

**The 48-hour request** (BUILD_PROMPT §1.3; the letter and its press release, both read 2026-12-18). Letters dated 2026-10-27, announced on 2026-10-28, went from three House Democratic ranking members to five frontier AI developers (Anthropic, Google, Meta, OpenAI, SpaceXSI). The signers are Frank Pallone, Jr. (Committee on Energy and Commerce), Zoe Lofgren (Committee on Science, Space, and Technology) and Jamie Raskin (Committee on the Judiciary). The letter reads: "We expect that you will notify us within 48 hours of discovery of any such incident", and "To the extent that a discovered incident appears to involve critical infrastructure, we expect that you will notify us as soon as possible and no later than within 24 hours of discovery."
- It is a request in letters, not law.
- The letter's Request 1 lists what each incident account should include, among them the dates of the incident and of its discovery, the models involved, the networks accessed and how, and the steps taken on discovery. It sets no file format, so there is no template to align with. Some of these items can come from an agent log (dates, destinations reached, cut-offs taken); most cannot.
- It is addressed to model developers. Most ORTHRUS users are organisations running agents, not the addressees. The report is therefore an aid for collecting the facts an incident notice of this kind would need, whoever writes it.

## Options considered

### O1. Where an agent's expected tools come from
- **(a) Two sources, kept apart. Chosen.**
  - **Scope creep (I1)** compares a `tool_call` with the `tools` of the agent's **signed manifest** (ADR-0025). The manifest is what the agent's owner declared and signed. `--manifests DIR` names a directory of DSSE envelopes, and `--manifest-trust FILE` the keys allowed to sign them. That file is separate from the log's `--trust`, so a key trusted only to sign log checkpoints cannot vouch for a manifest. Each envelope's signature is checked as `manifest verify` checks it, against the key validity windows on `--as-of`; the deployed code is not re-scanned. An envelope that fails is refused (exit 2) rather than skipped, because a forged or expired manifest could hide scope creep. An agent in the log with no manifest is reported by I1 as `no_manifest` on its first action.
  - **Outside allowlisted tools (I2)** compares a `tool_call` with an operator-written **expectations file** (`--expect FILE`, `schemas/incident-expect-v1.schema.json`): per agent, the tools the operator approves. It may be narrower than the manifest; for example the manifest declares a shell tool that the operator has not approved for production.
- (b) One source, the manifest. Rejected: I1 and I2 would be the same rule.
- (c) Infer expected tools from the log's own history. Rejected: an agent that misbehaved from its first day would teach the rule that misbehaving is normal.

### O2. The time model
- **(a) `--as-of DATE` splits the log. Chosen.** Entries with `ts` before `DATE T00:00:00Z` are the **baseline**; entries at or after it are **examined**. `scan` examines every entry from `--as-of` on. `report --window 48h` examines `[as-of, as-of + window)`. No command reads the clock (§0.7); `--as-of` is required, with no default from today's date, so the same log and arguments always give the same output.
- (b) The window ends at the time of the run. Rejected: it reads the wall clock and is not reproducible.
- (c) A window ending at `--as-of`. Considered. It reads more naturally ("the 48 hours before discovery"), but then "not seen before `--as-of`" (P11-A1) would put the whole window inside the baseline. Recorded in `docs/todo.md` in case the operator prefers it.

### O3. The rules (P11-A1)
- **(a) Five fixed rule kinds whose thresholds and matching options are policy data. Chosen.** The rule logic is code; `policy/incident/rules.yaml` holds, per rule, an ID, a severity, the parameters and a `source` (an ADR or a URL with an access date). Each rule fires on examined entries only:
  - **I1 `scope_creep`**: a `tool_call` whose target is not the name of a tool in the agent's verified manifest, or an agent with no manifest (`no_manifest`).
  - **I2 `tool_not_allowlisted`**: a `tool_call` whose target is not in the agent's `tools` in the expectations file. An agent absent from the file has no approved tools.
  - **I3 `new_destination`**: an `outbound` entry whose destination, normalised as `runtime ingest` normalises hosts (ADR-0033 O3), appears in no baseline `outbound` entry from any agent. It fires once per destination, on its first examined entry, and lists the agents that reached it.
  - **I4 `unexpected_credential_read`**: a `credential_read` whose target is not listed for that agent under `credentials` in the expectations file.
  - **I5 `burst`**: at least `min_actions` entries by one agent within `window_seconds`, counting every action. It fires once per maximal run, on the run's first entry, with the run's first and last `seq` and its size. Defaults: 60 actions within 60 seconds, a starting point recorded as an ADR decision rather than a published threshold (no source gives one); operators tune it in their own policy copy.
  - **Not evaluated.** Without `--manifests`, I1 is not run; without `--expect`, I2 and I4 are not run. The output says which rules were not run and why, so a missing input never reads as "no incidents".
- (b) A general expression language in YAML. Rejected: a second language to secure and test, for five rules.
- (c) Statistical anomaly scores. Rejected: not reproducible without training data the tool does not have, and hard to explain in a report.

### O4. Which entries are trusted
- **(a) Verify first, scan the intact prefix, mark protection per finding. Chosen.** Both commands run `log verify` against `--trust` first and embed its result (`tlog-verify-v1`).
  - Only the **readable, intact prefix** (the entries before the first sequence, schema or link failure) is scanned. Entries after a failure are not scanned, and the output says how many were left out.
  - Each finding cites its entry's `seq`, the SHA-256 of the entry's canonical bytes (`entry_bytes`, RFC 8785) and its `prev`. It is marked `checkpointed: true` when `seq` is at or below the last verified checkpoint, else `false`: the entry is in the chain but not yet protected by a signature.
  - A log that fails verification still yields a report. Its findings are evidence of what the log says, and the verification failure is the first item in the report.
- (b) Refuse a log that fails verification. Rejected: the failure itself is what an incident responder most needs to see, together with whatever the intact prefix shows.

### O5. Report format (P11-A3)
- **(a) A JSON document (`schemas/incident-v1.schema.json`) and Markdown rendered from it. Chosen.** `scan` writes JSON. `report` writes both, `incident-report.json` and `incident-report.md`, to `--out`. The report has:
  - a header: log ID, window start and end, policy versions, input SHA-256 values (log files, expectations file, manifests), tool version;
  - **checkpoint verification**: the `log verify` result, verified-through `n`, the entries left out and why;
  - **timeline**: findings ordered by `ts`, then `seq`, then rule ID;
  - **affected agents**: each agent with findings, its finding count per rule and its first and last examined `ts`;
  - **log excerpts**: for each finding, `seq`, `ts`, `action`, `target`, the entry hash and `checkpointed`. Attribute values are not copied; the entry is identified by its hash, so a reader holding the log can check it;
  - **cut-off actions**: every `cutoff_apply` and `cutoff_revert` entry in the window, with its file, agent and before and after SHA-256;
  - **a fixed framing paragraph**: it attributes the request to the letters (dated 2026-10-27, announced 2026-10-28, the three signers and their committees), states both the 48-hour request and the 24-hour request where critical infrastructure appears to be involved, and points to `--window 24h` for that case. It says the letters are a request, not law, and the report is an aid, not a filing and not a legal assessment, covering only what the log recorded.
- (b) HTML. Rejected for now: Markdown and JSON are what P11-A3 asks for; the HTML renderer (ADR-0024) can be added later.

### O6. Output safety
- **(a) The report rules from ADR-0024. Chosen.** Every string from the log (agent IDs, targets) is untrusted. Markdown escapes it as ADR-0024 does, and nothing from `attrs` is copied except the fixed cut-off fields, which are SHA-256 values and a root-relative path. Credential targets are references by contract (ADR-0028 O4); the report prints them as the log stores them and states that duty.
- **Limits.** The log is read with the existing per-line limit and the file-size limit. Findings per rule are capped by `max_findings_per_rule` in the rules file; once the cap is reached, further findings are counted, not listed, and the output says so.

### O7. CLI and exit codes
```
orthrus incident scan TLOG --as-of YYYY-MM-DD --trust FILE [--manifests DIR --manifest-trust FILE] [--expect FILE] [--out FILE] [--policy DIR]
orthrus incident report TLOG --as-of YYYY-MM-DD [--window 48h] --trust FILE [--manifests DIR --manifest-trust FILE] [--expect FILE] --out DIR [--policy DIR]
```
- `--window` accepts `<n>h` with `n` from one to 720 hours; `48h` is the default. Where an incident appears to involve critical infrastructure, the letters ask for 24 hours: `orthrus incident report LOG --as-of DATE --window 24h --trust FILE --out DIR`.
- Exit 0: no findings and the log verified. Exit 1: at least one finding, or the log failed verification. Exit 2: usage, policy or input error, including a manifest that fails verification. Exit 3: a safety limit.

## Decision

- **O1(a):** manifests for scope creep, an operator expectations file for allowlisted tools and credentials.
- **O2(a):** `--as-of` splits baseline from examined entries; the window starts at `--as-of`.
- **O3(a):** five fixed rule kinds, thresholds as sourced policy data, rules not run are reported.
- **O4(a):** verify first, scan the intact prefix, mark each finding checkpointed or not.
- **O5(a):** `incident-v1` JSON with Markdown rendered from it, with a fixed framing paragraph.
- **O6(a), O7:** ADR-0024 escaping, no attribute values copied, capped findings; the commands and exit codes above.

## Consequences

- **The rules see only what was logged.** An agent that does not log, or logs falsely, is invisible to them. The report says so.
- **I2 and I4 need operator work.** Without an expectations file they do not run, and the output says so.
- **I5's default is a judgement, not a measurement.** No corpus of real agent logs with labelled incidents exists in this project; the rules are tested on fixtures with a benign look-alike each, and their accuracy on real logs is not measured.
- **No benchmark.** Like ADR-0034, this phase adds no scored corpus. The README says the incident rules are tested, not benchmarked.
- **Framing.** The report never says that it meets the request, only that it is an aid for preparing a report (§0.12).

## Sources

- BUILD_PROMPT §1.3, §5, §10 Phase 11; ADR-0024 (escaping), ADR-0025 (manifests and signatures), ADR-0028 (log format and verification), ADR-0030 O5 (cut-off entries), ADR-0033 O3 (host normalisation).
- RFC 8785, JSON Canonicalization Scheme: https://www.rfc-editor.org/rfc/rfc8785 (accessed 2026-12-18).
- RFC 3339, Date and Time on the Internet: Timestamps: https://www.rfc-editor.org/rfc/rfc3339 (accessed 2026-12-18).
- Letter of 2026-10-27 from Ranking Members Frank Pallone, Jr., Zoe Lofgren and Jamie Raskin to Anthropic (the copy sent to Anthropic; the other four letters are linked from the press release): https://democrats-energycommerce.house.gov/sites/evo-subsites/democrats-energycommerce.house.gov/files/evo-media-document/2026.10.27-multi-committee-letter-re-ai-incident-reporting-to-anthropic.pdf (accessed 2026-12-18).
- House Committee on Energy and Commerce Democrats, press release "House Democratic Committee Leaders Request Frontier AI Companies Report Misalignment & Safety Incidents to Congress Within 48 Hours" (2026-10-28), which links all five letters: https://democrats-energycommerce.house.gov/media/press-releases/house-democratic-committee-leaders-request-frontier-ai-companies-report (accessed 2026-12-18).

## Status

Accepted, 2026-12-18 (Phase 11).

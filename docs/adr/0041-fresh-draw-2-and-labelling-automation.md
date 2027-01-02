# ADR-0041: Fresh draw #2, Amendment A3, and automated labelling

## Context

- Draw #1 was withdrawn before any scoring and is dev set dev3 (ADR-0039). The ADR-0003 A2 fresh-set conditions therefore need a second draw, after the recall round (ADR-0040).
- **Draw #1's yield:** 17 positives in 8 of its first 15 repositories, after the architect's review (ADR-0037 O7). At that yield, A2's stop rule (at least 60 positives in at least 20 repositories) needs roughly 50 repositories, within A2's cap of 80.
- **Labelling was the bottleneck:**
  - The labeller (Grok, in chat) was rate-limited, and five of its chats were deleted.
  - Each answer was copied by hand.
  - Three answers failed the check on a prompt gap.
- **The ADR-0003 formula measures progress, not adequacy (operator, 2026-12-30).** Its recall bar is relative to the sealed baseline: it gave 0.6380 from a baseline of 0.3190. A detector can pass it while missing a third of the agents on a surface an operator relies on.

## Options considered

### O1. Draw #2 procedure
- **(a) The A2 procedure again, with a new salt, a capture after the recall round, and a new freeze. Recommended.** In order:
  1. The recall round ends (ADR-0040): its last fix line is in the ledger, and the OSS holdout has been scored under `phase-13-recall`.
  2. **Amendment A3 is adopted** (O2 below), before anything is captured.
  3. The commit that records this ADR's decisions is tagged `detector-frozen-draw2`, and `FREEZE_TAG` in `bench/freeze.py` names that tag. The guard then applies again as soon as `bench/fresh/` exists.
  4. **New salt:** `orthrus-adr-0041-fresh-draw-2`, committed before the capture. A salt fixed after the recall round cannot have been chosen to favour the fixed detector, because the candidates are not yet known.
  5. **Capture once**, after the freeze tag, with A2's seven topics and ADR-0037 O1(b)'s qualifiers. `collect` refuses to run again.
  6. **Walk** in salted order, under the same eligibility rules. Exclude every repository already in a set, now including dev3's 15 (`OTHER_SETS`).
  7. **Labels:**
     - the kit, then `bench/label_bot.py` (O3);
     - the mechanical check;
     - the review (O3(a));
     - `bench(labels): fresh …` commits, after the operator's "go" and **before any scan**.
  8. **Score once,** totals only, under `ORTHRUS_FRESH_UNSEAL=phase-13`.
- (b) Continue draw #1's walk past its first 15 repositories. Rejected: the list was captured before the recall round, and its first repositories are now seen.

### O2. Amendment A3 to ADR-0003 (draft, for the operator; not adopted)
- **(a) Per-surface recall floors on the fresh set, plus the draw #2 substitution. Adopted (operator, 2026-12-30), without the draft's F13.** The text is in ADR-0003, Amendment A3. In short:
  - **Stricter only.** A3 adds conditions F8 to F13 and changes none of A2's.
  - Its one non-threshold change is procedural: A2's conditions apply to draw #2, with the new salt and capture, because draw #1 was withdrawn unscored.
  - **F13 is dropped (operator, 2026-12-30):** A2's F4 already covers precision.
  - **Judged or reported only (operator, 2026-12-30).** The gate report lists every surface either as judged, with pass or fail, or as "reported only (n < minimum)". A surface that was not judged never counts as passed.
  - **A minimum positive count per surface,** so a floor is never judged on a handful of examples. Below the minimum, the surface is reported only, with no pass or fail.
- (b) Keep A2 alone. Rejected by the operator: A2's bars are relative, and a relative bar does not show that the detector is adequate on any surface.

### O3. Labelling: automation through the Gemini API free tier (operator, 2026-12-30)
- **(a) `bench/label_bot.py`, sending each kit folder to Gemini. Chosen by the operator.** The operator's conditions:
  - **The key:** read only from `GEMINI_API_KEY`. It is never written to the repository, to any log, to `answer.md`, or to any file the script writes. A test fails if any tracked file contains a string shaped like a Google API key.
  - **One request per repository,** with the same prompt template (`docs/fresh-set-labelling-prompt-template.md`, filled as `prompt.md`).
    - The request is `prompt.md` plus every text file of the pinned tree with line numbers (`<n>: <line>`), read from the verified cache: the tree the anchor check uses.
    - The reply is saved as `answer.md` in the folder.
    - `scripts/fresh_kit.py check` runs after each reply.
    - A failed check is reported, never retried automatically. A follow-up for a folder (the checker's errors, or the architect's questions) is sent only when the operator runs the script for it, and is recorded in `labeller.json`.
  - **The labeller is recorded per repository** in `labeller.json`, copied into `bench/fresh/<owner>__<name>/` with the labels. It holds:
    - the model requested (`gemini-3.8-flash`) and the `modelVersion` the API returns;
    - the request time (UTC) and the number of requests made for the folder;
    - the SHA-256 of `prompt.md` and the tree's `tree_sha256`.
  - **The architect's review, before any label commit:**
    - every positive label;
    - plus a seeded random 20% of the repositories that have no positive (rounded up, at least one). The seed is the SHA-256 of the committed `bench/fresh/manifest.yaml`.
    - The review is listed in a review file like `positives-for-review.md`.
    - **Corrections (operator, 2026-12-30):**
      - The architect's review produces **questions only**.
      - `label_bot.py` sends them back to the same model, as a follow-up in the same conversation, and the model makes the changes.
      - Both answers are kept in `answer.md`, the first and then the follow-up. The checker reads the last JSON block.
      - **No label is edited by Claude**, so A2's rule that labels are "validated and never edited by Claude" stands unchanged.
  - **Nothing is sent without `--send`, and the operator runs the `--send` step.** Without `--send`, the script prints each folder's request size and estimated tokens, and sends nothing.
  - **Pacing:**
    - one request at a time;
    - on HTTP 429 it waits for the server's `RetryInfo` delay, and otherwise stops;
    - it stops for the day at the daily quota;
    - each request's time, folder and size go in a log under `~/.cache/orthrus/`, never the key.
  - **No detector, scanner or scorer runs on the trees.** The script reads files, sends them, saves replies and runs the mechanical check, as ADR-0037 O5 allows.
  - **Independence:**
    - Gemini is a different AI family from Claude, which builds the detector (ADR-0026 O1).
    - One labeller labels the whole draw. If the model version changes mid-draw, `labeller.json` shows it, and the operator decides whether to restart.
- (b) Labelling by hand in a chat. The fallback if the free tier stops part-way.

### O4. Which free tier (vendor documentation, read 2026-12-30)
- **(a) Google Gemini API, free tier, model `gemini-3.8-flash`. Chosen by the operator.**
  - **Context:** 1,048,576 input tokens and 65,536 output tokens. The script refuses a request over the input limit and leaves that folder for hand labelling.
  - **Price:** its free-tier input and output are "Free of charge".
  - **Rate limits:**
    - Google's documentation does not publish free-tier RPM, TPM or RPD for text models. It says limits "can be viewed in Google AI Studio".
    - "Rate limits are applied per project, not per API key."
    - "Requests per day (RPD) quotas reset at midnight Pacific time."
    - "Specified rate limits are not guaranteed and actual capacity may vary."
  - **Terms of unpaid services**, Gemini API Additional Terms, effective 23 March 2026:
    - Google "uses the content you submit to the Services and any generated responses to provide, improve, and develop Google products and services and machine learning technologies";
    - "human reviewers may read, annotate, and process your API input and output";
    - "Do not submit sensitive, confidential, or personal information to the Unpaid Services";
    - "You may use only Paid Services when making API Clients available to users in the European Economic Area, Switzerland, or the United Kingdom";
    - "You must be 18 years of age or older to use the APIs."
  - **Privacy (operator's reasoning, 2026-12-30):** every fresh-set repository is public open-source code under a permissive licence, at a public pinned commit. The prompt is this repository's own public template. Sending them to the free tier therefore exposes nothing that is not already public. No secret of this project, no key and no private data of the operator is sent.
- (b) Groq, free plan. Rejected:
  - the only published table is the "base limits for the Developer plan";
  - in it, the large text models allow 8K tokens a minute, too small to send a repository in one request.
- (c) Mistral, free mode. Rejected: its documentation says free mode includes "no API usage".
- (d) xAI (Grok, the draw #1 labeller) through its API. No free tier is documented on its models page.

### O5. Stopping rule (operator, 2026-12-31, recorded before the draw #2 freeze)

- (a) **The rule. Adopted.**
  1. Draw #2 is scored once. If it passes Amendment A3, the release uses its numbers.
  2. If it fails, one more recall round is allowed. That round's fixes may be written from draw #2's per-surface results. They are judged on a brand-new draw #3, with its own freeze tag and its own salt, scored once.
  3. Whatever draw #3 shows, the release then goes out with honest per-surface numbers and the known limits listed in the README Limitations. No further rounds.
  4. No floor is lowered at any point.
  5. Every release note says "aligned with", under the framing rule of BUILD_PROMPT §0.12, and makes none of the claims that rule forbids.
- (b) Keep running recall rounds until A3 passes. Rejected by the operator: each round fitted to a scored draw spends that draw's independence, and the rounds could go on without end.

### Implementation of O1(a) and O3(a) (2027-01-01, recorded before the code)

- **A3 already adopted.** Amendment A3's text is in ADR-0003 since `47f0ca9` (2026-12-30), without F13. Nothing is added to it, and no floor changes.
- **Freeze and salt.** `bench/freeze.py` names `detector-frozen-draw2`, and `scripts/select_fresh.py` uses the salt `orthrus-adr-0041-fresh-draw-2`, both committed before the tag and the capture (`340a91a`).
- **What A3's labelling clause needs before any label:**
  - The labels schema gains the agent-CLI `framework` values `qwen-code` and `kimi-cli`.
  - The prompt template names them, names the six `model_provider` values of ADR-0050, adds `qwen` to the agent-CLI search list, and carries A3's sentence: an agent-CLI `framework` value for every agent-CLI launch, and `custom` only for hand-written loops.
- **The request.** `bench/label_bot.py` sends `prompt.md`, as `scripts/fresh_kit.py kit` fills it from the template, followed by the files. Three passages of the template assume a ZIP and code execution, which the API request does not have. The script replaces exactly those three passages, and fails closed if any of them is not found exactly once. The rules and the output format are sent unchanged.
  1. The two ZIP bullets under "The repository" become: the files are below, each line written as `<n>: <line>`, and the prefix is never part of an anchor.
  2. Step 1 of "How to work" (unzip, strip the top folder) becomes: the paths are already relative to the repository root.
  3. The self-check section asks for the same checks, done by reading the numbered lines rather than by running code, and says the mechanical check runs on the answer.
- **The files.** The request carries every UTF-8 text file of the verified cached tree: no NUL byte, at most 1 MiB. Files under the directories the prompt tells the labeller to ignore are left out. Every file left out is listed by path at the end of the request, with its reason.
- **Size.** The estimate is characters divided by four, because counting tokens through the API would send the repository. An estimate over 1,048,576 input tokens is refused, and the folder is left for hand labelling.
- **The API.** The script calls `generateContent` for `gemini-3.8-flash`, with the key in the `x-goog-api-key` header and never in the URL.
  - A follow-up re-sends the earlier turns as the conversation, then the new user turn.
  - The follow-up text is either the checker's own message (`check.txt`) or the architect's questions (`questions.md`, questions only).
  - The script refuses to run while `architect_relabel.md` exists, because that file edits labels, which draw #2 forbids.
- **The answers.** `answer.md` keeps every answer in order, each after a turn marker line (`<!-- label_bot turn N -->`). The checker reads the last turn only, and it still rejects a turn that has more than one JSON block. An `answer.md` without markers is read whole, as before.
- **The log.** It is kept at `~/.cache/orthrus/label_bot.log`. Each line holds the UTC time, the folder, the request's bytes and estimated tokens, the HTTP status and the model version. The key never appears in it.
- **Without `--send`** nothing goes on the network. The script prints, per folder, what it would send: the file count, the files left out, the bytes and the estimated tokens.

### Prompt wording for the API request (operator, 2027-01-02)

The request has no ZIP and no code execution, so `bench/label_bot.py` replaces these passages of `prompt.md` and fails closed if any of them is not found exactly once. Everything else is sent unchanged: the rules, the fields and the output format. The operator approved passages 1 to 3 on 2027-01-02, and gave the wording of 4 and 5 the same day.

1. **"The repository" bullets.** "I have uploaded the ZIP … using code execution" and "If you cannot run code on the uploaded ZIP, say so … and stop" become three bullets:
   - every text file is included after the prompt, each under `=== FILE: <path> ===`, with each line written as `<n>: <line>`;
   - line numbers come from the prefixes, never counted, and the prefix is never part of an anchor;
   - the files left out are listed at the end.
2. **Step 1.** "Unzip. If the ZIP contains a single top-level folder, strip it …" becomes: the paths in the `=== FILE:` lines are already relative to the repository root.
3. **The self-check heading and its first sentence.** "self-check with code" and "Run this check … Show its output." become "self-check" and: make the script's checks by reading the numbered lines; report the result in the form of its last line; the same checks run mechanically on the answer.
4. **Searches.**
   - Step 3's "and print each search with its hit count:" becomes: "List each search you made by reading the files, and the number of matching lines you found. Do not claim to have run code."
   - The answer's item 1 (Search log) uses the same words.
5. **The self-check script.**
   - The script keeps only the list of checks to apply by reading. Its `root = … UNZIPPED HERE` line is removed, and its `open("labels.json")` line becomes a comment that names the answer's JSON object.
   - The answer's item 3 asks for the result of those checks, applied by reading and ending with `problems: 0`, instead of the script's output.

## Decision

Adopt O1(a), O2(a) (Amendment A3, without F13), O3(a) and O4(a) (operator, 2026-12-30).

Adopt O5(a), the stopping rule (operator, 2026-12-31).

## Consequences

- Draw #2 cannot start until the recall round ends, A3 is adopted and the new freeze tag exists.
- Draw #3, if it happens, needs its own salt and freeze tag, chosen and committed before its candidate list is captured (O5).
- Labelling no longer needs copy and paste, and the check runs at once. The model sees only the repository and the prompt. The architect's review and the operator's 20-label sample (§0.11) are therefore the independent checks, and both stay.
- A vendor change to free-tier limits or terms can stop the script part-way. The draw then continues by hand (O3(b)), with the labeller recorded per repository.

## Appendix: Amendment A3 as drafted (superseded by the adopted text in ADR-0003)

> **Amendment A3: per-surface floors on the fresh set, and draw #2** (draft, 2026-12-30)
>
> Added after fresh draw #1 was withdrawn unscored (ADR-0039), and before draw #2 is captured. **It only adds conditions.** No A2 condition is changed.
>
> **Draw #2.** A2's procedure, conditions and stop rule apply to draw #2 (ADR-0041 O1(a)). The salt is `orthrus-adr-0041-fresh-draw-2`. The candidate list is captured once, after the commit that adopts A3. A2's salt and capture record draw #1, which is dev set dev3 and is never scored as the fresh set.
>
> **Surfaces.** Each positive fresh-set label has exactly one surface, assigned mechanically by the gate script from its `kind`, its anchor and its `framework` attribute:
>
> | Surface | Labels |
> |---|---|
> | S1 MCP config at a documented location | `mcp_server_config` in a file at a location listed in ADR-0001 Appendix A.1 |
> | S1b MCP config by reference | any other `mcp_server_config` (a file named by `--mcp-config` or by a plugin manifest) |
> | S2 known CI agent action | `ci_agent` whose anchor is a `uses:` line naming an action in `policy/surfaces/ci.yaml` |
> | S2b other CI agent step | any other `ci_agent` |
> | S3 documented framework constructor | `framework_agent` whose `framework` is a framework value other than `custom`, `openai-sdk`, `anthropic-sdk` and the agent-CLI values |
> | S4 agent-CLI launch | `framework_agent` whose `framework` names an agent CLI |
> | S5 hand-written tool loop | `framework_agent` whose `framework` is `custom`, `openai-sdk` or `anthropic-sdk` |
> | S6 other | `k8s_workload`, `managed_cloud_agent` |
>
> **Conditions.** A release is `1.0.0` only if, in addition to every existing condition:
>
> | | Condition | Threshold | Minimum positives to judge |
> |---|---|---|---|
> | F8 | S1 recall | ≥ 0.95 | 20 |
> | F9 | S2 recall | ≥ 0.95 | 20 |
> | F10 | S3 recall | ≥ 0.95 | 20 |
> | F11 | S4 recall | ≥ 0.90 | 10 |
> | F12 | S5 recall, printed in its own section of the gate report | ≥ 0.70 | 10 |
>
> - **Below the minimum,** a surface's recall is printed with "reported only" and no pass or fail. S1b, S2b and S6 are always reported only.
> - **Why these minimums:** the minimum is the smallest count at which the floor tolerates at least one miss: 1 / (1 − 0.95) = 20 and 1 / (1 − 0.90) = 10. For S5 the formula gives 4, raised to 10 so that one repository cannot decide it.
>
> **Labelling for A3.** The prompt tells the labeller:
> - to use an agent-CLI `framework` value for every agent-CLI launch;
> - to use `custom` only for hand-written loops.
>
> The schema gains values for agent CLIs it does not list yet (for example `qwen-code`, `kimi-cli`), before draw #2 is labelled. In dev3, a Qwen Code launch had to be labelled `custom`.

**Notes for the operator on the draft (not part of A3), with the operator's answers of 2026-12-30:**
- **Will the floors be judged?** At draw #1's mix (S1 5, S3 1, S4 5, S5 6 of 17 positives), a draw of about 60 positives would hold about 18 S1, 4 S3, 18 S4 and 21 S5 positives, and probably no S2. So F11 and F12 would likely be judged; F8 is borderline; F9 and F10 would likely be "reported only". If F9 and F10 must be judged, the stop rule would need per-surface minimums, which makes the draw larger and may reach the cap of 80. That is a choice for the operator.
- **F13 and A2's F4.** F4 already requires micro and per-repository precision ≥ 0.80. As drafted, F13 adds nothing unless "overall" means something F4 does not cover, such as pooled over every surface including S6.
- **A2 says labels are "validated and never edited by Claude".** The architect's corrections to draw #1 (R04) were made by Claude, which A2 allowed for draw #1 only because that draw was later withdrawn. For draw #2, the architect's review should end in one of two ways:
  - questions sent back to the labeller, which then re-answers;
  - or corrections the operator makes or approves one by one, recorded with their reasons.

  It should not end in edits by Claude. Otherwise A3 must say explicitly that it relaxes A2 here, and then it is no longer stricter only.
  - **Answered:** questions only, re-answered by the same model (O3(a)).
- **Answered on F13:** dropped. **Answered on the floors:** kept as drafted. A surface that is not judged is reported as such and never counts as passed.

## Sources

- Google, "Rate limits", Gemini API: https://ai.google.dev/gemini-api/docs/rate-limits (redirects to aistudio.google.com/docs/rate-limits), accessed 2026-12-30.
- Google, "Gemini API Additional Terms of Service": https://ai.google.dev/gemini-api/terms (effective 23 March 2026), accessed 2026-12-30.
- Google, model page "Gemini 3.8 Flash": https://aistudio.google.com/docs/models/gemini-3.8-flash (token limits, free-tier pricing), accessed 2026-12-30.
- Google, "Billing": https://aistudio.google.com/docs/billing ("New accounts begin on the Free Tier"), accessed 2026-12-30.
- Groq, "Rate Limits": https://console.groq.com/docs/rate-limits, accessed 2026-12-30.
- Groq, "Services Agreement": https://console.groq.com/docs/legal/services-agreement (last modified 22 June 2026), accessed 2026-12-30.
- Mistral, "Usage and rate limits": https://docs.mistral.ai/admin/user-management-finops/tier, and "Error glossary": https://docs.mistral.ai/resources/error-glossary, accessed 2026-12-30.
- xAI, "Models": https://docs.x.ai/docs/models (redirects to docs.grok.com), accessed 2026-12-30.
- ADR-0001 Appendix A.1; ADR-0003 A2; ADR-0026 O1; ADR-0037 O1, O5 to O7; ADR-0039; ADR-0040.

## Status

Accepted 2026-12-30 (operator): O1(a), O2(a) without F13, O3(a) with corrections as questions only, and O4(a). O5(a), the stopping rule, added 2026-12-31 before the draw #2 freeze.

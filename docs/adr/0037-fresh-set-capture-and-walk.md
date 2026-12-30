# ADR-0037: Capturing and walking the fresh final evaluation set

## Context

ADR-0003 Amendment A2 (adopted 2026-12-13) fixes how the fresh set is drawn:

- the seven topics;
- one GitHub repository search per topic, with any query that reaches the result cap split by creation date;
- the exclusions;
- ADR-0012's eligibility rules, unchanged;
- the salted SHA-256 order;
- the stop rule (at least 60 positive labels in at least 20 repositories);
- the cap of 80 labelled repositories.

ADR-0026 O4 records why. This ADR records how `scripts/select_fresh.py` implements A2, and two points that A2 leaves open.

**Facts checked on 2026-12-19 with `gh api search/repositories` (`total_count` only; no candidate list was kept):**

| Topic | `topic:<t>` | `topic:<t> stars:>=10` | `topic:<t> stars:>=10 archived:false` | `topic:<t> stars:>=10 fork:false archived:false pushed:>=2025-12-19` |
|---|---|---|---|---|
| `ai-agent` | 59247 | 5992 | 5907 | 5762 |
| `ai-agents` | 548083 | 16095 | 15839 | 15408 |
| `agentic-ai` | 33232 | 3541 | 3464 | 3192 |
| `llm-agent` | 4233 | 631 | 613 | 505 |
| `llm-agents` | 11777 | 1052 | 1038 | 988 |
| `autonomous-agents` | 7367 | 891 | 851 | 783 |
| `multi-agent-systems` | 8574 | 828 | 802 | 621 |

- **Search limits.** The search API returns "up to 1,000 results for each search", in pages of at most 100. It allows 30 requests a minute when authenticated.
- **The literal form is large.** Taken literally, A2's queries return about 673,000 repositories before de-duplication; `ai-agents` alone returns about 548,000. Capturing them needs at least 6,730 page requests plus the splitting probes, which is about four hours at the rate limit. A list of names alone is over 20 MB of JSON.
- **The stars rule removes most candidates.** At least 10 stars is one of the eligibility rules, and it removes about 96% of them.

## Options considered

### O1. The query form (Q1, for the operator)
- (a) **Literal A2:** `topic:<t>`, split by `created:`, nothing else. Every candidate is kept, and the manifest records why each walked candidate is skipped. Cost: about four hours of capture, and a `candidates.json` of over 20 MB committed to the repository.
- **(b) Add the A2 rules that search can apply exactly: `topic:<t> stars:>=10 archived:false`, split by `created:`. Recommended.**
  - Both qualifiers are rules that A2 already fixes ("archived repositories", "at least 10 stars"). A candidate they remove would be skipped in the walk anyway, so the walk takes the same repositories in the same order.
  - Repository search leaves forks out unless the query asks for them (`fork:true` or `fork:only`), so the literal form already excludes forks. Any fork that still appears is skipped by ADR-0012's cheap rules.
  - **One difference.** Under (a) the star count is read when the walk reaches a repository; under (b) it is read at capture time. A repository that crosses 10 stars between the two moments is treated differently. The walk follows the capture by hours, so the difference is negligible, and the captured count is the one recorded.
  - `pushed:` is left out on purpose. ADR-0012 measures activity by the date of the last commit on the default branch, not by GitHub's `pushed_at`, so the two are not the same rule.
  - The capture is 28,514 names before de-duplication (the sum of the fourth column), about 300 page requests.
- (c) Sample a fraction of the literal list. Rejected: A2 fixes the whole union as the candidate list, and sampling would add a second random step that A2 does not have.
- **Operator decision (2026-12-29): (b).**

### O2. The owner exclusion (Q2, for the operator)
- **The two records disagree.** ADR-0026 O4 says "exclusion of every repository *and owner* already in any set". ADR-0003 A2, which governs the draw, lists only repositories, plus every repository owned by the operator.
- **(a) Follow A2: exclude repositories, not owners. Recommended.** A2 is the adopted gate text. It was written after ADR-0026 O4 and lists every draw rule explicitly.
- (b) Also exclude every owner of a repository in an existing set. This is stricter. It would have to be recorded as a clarification of A2 before the capture.
- **Operator decision (2026-12-29): (a).**

### O3. Splitting a query that reaches the cap
- **(a) Bisect the creation-time range. Chosen.**
  - Search `created:<lo>..<hi>`, from 2007-10-01 (before GitHub's first repository) to the capture time.
  - If a range's `total_count` reaches 1,000, halve it at the second and search both halves, until no part reaches the cap.
  - If a one-second range still reaches the cap, that is an error, not a silent truncation.
  - Every leaf query is logged with its `total_count` and the number of names actually collected. `short_queries` counts the leaves where fewer names came back than reported, because the search index can be inconsistent between pages.
  - A response with `incomplete_results: true` (the search timed out, and results may or may not be complete) is retried twice. A third such response stops the capture.
- (b) Split by fixed calendar days. Rejected: on some days, recent `ai-agents` repositories exceed the cap, and fixed slices would need a fallback anyway.

### O4. The walk, pins and stop rule
- **(a) Chosen.**
  - **Order.** Candidates are walked in A2 order: the SHA-256 of `orthrus-adr-0003-a2-fresh-set`, a newline and the lower-case `owner/name`, ascending.
  - **Checks.** Each candidate is checked in this order, and the same code as ADR-0012 applies its rules, unchanged:
    1. the A2 exclusions: owned by the operator, or already in the `dev2`, `oss_holdout`, `clean`, `author_dev` or `author_holdout` manifest;
    2. ADR-0012's cheap rules (`select_holdout.cheap_reason`);
    3. ADR-0012's expensive rules, with the 12-month floor counted from the capture date (`select_holdout.expensive_reason`);
    4. the pin: tarball size, and the licence at the pinned commit.
  - **Recorded.** Every network answer is cached in `bench/fresh/walk.json`, and `walk --offline` repeats the walk exactly from the committed files. Every skipped candidate is listed in the manifest with its reason, as A2 requires.
  - **Batches.** `walk --next N` pins the first N eligible repositories in order (at most 80), and the labeller labels them in that order.
  - **Stopping.** `stop` reads the committed label files in manifest order, up to the first unlabelled one, and applies the stop rule. Labelling stops at the first repository where the rule is met. Repositories pinned after that point are removed from the manifest before any scan, and the removal is recorded.
  - **Strata.** The manifest stratum comes from GitHub's primary language and is informational. F6 (the transfer floor) uses each label's own language (ADR-0002 D5).
  - **No ORTHRUS code reads the trees.** The script fetches metadata and tarball hashes only, and it never imports a detector, scanner or scorer.
- (b) Pin all 80 up front. Rejected: it downloads and hashes repositories that the stop rule may never reach.

### O5. Labels
- **(a) As ADR-0026 O1(a), with a labelling kit (operator, 2026-12-29). Chosen.**
  - **The kit.** For each pinned repository, in walk order, Claude prepares `~/orthrus-labelling/<NN>-<owner>__<name>/` (outside the repository) with:
    - `repo.zip`: the tree of the pinned commit, taken from the verified tarball, with no top-level folder;
    - `prompt.md`: `docs/fresh-set-labelling-prompt-template.md` with the repository and the commit filled in. Its `corpus` value is `fresh`, which the labels schema's `corpus` pattern now accepts.
  - **Labelling.** The operator runs the independent labeller (another AI family) and saves its reply as `answer.md` in the same folder.
  - **Checking.** Claude extracts the reply's JSON block and checks it mechanically, without editing a label:
    - the labels schema and the loader's rules (`bench/labels.py`), including that `tools` lists are sorted;
    - the anchors, against the pinned tree.
  - **Reporting.** Claude reports only the folders that fail, with the errors written so they can go straight back to the labeller. `~/orthrus-labelling/status.md` holds one row per repository, plus the running stop-rule count.
  - **Committing.** A file that passes goes into `bench/fresh/<owner>__<name>/labels.yaml` byte for byte (JSON is YAML), with only the O7 decisions applied, and the reply is kept beside it as `labeller_report.md`. Labels go in `bench(labels): fresh …` commits, after the operator's "go" and before any scan.
  - **Never run on these trees:** no detector, scanner or scorer. Claude reads them only as far as fetching, pinning and the anchor check need.
  - **No permission classes (operator, 2026-12-29).** The prompt tells the labeller never to include `permission_classes`. ADR-0029 O8's plan to label them on this set is withdrawn.
  - **Notes (operator, 2026-12-29).** The prompt requires a `note` on every negative and uncertain label, as the loader does, and its self-check tests for it.
  - **`enabled` (operator, 2026-12-30).** The prompt said `enabled` was only for entries explicitly enabled or disabled, but ADR-0002 D4 and the loader require it on every `mcp_server_config` label. The prompt now says: "required on every mcp_server_config label: false if the entry is explicitly disabled, otherwise true."

### O6. Freezing the detectors before the capture (operator, 2026-12-29)
- **(a) Freeze at a tag, and guard it with a test. Chosen.**
  - The commit that records this ADR's decisions is tagged `detector-frozen-phase13` before the capture.
  - **Frozen at that tag:** the static detector and the runtime detector (both under `src/orthrus/discover/`) and every policy file (`policy/`).
  - **Any change to them after the capture voids the fresh set.** That includes a changed, deleted or new file.
  - `tests/meta/test_detector_freeze.py` fails if `src/orthrus/discover/` or `policy/` differ from the tag while `bench/fresh/` exists (`bench/freeze.py`). If the tag is missing, the test fails rather than passes.
- (b) Freeze by convention only. Rejected: nothing would catch an accidental change before the one scoring.

### O7. Label corrections by the architect (operator, 2026-12-30; relabel R04)
- **Context.**
  - The labeller's answers for the first 15 folders were written before the ADR-0002 D2 clarification of 2026-12-29 on structured-output retry loops.
  - Three answers also failed the check on `attributes.enabled`, because of the prompt gap in O5.
  - The labeller was unavailable: its accounts were rate-limited, and five of its chats had been deleted.
- **(a) The architect corrects the labels, each change listed with its reason. Chosen.**
  - The project architect (Claude, in the chat that reviews labels) made the changes, on the operator's instruction. This was after the rule clarification and before any detector, scanner or scorer ran on any fresh-set repository, with the detectors and policy frozen (O6).
  - **What was reviewed:** every positive label in the 15 answers, against the code at its pinned commit. Negative labels were not reviewed.
  - **The decision file:** `bench/fresh/architect_relabel.md`. It lists every change with its folder, label, action, new note and reason:
    - flips to negative: `polarity` negative, `rule` D2, no attributes, the given note;
    - flips to uncertain: `polarity` uncertain, `rule` D3, no attributes, the given note;
    - attribute additions: `"enabled": true`, on labels that stay positive.
  - **Applying it.** `scripts/fresh_kit.py check` applies the file mechanically:
    - It rewrites only the label objects the file names and keeps every other byte of the labeller's JSON block. It refuses if the result differs from the labeller's data in anything beyond the decisions.
    - It refuses a decision that names a missing label, a label that is not positive, an attribute already set, or a folder with no answer.
    - Each `answer.md` is unchanged, and is kept as `labeller_report.md`.
  - **The delta ledger:** relabel line `R04` (ADR-0014 O7). Its dev-set counts do not change, because no dev label changed. The line records that labels changed while the detectors did not.
- (b) Wait for the labeller, or relabel the 15 repositories in new chats. Rejected for now: the accounts were rate-limited, the deleted chats lost the labeller's context, and the corrections are listed and mechanical.

### Draw #1 withdrawn (operator, 2026-12-30)
- Draw #1 (the capture of 2026-12-29 and its first 15 pinned, labelled repositories) is withdrawn before any scoring and becomes dev set `dev3` (ADR-0039).
- **The operator's reason:** the detector must improve recall before the final evaluation.
- **Nothing on draw #1 was ever scanned or scored.**
- The ADR-0003 A2 fresh-set conditions are left to draw #2, with a new salt, a capture after the recall round (ADR-0040) and a new freeze tag (ADR-0041).

## Decision

Adopt O1(b) and O2(a) (operator, 2026-12-29), O3(a), O4(a), O5(a) and O6(a), and O7(a) (operator, 2026-12-30). `QUALIFIERS` in `scripts/select_fresh.py` is `stars:>=10 archived:false`.

## Consequences

- The capture runs once: `collect` refuses to run if `bench/fresh/candidates.json` exists.
- From the capture until the fresh set is scored, no fix can go into the detectors or the policy files. Work that needs such a fix waits, or it voids the set.
- Under O1(b), `candidates.json` lists only repositories with at least 10 stars that are not archived. The manifest's skip counts then cover the other rules only.
- Search results can change between capture and walk: a repository can be renamed, deleted or made private. The walk records it as skipped ("repository no longer exists"), and it does not count towards the cap.

## Sources

- GitHub REST API, "Search": https://docs.github.com/en/rest/search/search ("up to 1,000 results for each search", 30 requests a minute when authenticated, `per_page` at most 100, `incomplete_results` on a timeout), accessed 2026-12-19.
- GitHub Docs, "Searching for repositories": https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories (`topic:`, `stars:`, `archived:`, `created:` with date-time ranges; forks only with `fork:true` or `fork:only`), accessed 2026-12-19.
- ADR-0003 Amendment A2; ADR-0012 (eligibility, O10 to O12); ADR-0026 O1(a) and O4; ADR-0002 D2 (clarification of 2026-12-29) and D4; ADR-0014 O7 (relabel lines).

## Status

Proposed 2026-12-19. Accepted 2026-12-29: the operator chose O1(b) and O2(a), and added O6 and the O5 kit (without permission classes). Amended 2026-12-30: O7, the architect's corrections (R04). Amended 2026-12-30: draw #1 withdrawn and re-registered as dev3 (ADR-0039).

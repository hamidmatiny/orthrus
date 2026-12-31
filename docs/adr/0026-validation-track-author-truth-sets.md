# ADR-0026: Validation track: author-truth sets, the selection bias of the benchmark, and a fresh final evaluation

## Context

**The finding (operator, 2026-12-13).** `orthrus scan` on the operator's own repository `hamidmatiny/MERIDIAN` reports no agents, but `src/meridian/agents/fix.py` holds one. Its `_loop` function:
- binds tools to a chat model with `chat.bind_tools(tools)`;
- calls the model inside a `while` loop;
- runs the tool calls the model asks for;
- sends each result back as a `ToolMessage`.

Under ADR-0002 D1 that is a K1 agent: a model call in a loop, with tools bound, whose tool results go back to the model.

The model client is never constructed in that file. It is created in `agents/live_llm.py` and `llm/router.py` and passed in as a parameter. The finding shows two general gaps, neither of them specific to this repository:
1. **Cross-file and injected model clients.** The raw tool-loop predicate (ADR-0015 O3) requires a model call of an SDK whose imports the same file has. A client built in another module, or received as a parameter, never satisfies it.
2. **Hand-written LangChain tool loops.** The `bind_tools` → `invoke` → `ToolMessage` loop is LangChain's documented manual pattern. ADR-0018 covers LangChain's agent entry points, not a loop written by hand.

**What the finding says about the benchmark.** No dev, dev-2 or holdout label exercised this shape strongly enough for a fix to target it. The real-code sets were found by searching code for the patterns the detectors already knew (ADR-0012 O2(a), ADR-0013 O1). A benchmark drawn that way under-represents agents shaped differently, so its scores overstate recall on code in general.

**Independence so far.** The README already records that the holdout labeller and the fixer are the same AI agent. Labels written by a labeller from a different AI family, and committed without change, are independent of the fixer.

**What has already been seen.** The operator ran ORTHRUS on MERIDIAN before any label exists, and this ADR describes what that run missed. MERIDIAN therefore cannot serve as a test set. It can serve as a dev set.

## Options considered

### O1. Who labels the author repositories
- **(a) An independent labeller from a different AI family produces the labels; Claude validates them and never edits them. Chosen (operator, 2026-12-13).**
  - **The labeller:** Grok (xAI), run by the operator, not Claude. Each file's header names it. For each repository it writes one label object, already in the shape of `bench/scorer/labels.schema.json`, with `corpus` set to `author_dev` or `author_holdout`. The operator had first named ChatGPT; the files as supplied say Grok, which is equally from a different AI family.
  - **No edits.** Claude does not add, remove, reorder or change any label or field. The file is committed byte-for-byte as the operator supplied it.
  - **File name:** `bench/<set>/<owner>__<repo>/labels.yaml`, like every other set, so the loaders and tests need no special case. Each file is a `#` comment line naming the repository, pinned commit and labeller, followed by a JSON object. JSON is a subset of YAML, and the validation below checks that both parsers read it identically.
  - **Validation, then stop on any error.** Before the label commit, Claude runs every existing label check on the file as supplied:
    - the JSON Schema;
    - `json.loads` of the file without its leading `#` lines gives the same object as the YAML loader;
    - the loader's own checks (unique ids, line order, anchor line inside the span);
    - the anchor check against the pinned tree (ADR-0002 D4);
    - the `corpus` matches the directory's set.
    - If any check fails, Claude lists the exact errors and stops. Nothing is fixed, inferred or committed. The labeller corrects it, and the operator supplies the new file.
  - **The labeller's full answer is kept verbatim** as `labeller_report.md` next to each label file. It includes the search log, decisions, self-check, and the operator's answers to the labeller's questions (Q1, operator, 2026-12-13).
  - **Review before commit:** the validation results and label diff stats are shown to the operator before the `bench(labels):` commit (the CLAUDE.md mid-phase stop).
  - **How the reviews were done.** Each labeller report records the review. The operator had a separate Claude chat check each answer against the pinned code, and sent its review questions to the labeller. The labeller made every change itself.
    - **Two sets were changed this way.** For MERIDIAN, the question was formatting only: sort the tool lists. For bourse, one question flipped its only positive label (L0001) to negative, and another added L0009.
    - **What that means for independence.** The labels were written by a model of another family, but a Claude model read the author-holdout code and raised the questions behind the bourse changes. The author holdout's labels are therefore not wholly independent of Claude. The ORTHRUS agent building the fixes never read the author-holdout code for labelling or for fixes.
- (b) Claude labels the author repositories by reading the code. Rejected: it repeats the labeller-fixer overlap the README already reports, on exactly the sets meant to remove it.
- (c) The operator writes plain-text labels and Claude converts them. Superseded by (a): a conversion step is a place where Claude could alter a label, and a labeller from a different family is independent of both Claude and the detectors' design.
- (d) No author sets. Rejected: the finding came from such a repository, and nothing else in the benchmark measures this gap independently.

### O2. Two author sets
- **(a) Two sets. Chosen.**
  - **`author_dev`: MERIDIAN only.**
    - It may guide fixes, like dev and dev-2.
    - Its manifest records that it was **seen**: the operator ran ORTHRUS on it on 2026-12-13, before labels, and this ADR quotes the miss.
    - Its per-file and per-repository results may be read and committed.
  - **`author_holdout`: three of the operator's other repositories, listed in the set's manifest. Sealed.**
    - **It has no positive labels** (operator, 2026-12-13). Its recall is undefined, and under ADR-0002 D5 every finding on it is a false positive. Its scorings therefore report **false alarms only**: the number of findings, which are all false alarms, and the number of repositories with at least one. It measures precision on code that contains no agent, not recall.
    - No ORTHRUS detector, scanner or scorer runs on any of them before their labels are committed. The history test that guards the existing sets (ADR-0007 O8) is extended to these two.
    - **Scored twice in total:** once now as a baseline with the current detectors (`static-v2`), then once at Phase 13. Totals only: no per-file or per-repository result is written to disk, logs or chat (§0.11).
    - **Ledger:** results go to their own ledger, `bench/results/author_holdout_ledger.jsonl`, under the ids `author-baseline` and `phase-13`. The runner refuses a second scoring of either id.
    - **Not used for fixes.** A fix is never designed, tuned or checked against this set.
    - **All public (Q2, operator, 2026-12-13).** Each repository is pinned at the commit SHA the operator gives. Before pinning, Claude checks from GitHub metadata only (no contents) that the repository is public and that the commit exists. If one is private, Claude stops and tells the operator. There is no CI exception for private trees, so ADR-0012 O8's "fail rather than skip" holds for every set.
    - **Reported next to the release gate, outside it (Q4, operator, 2026-12-13).** It is small and chosen by the operator, not drawn, so it does not decide a release.
    - **Names:** the repository names appear only in the set's own data under `bench/author_holdout/` (its manifest and label files), as for the OSS holdout. They never appear in code, policy, tests or commit messages.
- **Shared mechanics with the existing remote sets:**
  - pinned by commit SHA and `tree_sha256` (ADR-0012 O7, O12);
  - fetched and verified at bench time, and never vendored;
  - the anchor checks (ADR-0002) apply unchanged.
- **Schema changes:** the label schema's `corpus` pattern gains `author_dev` and `author_holdout` (done with this ADR), and the layout is `bench/<set>/<owner>__<repo>/labels.yaml`. The fetch, tree-hash and history tooling gains the two sets with the first label commit.
- (b) All author repositories as one dev set. Rejected: it would leave no independent author check at all.
- (c) MERIDIAN in the holdout. Rejected: it was seen, and the fix will be built from it.

### O3. Selection bias of the existing benchmark (recorded now; ADR-0012 O13, README Limitations)
What each set is and how it was found:

| Set | How it was found |
|---|---|
| OSS holdout | GitHub code search for framework imports, raw-SDK tool use and agent config file names (ADR-0012 O2(a)) |
| dev-2 | drawn from that same code-search candidate pool (ADR-0013 O1) |
| clean corpus | repository search by language, with any repository that an agent query found excluded (ADR-0012 O6) |
| dev, synthetic holdout | written by hand by the labeller |

So every **real** repository that contains agents was found by searching for patterns the detectors were already built around. That favours agents shaped like those patterns, and it misses shapes such as an injected client or a hand-written LangChain loop. The scores measure recall on agents that look like what was searched for, not on agent code in general.

**The OSS holdout has now been scored twice:** the sealed baseline (`phase-4`) and Phase 5 (`phase-5`). Its totals guided the planning of Phase 5 (ADR-0013 Context). It is therefore treated as a **validation set**, not a final test. The ADR-0003 gate still names it, because that Decision cannot be edited after results exist (ADR-0003 Consequences). The fresh set in O4 is what serves as the final test.

### O4. Phase 13: a fresh final evaluation set drawn by repository topic (operator, 2026-12-13)
- **(a) Draw a fresh set by GitHub repository topic, not by code search. Chosen.**
  - **Before any scan:** the draw is pinned and the set is labelled.
  - **Scored exactly once**, at Phase 13, totals only.
  - **Selection mechanics as ADR-0012:**
    - a seed fixed before the draw;
    - recorded queries;
    - the cheap and expensive eligibility passes;
    - exclusion of every repository and owner already in any set.
- **This reverses a choice ADR-0012 O2(b) made, and the trade-off is recorded on purpose:**
  - Topics are self-applied and favour showcase repositories. That is a different bias from code search, not an absence of bias.
  - The value of the fresh set is that its bias is **independent** of the patterns the detectors were built from.
  - An agent in a topic-tagged repository can have any shape. Labelling reads the whole repository (ADR-0002 D7), whatever the topic suggests.
- (b) Keep the OSS holdout as the final test. Rejected: it was scored twice and has informed planning (O3).
- (c) Draw the fresh set by code search with new queries. Rejected: it keeps the bias that O3 records.

**How this interacts with the release gate (Q3, operator, 2026-12-13): through Amendment A2, which only adds conditions.**
- ADR-0003's Decision may not be edited after results exist. A2 adds fresh-set conditions to it and changes none of the existing ones.
- **Its thresholds are absolute.** A set scored once has no baseline of its own, so the relative recall rule cannot apply to it.
- **A2 was adopted on 2026-12-13** after the operator's review and is in ADR-0003, before anything was drawn for the fresh set.
- **Rejected:** replacing the OSS-holdout conditions with fresh-set ones. That would edit the Decision after results exist.

**Where this is recorded (step 3):** the change goes into `docs/todo.md` (Phase 13) and ADR-0003 (as Amendment A2, adopted 2026-12-13). `docs/BUILD_PROMPT.md` is the operator's spec and is not edited by Claude.

### O5. The fix (F09)
- **(a) One general fix with two parts. Chosen.** Its matcher design is recorded in **ADR-0027, written before any F09 code**, after the author-dev labels are committed.
  - **Part 1, the client source.** A model call is recognised when its receiver's client can be traced to an SDK or framework model type:
    - through imports inside the repository (a factory in another module);
    - through a parameter or attribute whose declared type, default, or the value bound to it at a call site is such a client.
    - The facts stay in policy (ADR-0015 O1(b)). The matcher names no SDK and no repository.
  - **Part 2, the hand-written LangChain loop.** LangChain's documented manual pattern is binding tools with `bind_tools`, invoking in a loop, and returning `ToolMessage` results. It joins the ADR-0015 predicate as `sdk`, `tool_method` and `feedback` policy entries, cited to LangChain's documentation.
  - **General, not repository-specific.** No file name, function name, variable name or directory from MERIDIAN may appear in policy or code. A test checks for MERIDIAN's distinctive identifiers in `policy/` and `src/`, and ADR-0027 lists them.
  - **Per-fix deltas on three groups:** dev, dev-2 and author-dev, plus the pooled rows (ADR-0014 O3).
    - Before F09, author-dev is scored once with the current detectors and frozen as `bench/results/author_dev_v1.json`, the starting point for its deltas, as ADR-0014 O1 did for dev-2.
    - The 0.02 rule (ADR-0014 O4) applies to every stratum of every group.
    - The ledger line gains an `author_dev` group from F09 on, and the ledger test checks that group from the line where it first appears.
- (b) Special-case the observed repository's shape. Rejected by §0.11: fixes must be general.

### O6. A blind set held by the operator (operator, 2026-12-13)
- **(a) A further set of the operator's own repositories, kept outside this repository and outside Claude's reach until Phase 13. Chosen.**
  - **What Claude never sees before Phase 13:** the repositories' names, their commits, their labels, and any result on them. The operator keeps the files.
  - **Selection rule** (operator, 2026-12-14; no names recorded):
    - **Included:** every public, non-fork repository the operator owns, each pinned at its GitHub default-branch HEAD as of 2026-12-14.
    - **Excluded:** this repository, the four author-set repositories, and the operator's profile and website repositories.
    - **Empty repositories:** a repository with no commits would be skipped; there were none.
    - **Result:** 43 repositories.
    - **Overlap:** the selection does not overlap any other ORTHRUS set, and the Phase 13 fresh set excludes every repository the operator owns (ADR-0003 A2).
  - **Claude does not look for it** (operator, 2026-12-14). Claude does not list, browse or fetch any of the operator's GitHub repositories beyond those the operator has named. That holds until Phase 13 and covers metadata as well as contents.
  - **Commitments, recorded before any fix they could judge:**
    1. **The manifest fingerprint.** Only the SHA-256 of the blind set's manifest, as the operator gave it, is committed, in `bench/blind/fingerprints.yaml` (commit `75c02a0`, 2026-12-14, 43 repositories). The manifest pins each repository by commit SHA. Forty hex digits per commit make the fingerprint impossible to invert by guessing.
    2. **The labels fingerprint**, once the labels exist, in the same file and as a separate commit.
    - Each fingerprint commit (`bench(blind): …`) touches only `bench/blind/`.
  - **At Phase 13, after all fixes:** the operator hands over the manifest and the label files. Claude:
    1. checks both fingerprints against the committed values, and stops if either differs;
    2. validates the labels unchanged (the checks of O1(a)), and stops on any error without editing;
    3. fetches and pins the trees as for the other remote sets;
    4. scores the set exactly once, in its own ledger (`bench/results/blind_ledger.jsonl`, id `phase-13`);
    5. reports totals only.
  - **No access during development.** Claude had no access to the blind set while building ORTHRUS: its names, commits and labels were never in this repository or in any conversation before Phase 13. That rests on the operator's custody of the files and on the rule above, and the fingerprints show that the files scored are the files committed to before the fixes.
  - **Reported next to the release gate and outside it** (operator, 2026-12-14). The labels fingerprint comes before Phase 13.
- **Dropped (operator decision; recorded 2026-12-31).** The blind set was dropped before it was labelled. Its manifest fingerprint stays committed in `bench/blind/fingerprints.yaml` (commit `75c02a0`) as the record of what was pinned. No labels fingerprint was given, no labels exist, and the set is never scored: `bench/results/blind_ledger.jsonl` gets no line. The independent check is the fresh set (ADR-0041). The date of the decision itself is not in the repository; the operator confirmed it on 2026-12-31.
- (b) Give Claude the blind set now and keep it sealed like the author holdout. Rejected: a sealed set Claude can name is still one Claude could look at. A set Claude cannot name is the only one whose independence does not rest on Claude's discipline.

## Decision

Adopt O1(a), O2(a), O3, O4(a), O5(a) and O6(a).

**Order of work:**
1. This ADR, and the O3 records in ADR-0012 and the README. Wait for the labeller's JSON and reports.
2. Validate each label file unchanged, show the results, and commit the labels with their `labeller_report.md` in `bench(labels): …` commits, one per set, after the operator says "go".
3. Score the author holdout baseline once (totals only), and freeze `author_dev_v1.json`.
4. Record the Phase 13 change (todo, and ADR-0003 A2; both done 2026-12-13).
5. ADR-0027, then F09 with its delta line.
6. Blind set: the manifest fingerprint now, the labels fingerprint when the operator gives it, and the single scoring at Phase 13 (O6). *Superseded: the set was dropped before labelling (O6, recorded 2026-12-31); only the manifest fingerprint remains.*

**Operator answers (2026-12-13):**
- **Label format:** JSON from an independent labeller, validated and never edited (O1(a)).
- **Q1.** Yes: the labeller's full answer is committed verbatim as `labeller_report.md`.
- **Q2.** The operator lists the author-holdout repositories, each pinned at a given SHA, and all are public. A private one stops the work; there is no CI exception.
- **Q3.** Yes: Amendment A2 with absolute thresholds, drafted for review, revised, and adopted into ADR-0003 on 2026-12-13.
- **Q4.** Yes: the author holdout is reported next to the gate and stays outside it.

## Consequences

- **Independence:** the benchmark gains labels from a labeller of a different AI family, under the code author's supervision, independent of the AI agent that builds the fixes.
- **Author holdout:**
  - It is small and was chosen by the operator, not drawn, so its totals are reported with their repository and label counts and are never pooled with the OSS holdout.
  - It reflects one author's style. A fix that helps it may not generalise, and that is why it is never used for fixes.
- **Author-dev:** MERIDIAN is one repository by one author. Deltas on it move in large steps, and the 0.02 rule can refuse a fix on a single label (as ADR-0014 notes for small strata).
- **README Limitations** now say the scores measure recall on agents shaped like the searched-for patterns.
- **Phase 13** carries a fresh set that must be drawn, labelled and committed before any scan.

## Sources

- Operator finding and plan, 2026-12-13 (this conversation): the MERIDIAN miss, the two general gaps, the author sets, the selection bias record and the Phase 13 change.
- ADR-0002 (labelling rules D1 to D8), ADR-0003 (release gate, Amendment A1, the no-edit rule), ADR-0007 O8 (labels before results), ADR-0012 (O2, O6, O7, O8, O12), ADR-0013 (dev-2 from the code-search pool), ADR-0014 (per-fix deltas), ADR-0015 (raw tool-loop predicate), ADR-0018 (LangChain entry points).
- GitHub REST API, search repositories (topic qualifier), https://docs.github.com/en/rest/search/search, as cited in ADR-0012 (accessed 2026-12-10).
- `bench/results/holdout_ledger.jsonl` (lines `phase-4` and `phase-5`), for "scored twice".

## Status

Accepted, 2026-12-13, with the operator's answers to Q1 to Q4. Amendment A2 was approved by the operator on 2026-12-13 and moved into ADR-0003.

## Appendix: ADR-0003 Amendment A2

Drafted 2026-12-13, revised after the operator's review (F1, F5, F7, the labelling of the fresh set, and the removal of `mcp-server` from the topics), and approved by the operator the same day. The adopted text is in ADR-0003 as Amendment A2; it is not repeated here, so there is one copy.

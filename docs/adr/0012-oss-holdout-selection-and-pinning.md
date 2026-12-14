# ADR-0012: OSS holdout and clean corpus: selection, pinning, fetching and the sealed ledger

## Context

Phase 4 builds the headline holdout from real open-source repositories (BUILD_PROMPT §8.2, §8.3), plus a clean corpus of real repositories with no agents. ADR-0002 D6 fixes the selection criteria, quotas and procedure. D7 covers labelling and D8 the independence review.

This ADR records the mechanics that ADR-0002 leaves open:

- how the seed is fixed before the draw;
- what the candidate queries are;
- how candidates are checked and drawn;
- how each repo is pinned;
- where fetched code lives;
- how the sealed baseline is recorded.

It also proposes two additions to D6, which the operator approves or rejects at the selection stop before anything is committed:

- a size cap;
- pre-drawn reserves for the clean corpus.

**Operator constraint (2026-12-10):** no ORTHRUS detector, scanner or scorer runs on any selected repository at any point before the sealed baseline. Selection and labelling use only the GitHub API, `tar` (through `fetch_corpus.py`), and reading the code.

## Options considered

### O1. Fixing the seed before the draw
ADR-0002 D6.6 says the seed is committed in `bench/oss_holdout/seed.txt` before the draw. The operator also requires that nothing is committed before they approve the selection. These conflict if the seed must be committed in its own commit first.
- (a) Commit `seed.txt` alone before running the draw. Rejected, because it is a commit before the operator's confirmation (§0.1).
- **(b) The seed is the full SHA of the commit that was `HEAD` when selection started.** That is `1823451f1c21061be37610c833d56031c9007ff2`, the Phase 3 metrics commit, pushed before `select_holdout.py` or any candidate existed. The integer seed is that SHA read as hexadecimal. `seed.txt` holds the SHA, and the script refuses to draw unless `seed.txt` names a commit that is an ancestor of `HEAD`. The value was fixed in public history before any candidate was seen, so it cannot have been chosen to favour a sample. **Chosen.**
- (c) Pick a number by hand. Rejected: nobody can check that it was not chosen after looking at the candidates.

### O2. Candidate queries
- **(a) Fixed GitHub code-search queries, written into `scripts/select_holdout.py`, for every stratum.**
  - The language strata (`python`, `ts_js`, `go`, `jvm_dotnet`) search for the import of each supported framework, one query each, plus **framework-agnostic** queries for raw SDK tool use, such as `tool_calls` together with an OpenAI or Anthropic client. The agnostic queries keep hand-written agents (ADR-0002 D1 condition C) in the pool, so the holdout does not only contain what the framework signatures already know.
  - `config_only` searches for MCP client config file names, agent CI actions and IaC agent resources.
  - Every query returns at most the first 100 results, which is one page. The query list does not change after the first run (D6.8). **Chosen.**
- (b) Repository search by topic, such as `topic:ai-agents`. Rejected: topics are self-applied, and they favour showcase repositories over ordinary code.

### O3. Candidate data and checks
- **(a) The script records every candidate's metadata in `candidates.json`**:
  - the queries that found it;
  - stars;
  - SPDX licence;
  - fork and archived flags;
  - owner;
  - size;
  - default branch;
  - description and topics.

  It then applies the D6 criteria in two passes.
  - **The cheap pass** uses that metadata only: licence, stars of at least 10, not a fork, not archived, not owned by a framework vendor (the organisations listed in the script), not an awesome-list, not the operator's and not ORTHRUS.
  - **The expensive pass** runs only while walking the drawn order (O5). It checks:
    - the latest commit on the default branch, which must be within 365 days before the selection date;
    - the recursive tree, which must not be truncated: it gives the file count (O4), the share of documentation files (no more than half), and no vendored framework source (`site-packages/`, `node_modules/`, or a framework's package directory copied in);
    - the README head, which must not describe the repo as a tutorial, course or workshop.

  Each result is stored back in `candidates.json` with its reason. Because every input is recorded, the draw can be re-run offline from `candidates.json` and the seed, and it gives the same sample. **Chosen.**
- (b) Run every check on every candidate up front. Rejected: it needs several thousand API calls for candidates that are never reached.

### O4. Size cap (addition to D6.3, approved by the operator 2026-12-10)
ADR-0002 D7 requires labelling **every** agent and hard negative in each repository by reading the code. Doing that by hand in a monorepo with many thousands of files would miss agents, and those misses would be label false negatives that the D8 review cannot detect (D8.5).
- **(a) Exclude repositories whose tree has more than 2,000 files.** This is stated as an exclusion before the draw, so it applies to every stratum alike. **Chosen** (operator approval, 2026-12-10). Limitation: the holdout then favours small and medium projects, and the score says nothing about very large monorepos. The README's limitations will say so.
- (b) No cap. Rejected: labels on large repos would not be exhaustive, so recall on the holdout would be overstated.
- (c) Label only a subtree of large repos. Rejected: the choice of subtree is a new place for bias.

### O5. Draw
- **(a) Draw the strata in a fixed order: `python`, `ts_js`, `go`, `jvm_dotnet`, `config_only`.**
  - For each stratum, sort its cheap-eligible candidates by name, shuffle them with `random.Random(seed)`, and walk them in that order.
  - Skip a candidate if:
    - it fails the expensive pass;
    - its owner already has a repository in that stratum (D6.4);
    - it was already drawn for an earlier stratum.
  - Take the first 8 that pass. A stratum with fewer than 8 records its shortfall and its eligible-candidate count in the manifest (D6.5).
  - **Reserves:** for the clean corpus, the next 3 candidates in each walk that pass are recorded as reserves (O6). **Chosen.**

### O6. Clean corpus
- **(a) Repository search with fixed queries per language stratum.** Each query is `language:X`, a permissive licence, at least 10 stars, and a push within the last 12 months, taking the first 100 results. The cheap and expensive passes of O3 and O4 apply. Any repository that any agent query from O2 also found is excluded.
  - 2 repositories are drawn per stratum, which gives 10 (D6.5 asks for at least 10).
  - `config_only` uses HCL repositories.
  - Only reading the code can show that a repository has no agent (ADR-0002 D1). If labelling finds an agent in a drawn clean repository, that repository is replaced by the stratum's first reserve, in recorded order. The replacement is noted in `bench/clean/manifest.yaml` before the labels commit. Reserves are recorded before labelling, so a replacement cannot be picked by hand. **Chosen.**

### O7. Pinning
- **(a) Each manifest entry records:**
  - `repo`;
  - `stratum`;
  - `commit`, the full SHA of the default-branch head at selection time;
  - `licence`, the SPDX id that GitHub's licence API reports for that commit;
  - `tarball_url`, `https://codeload.github.com/<repo>/tar.gz/<commit>`;
  - `tarball_sha256`;
  - `tarball_bytes`.

  `select_holdout.py` downloads each tarball once to hash it. It stops reading at `max_total_bytes` from `policy/limits.yaml`, and a repository over that size is excluded (D6.3). **Chosen.**
- Risk: GitHub has changed how its archives are compressed before (2023, then reverted). If a tarball's hash changes, `fetch_corpus.py` refuses it (O8). Re-pinning would then need a new ADR, an operator decision, and a re-check that the extracted tree is unchanged. The tool never accepts a changed tarball silently.

### O8. Fetching, cache and corpus layout (P4-A2)
- **(a) `scripts/fetch_corpus.py` fetches every manifest entry.**
  - **Download:** each tarball goes into a cache outside the repository: `$ORTHRUS_CACHE`, or `~/.cache/orthrus` by default.
  - **Verify:** it checks the size and SHA-256 against the manifest before extracting, and on a mismatch it refuses and deletes the download.
  - **Extract** under the §0.8 limits: archive nesting, decompression ratio, file count, total bytes and file size. It rejects absolute paths, `..`, links and device files, and writes only regular files and directories.
  - **Mark:** extraction goes to `corpora/<tarball_sha256>/`. A completion marker is written last, so a partly extracted tree is never used.
- Layout in the repository: `bench/oss_holdout/<owner>__<repo>/labels.yaml` and `bench/clean/<owner>__<repo>/labels.yaml`, with `corpus: oss_holdout` or `corpus: clean` and `repo: <owner>/<repo>`. Each label file's corpus root is the extracted tree found through the manifest. No corpus code is vendored. **Chosen.**

- **Implementation notes (P4-A2, 2026-12-10).** These follow from O8; no selection rule changes.
  - **Nested archives.** A repository tarball is extracted with `safe_extract(..., nested=False)`. Archives inside the repository, such as test fixtures, stay ordinary files, exactly as in the repository, so the corpus holds what the repository holds. Nesting depth is therefore 1.
  - **Re-verification.** The cached tarball is checked against the manifest again before every extraction. A tampered cache is refused and deleted, like a tampered download.
  - **Label files.** A label file must name its `repo`, sit in `<owner>__<repo>/`, and name a repository in its set's manifest. `clean: true` is required in `bench/clean/` and only there.
  - **The 10% uncertain cap (ADR-0002 D3)** applies to each remote set as a whole, because a single small repository would otherwise breach it with one uncertain label. Per-stratum shares are reported at the label-commit stop.
  - **Anchor reads are not bound by the scan's file-size limit.** Labelling found real agents in source files over the 1 MiB `max_file_bytes` limit (`gary23w/nl-veil`: `src/worker/chat/engine.zig` and `desk/src/chat.zig`). Labels record ground truth (ADR-0002), not what the tool can parse, so the anchor checker reads label files with its own cap of 16 MiB (`ANCHOR_LIMITS` in `bench/labels.py`). That cap is still bounded, and the trees are SHA-256-verified pinned tarballs. The scanner keeps the policy limit (ADR-0011): when the tool skips such a file, the agent in it counts as a miss, and the file appears in `files_skipped_limit`.
  - **Labels-before-results (ADR-0007 O8)** for a remote set requires that every tracked `bench/<set>/*/labels.yaml` is first added by a `bench(labels):` commit before the result.
  - **CI** caches the verified tarballs (`actions/cache`, keyed on the two manifests) and runs `make fetch-corpora` before the tests. The label anchor checks therefore run against the real pinned code, and they fail rather than skip when a tree is missing.

### O9. Sealed baseline and the ledger (P4-A5)
- **(a) `make bench-holdout` (`bench/scorer/run_holdout.py`) works as follows.**
  - **Refusals:** it refuses to run unless `ORTHRUS_HOLDOUT_UNSEAL=<phase-id>` is set. It also refuses if `bench/results/holdout_ledger.jsonl` already has a line for that phase id.
  - **Scoring:**
    - It scans every fetched OSS-holdout and clean repository with `continue_on_limit` (ADR-0011).
    - It also scans the synthetic holdout.
    - It scores everything with `--totals-only` semantics.
  - **The single ledger line it appends records:**
    - the phase id and the commit SHA of `HEAD`;
    - the detector, scorer version and policy versions;
    - totals per corpus set;
    - per-stratum totals with small strata merged into `other` (ADR-0007);
    - `files_skipped_limit`.
  - **What it never writes:** per-file or per-label results, to disk, to logs or to the terminal (§0.11). It prints only the ledger line.
- The Phase 4 baseline runs once, before any accuracy fix. Its commit SHA is recorded in ADR-0003's Baseline appendix. **Chosen.**
- **Implementation notes (P4-A5, 2026-12-10).** These follow from O9; no rule changes.
  - **More refusals, all checked before any scan starts:**
    - a phase id that is not `phase-<n>`;
    - a working tree with uncommitted changes, so the recorded `HEAD` SHA is the code that ran;
    - an OSS-holdout or clean repository in the manifest with no labels file, or a labels file whose tree is not fetched and verified (`make fetch-corpora`). A missing tree would otherwise score as zero findings.
  - **Errors.** If a scan or the scorer fails, the run stops with the corpus set and the error type only, never a message that could name a file. Nothing is appended.
  - **Pooled strata.** Each repository is scored with `--totals-only` semantics but with its strata left unmerged in memory. The strata are summed over the set first, and only then is every stratum with fewer than 10 positive labels merged into `other` (ADR-0007 O9). Merging per repository first would put almost everything into `other`. The ledger reports four breakdowns: `by_stratum` (the manifest stratum of the repository, ADR-0012 O5), `by_language`, `by_framework` and `by_kind`. **The under-10 merge applies to every one of the four breakdowns, in the `oss_holdout` and `synthetic_holdout` sections alike** (operator check, 2026-12-10; mutations M86 and M87). No bucket named in the ledger has fewer than 10 positive labels, except `other`. Attribute counters are summed the same way; they are per-attribute totals, not breakdowns, so no merge applies.
  - **Ledger line.** One canonical JSON line (RFC 8785) with `phase`, `commit`, `detector`, `scorer_version`, `policy_versions`, `continue_on_limit: true`, `files_skipped_limit` (all sets) and one entry per set, each naming its `corpus`:
    - `oss_holdout`: the number of repositories, `micro` totals (which include the uncertain label count and `uncertain_matched`), `per_repo_average` (ADR-0003 A1), the pooled strata, attributes and `files_skipped_limit`;
    - `clean`: the number of repositories, `findings` (every finding on a clean repository is a false positive) and `files_skipped_limit`;
    - `synthetic_holdout`: the same fields as `oss_holdout`, without `per_repo_average` (it is one corpus).
  - **Tests** run the runner only on corpora built inside the tests and on synthetic fixtures, never on the holdout.

### O10. Amendment after the first draw (operator decision, 2026-12-10)
The first draw (seed commit `1823451f…`, same candidates) put several repositories into the sample that D6.3 meant to exclude, but that the first-pass checks missed. The first-pass checks read only the description, the topics and the first README heading, and a list of vendor organisations:
- `PacktPublishing/Building-Data-Driven-Applications-with-LlamaIndex-Second-Edition`, a book's companion code;
- `gopl-zh/gopl-zh.github.com` (clean), a translated book;
- `google-github-actions/run-gemini-cli`, the vendor's own action for a supported surface;
- `autodesk-platform-services/aps-dotnet-blazor-samples` and `dotnetdev-kr/dotnet-fba-examples`, sample and example collections.

**No ORTHRUS detector, scanner or scorer had touched any candidate repository** when this amendment was made. The only inputs were the GitHub API metadata and the tarball hashes.

The operator approved one amendment. It is applied in the cheap pass, to every candidate, and the draw was then re-run with the same seed:
- `google-github-actions` joins the vendor-organisation list.
- **Tutorial, sample and book rule.** A repository is excluded when either of these holds:
  - **Its name** contains `sample(s)`, `example(s)`, `tutorial(s)`, `course(s)` or `book(s)` as a word. Words are split on separators and camelCase: `MicrosoftAutoGenTutorial` matches, but `notebooks` and `examplesmith` do not.
  - **Its description presents it** as samples, examples, a tutorial, a course, a book or companion code. That means either an explicit phrase (`published by`, `companion code`, `code for the book`, `sample collection`), or the noun among the first six words of the description without "with", "including", "includes", "see", "and", "plus" or "has" just before it.

  A description that only mentions examples ("comes with examples") does not count. Emoji shortcodes such as `:books:` are not words. A hyphenated compound such as "example-driven guide" does not present the repository as examples.

  These last two refinements were made before the redraw, after the rule's first pass removed `aalhour/C-Sharp-Algorithms` (a class library with a `:books:` emoji) and `luongnv89/claude-howto` (a guide). They are interpretations of "as a word" in the approved rule. As a result, `gopl-zh/gopl-zh.github.com` is not excluded by the description rule, but it was not redrawn either.
- **Framework and SDK repositories stay eligible.** Under ADR-0002, a framework's own class definitions are not agents, and agent instances built in its `examples/` are.

**Effect on the eligible pools.** The amendment removed these numbers of repositories from the whole pool, not only from the drawn set:

| Set | python | ts_js | go | jvm_dotnet | config_only | Distinct repos |
|---|---|---|---|---|---|---|
| OSS | 14 | 4 | 4 | 14 | 7 | 41 |
| clean | 6 | 12 | 2 | 12 | 16 | 48 |

The redraw changed every stratum's sample, not only the strata where a repository was removed. This is because one seeded generator shuffles all the strata in turn, so any change in pool size changes every later permutation.

**No further rule changes are allowed after this redraw, whatever it produces.** If a drawn repository later turns out to break a criterion, the only remedy is the reserve procedure in O6 (clean corpus) or a recorded exception decided by the operator. The rules themselves stay fixed.

### O11. Known properties of the draw, and fixed rules for labelling (operator decision, 2026-12-10)
- **Demo and conference material.** Several drawn repositories look like demos or conference material: `jdubois/jdubois-langchain4j-demo`, `error505/AgentCon-Cloud-Repo`, `carlosmachel/maf-playlist` and `razi-rais/microsoft-foundry-resources`. They stay in, because the O10 no-further-changes rule applies and they contain real agent code. They are labelled like any other repository.
- **Clean-corpus contamination rule, fixed before labelling.** Labelling may find a real agent, under ADR-0002 D1, in a clean repository. That repository is then replaced by the next reserve of its stratum, in the order listed in `bench/clean/manifest.yaml`. The swap is recorded in the clean manifest under `swaps`, with the repository removed, the reserve that replaces it, and the reason: the file and the D1 clause that makes it an agent. A reserve is labelled the same way, and if it is also contaminated the next reserve is used. If a stratum runs out of reserves, it keeps fewer clean repositories, and the shortfall is recorded.
- **`config_only` repositories with no agent.** If a `config_only` OSS holdout repository turns out to contain no agent, it stays in with zero positive labels. Its labels file records that (`labels` holds only negatives or is empty, and the file is not marked `clean`). It is not replaced.

### O12. Addendum: verify content, not archive bytes (operator decision, 2026-12-11)
- **Context.** After dev-2 was added (ADR-0013), CI downloaded every tarball again. codeload returned different bytes for an OSS-holdout repository at its pinned commit: the upstream repository had been renamed, and codeload names the archive's top folder after the current name. The file contents were unchanged. Fetching refused the tarball as O8 requires. This is the O7 risk: archive bytes are not a stable identity for a commit.
- **Options.**
  - (a) Re-pin the one tarball's bytes. Rejected: the next rename or compression change breaks the pin again.
  - (b) Rely on the CI cache of the original bytes. Rejected: a fresh machine cannot fetch, and Actions deletes a cache unused for 7 days.
  - **(c) Pin a content hash of the extracted tree. Chosen.**
- **`tree_sha256`.**
  - Each manifest entry records `tree_sha256`: the SHA-256 of the RFC 8785 (JCS) encoding of the list of `[path, file SHA-256]` pairs, sorted by path, where `path` is relative to the archive's single top folder.
  - It covers every regular file the guarded extraction writes (`safe_extract(..., nested=False)` under the §0.8 limits). Links, devices and directories are never written (O8), so they are not part of it, and neither are file modes or timestamps.
  - It is computed from the extracted files in the staging directory, before the completion marker is written.
- **Fetching** (replaces O8's *Verify*).
  - Each download is bounded by `max_total_bytes`, then extracted into staging under the §0.8 limits.
  - Its `tree_sha256` is compared with the manifest. On a mismatch, the tarball and the staging tree are deleted and the fetch is refused. Nothing unverified is ever marked complete or read.
  - The cache is keyed by `tree_sha256`: `tarballs/<tree_sha256>.tar.gz` and `corpora/<tree_sha256>/`. A tarball cached under its old `tarball_sha256` name is adopted and verified the same way.
  - A renamed top folder therefore still verifies, and a changed, added or removed file does not.
- **`tarball_sha256` and `tarball_bytes`** stay in the manifests for information only; fetching no longer checks them.
- **Pinning procedure.** `scripts/tree_hashes.py` computes `tree_sha256` only from a cached tarball that still matches its pinned `tarball_sha256` and `tarball_bytes`, and writes it into the manifest after `tarball_bytes`. The manifests change in their own `bench(selection)` commit, touching only manifests. The selection scripts carry an existing `tree_sha256` forward when they re-render an entry with the same commit.
- **Continuity proof (2026-12-11), for `gary23w/nl-veil` (now `gary23w/agent-garrett`) at commit `a5f47e3d299fea944a0d502d3ef3d2a1b613d7e6`:**
  - **Original tarball** (the one verified in Phase 4, from the local cache): SHA-256 `cab692ec8e0e09bfea7b8548e7cdb10f53a5f0f60a8f4f9cbec8d36c57ea50db`, 87503597 bytes, which equals the pinned `tarball_sha256` and `tarball_bytes`. `tree_sha256` `081c0b3accc283effd59e0ae31676e5c94ecaa607a7a6f02339c0ed5edea96d6`.
  - **codeload download of 2026-12-11:** SHA-256 `8a7581b926ab4bbff45c9eca82580519e903defc243d6347ec69f918302301e3`, 87503190 bytes. `tree_sha256` `081c0b3accc283effd59e0ae31676e5c94ecaa607a7a6f02339c0ed5edea96d6`.
  - **Result:** the two trees are equal. Only the top folder's name differs (`nl-veil-<commit>` and `agent-garrett-<commit>`).
  - **Command:** `uv run python scripts/tree_hashes.py --tarball <path>`.
  - **Other corpora:** every `tree_sha256` in the OSS-holdout, clean and dev-2 manifests was computed by `scripts/tree_hashes.py` from cached tarballs that matched their pinned `tarball_sha256` and `tarball_bytes`.

### O13. Addendum: selection bias, and the holdout's status after two scorings (operator, 2026-12-13; ADR-0026 O3)
This is a record only. No selection rule, pin or label changes.
- **Bias.** Every real repository that contains agents was found by GitHub code search: the OSS holdout by the O2(a) queries, and dev-2 from the same candidate pool (ADR-0013 O1). Those queries search for framework imports, raw-SDK tool use and agent config file names, which are the patterns the detectors were built around. So the benchmark favours agents shaped like those patterns. It under-represents other shapes, such as a model client created in another module or passed in as a parameter, or a tool loop written by hand around a framework's chat model. The clean corpus came from repository search by language (O6), and dev and the synthetic holdout were written by hand, so neither offsets this bias.
- **What the scores mean.** They measure recall on agents that look like what was searched for, not recall on agent code in general. The operator's own repository showed the gap: an agent of the second kind was missed entirely (ADR-0026 Context).
- **Status of this holdout.** It has been scored twice: the sealed baseline (`phase-4`) and Phase 5 (`phase-5`). Its totals informed the planning of Phase 5 (ADR-0013 Context). From now on it is treated as a **validation set**, not a final test. It stays in the ADR-0003 gate, whose Decision cannot be edited after results exist. The final test is a fresh set drawn by repository topic, labelled before any scan and scored exactly once at Phase 13 (ADR-0026 O4). O2(b) rejected topic search for this holdout; ADR-0026 O4 records why the fresh set uses it anyway.

## Decision

Adopt O1(b), O2(a), O3(a), O4(a), O5(a), O6(a), O7(a), O8(a), O9(a), the O10 amendment, the O11 rules, the O12 addendum and the O13 record.

## Consequences

- Anyone can repeat the sample: `candidates.json`, the seed commit and the script reproduce the draw offline.
- The holdout measures detectors on code nobody chose by hand. The agnostic queries keep hand-written agents in it.
- With the size cap, results describe repositories of up to 2,000 files.
- Fetching needs network access at bench time. If a pinned tarball changes, the benchmark stops rather than scoring different code.
- **Enum gaps found while labelling.** Some labelled sites use a provider or framework that the label schema has no value for: Cloudflare Workers AI and Moonshot (Kimi) as `model_provider`; Eino, Agno, the Kimi CLI and Kilo Code as `framework`. Those attributes are left out of the labels (not assessed, ADR-0007 O7) rather than forced into a wrong value. Adding the values is on the README roadmap; the holdout labels are not changed when that happens.

## Sources

- GitHub REST API, search code and search repositories, https://docs.github.com/en/rest/search/search (accessed 2026-12-10).
- GitHub REST API, repository licence, https://docs.github.com/en/rest/licenses/licenses#get-the-license-for-a-repository (accessed 2026-12-10).
- GitHub REST API, Git trees (`recursive`, `truncated`), https://docs.github.com/en/rest/git/trees (accessed 2026-12-10).
- GitHub changelog on archive checksums, https://github.blog/changelog/2023-01-30-git-archive-checksums-may-change/ (accessed 2026-12-10).
- BUILD_PROMPT §0.11, §8.2, §8.3 and Phase 4; ADR-0002 D6 to D8; ADR-0003; ADR-0007 O8 to O10; ADR-0011.

## Status

Accepted, 2026-12-10, with the selection commit. Operator decisions at the selection stop: O4 approved, and the O10 amendment approved with a single redraw.

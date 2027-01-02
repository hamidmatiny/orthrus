# ADR-0054: Leave out of label_bot requests the file types that cannot hold a positive

## Context

The free tier caps each label_bot request at 176,272 exact tokens (ADR-0053, amendment of 2027-01-02). Every included text file of the pinned tree is sent, including files that ADR-0002 rules out as the location of a positive.

ADR-0002 D1 makes a site positive only when "the agent would actually run as written (not commented out, not in a string, not in documentation)". Its negative list names "Prompts, agent descriptions or code in documentation: Markdown, reStructuredText, docstrings, comments, string literals". By the same rule, data files, images, lockfiles, minified bundles and source maps never run an agent either.

On 2027-01-02 the operator asked for a proposal, without code, with the tokens it would save per folder.

## Options considered

- **(a) Keep sending every text file.** The labeller sees everything, and the labels cover negatives in documentation. It costs the most tokens, and folders 01, 02, 03, 07 and 13 each have a lockfile, document or bundle too large for one piece.
- **(b) Leave out, by a mechanical rule taken from ADR-0002, the file types that can never hold a positive.** Each such file is listed by path in the request's "Files not included" section, with the reason "cannot hold a positive (ADR-0002, ADR-0054)". The rule reads only the path, never the contents, and uses nothing of ORTHRUS's detection rules.
  - Left out:
    - documentation: `.md`, `.mdx`, `.rst`, `.txt`;
    - data: `.csv`, `.tsv`;
    - images: `.svg`;
    - lockfiles, by name: `package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock`, `pnpm-lock.yaml`, `bun.lock`, `poetry.lock`, `uv.lock`, `Pipfile.lock`, `Cargo.lock`, `Gemfile.lock`, `composer.lock`, `go.sum`;
    - minified bundles: `.min.js`, `.min.css`;
    - source maps: `.map`.
  - Kept: `.json`, `.yaml`/`.yml`, `.toml` and shell files, because MCP client configs and CI workflows live there.
- **(c) Leave out files by size** (for example, any file over a piece's room). Rejected: size says nothing about whether a file can hold a positive, and real agent code can be large.

## Decision

Proposed, not decided. The operator decides between (a) and (b).

## Consequences

Tokens (b) would save, by the estimate (characters / 4), computed from the pinned trees of draw #2's first batch on 2027-01-02:

| Folder | Files left out | Whole estimate | Estimate saved | Share |
|---|---|---|---|---|
| 01 | 61 | 1652864 | 339572 | 21% |
| 02 | 25 | 3550907 | 170238 | 5% |
| 03 | 308 | 8042751 | 958457 | 12% |
| 04 | 19 | 139837 | 14588 | 10% |
| 05 | 33 | 509824 | 57690 | 11% |
| 06 | 36 | 457610 | 121907 | 27% |
| 07 | 83 | 1618098 | 387855 | 24% |
| 08 | 4 | 45755 | 2781 | 6% |
| 09 | 51 | 1456939 | 238642 | 16% |
| 10 | 8 | 75141 | 19220 | 26% |
| 11 | 14 | 533910 | 76486 | 14% |
| 12 | 64 | 2585194 | 291564 | 11% |
| 13 | 179 | 7292664 | 1686658 | 23% |
| 14 | 52 | 492344 | 101550 | 21% |
| 15 | 59 | 1252108 | 79162 | 6% |
| All | | 29705946 | 4546370 | 15% |

The exact savings are larger by the folder's undercount factor (1.24 to 2.04 where measured).

If (b) is chosen:

- **Negative labels are lost.** Negatives in documentation would no longer be labelled. In the committed dev sets (dev, dev2, dev3, author_dev, clean, blind), 8 labels sit in these file types. All 8 are D2 negatives: 7 documentation examples of MCP configs or agents in `.md` files, and one parked `.txt` copy of a workflow. None is positive. Of the two draw #2 answers so far (04, 08), folder 04's adds 2 more, both D2 negatives in `.md` files. Losing them weakens the measurement of detector false positives on documentation.
- **Agent definitions in Markdown stay negative.** Files such as `SKILL.md` or `AGENTS.md` are documentation under ADR-0002's negative list, and folder 04's answer labelled both as D2 negatives. If a later ADR-0002 clarification ever makes a vendor-loaded Markdown file a positive, as the one of 2026-12-31 did for plugin MCP configs, that file type must come off this list.
- **The oversize-file problem is not solved.** After (b), folders 02, 03, 07, 11, 12 and 13 still have a code or data file too large for one piece's room. Some, such as 03's `src/plugin/runtime.rs` at 249,939 estimated tokens, are over the whole per-request cap by themselves. That needs its own decision (see the stop of 2027-01-02).

## Sources

- ADR-0002 D1 and its negative list (what can be positive), ADR-0041 O4 (hand labelling), ADR-0053 and its amendments (the per-request cap, the chunking rule).
- The per-folder figures: `bench/label_bot.py` `read_tree` and `label_chunks.file_block` on the pinned trees of `bench/fresh/manifest.yaml` (SHA-256 `33c9628c71b7e3d9520654292a0d2ab1e2c59234796caff4d2c1025988b46053`), 2027-01-02.

## Status

Proposed 2027-01-02, awaiting the operator's decision. No code implements it.

# ADR-0052: A repository whose pinned tarball the guarded extraction refuses is ineligible

## Context

- **Draw #2's walk** (ADR-0041 O1(a), salt `orthrus-adr-0041-fresh-draw-2`, capture `2027-01-01T23:06:39Z`) went 161 candidates deep in salted order (`walked: 161` in its manifest header) and pinned 80. The walk was not committed. An earlier report said 163; that was a miscount of `walk.json`.
- **Position 40**, `edwin-hao-ai/Awareness-Local`, cannot be extracted. Its pinned tarball holds an absolute symlink: `.stryker-tmp/sandbox-PEBKNR/node_modules` points to a path on its author's machine. The §0.8 extraction (`safe_extract`, ADR-0012 O8) refuses it with `PathEscape`. The other 79 pinned tarballs extract cleanly (checked 2027-01-01 with `bench.corpora.archive_tree_sha256`, from tarballs that matched their pins).
- **Why the set is blocked.** Without an extraction there is no `tree_sha256` (ADR-0012 O12). `bench.corpora.load_manifest` refuses a manifest with an unpinned entry, so the kit, the labels and the scoring cannot start.
- **Why the rules do not settle it.** ADR-0012's eligibility rules and ADR-0037's walk check metadata, activity, size and licence. None of them checks that the tarball can be extracted, so the walk had no rule to exclude this repository.
- **How the cache was filled.** The 80 tarballs were downloaded into `~/.cache/orthrus/tarballs` by a one-off script outside the repository, each kept only if it matched its pinned size and SHA-256. Anything that produces an input to a draw must be reproducible from the repository (operator, 2027-01-01).

## Options considered

- **(a) Make such a repository ineligible, checked by `walk` at pin time, and pin the next eligible candidate in salted order. Chosen (operator, 2027-01-01).** The set stays at the cap, and no repository is passed over because of its content, only because it cannot be read safely.
- **(b) The same rule, but stop at 79 with no replacement.** Allowed, because the cap is a maximum, but the set is smaller for no reason.
- **(c) Relax the extraction, for example by skipping links that escape the root.** Rejected: the §0.8 rule is a safety rule, and it is unchanged.
- **(d) Edit the manifest by hand to drop the entry.** Rejected: the manifest is generated, and `--offline` must repeat the walk exactly.

## Decision

- **The rule.** A repository whose pinned tarball the guarded extraction refuses is ineligible, with the reason `tarball refused by the guarded extraction`. It applies to every future draw, draw #3 included.
- **What counts as a refusal.**
  - Any `OrthrusError` that `safe_extract(..., nested=False, forbid_git=True)` raises under the §0.8 limits counts, such as `PathEscape` or `LimitExceeded`. This includes ADR-0051's `.git` rule.
  - A tarball without exactly one top directory also counts, because it cannot give a tree root.
  - A network error or a tarball that does not match its pin is not a refusal. It stops the walk, so a transient fault cannot make a repository ineligible.
- **When it is checked.** After ADR-0012's rules pass, `walk` downloads the pinned tarball into `$ORTHRUS_CACHE/tarballs/<tarball_sha256>.tar.gz`. It keeps the file only if the size and SHA-256 match the pin, then extracts it into a temporary directory. The verdict (`{"tree_sha256": …}` or `{"refused": "<error class>"}`) is cached in `walk.json`, so `--offline` repeats it. A cached verdict is reused without a download.
- **The one-off script is retired, and the manifest is rebuilt from the repository alone.** The walk's own pin-time download fills the cache, in repository code with tests, so the one-off script is not added and is deleted. The walk also writes each pinned entry's `tree_sha256` from its cached verdict. It refuses if an earlier manifest pins a different value for the same commit, because a pin is never changed silently (ADR-0012 O12). So `walk --offline --next N` rebuilds the manifest from `candidates.json` and `walk.json` with no tarball, `scripts/fetch_corpus.py` then downloads and verifies every tree, and `scripts/tree_hashes.py --check` stays an independent cross-check from the tarballs. (Added 2027-01-02, after the first version of this ADR left the pin to `tree_hashes.py`, which needs tarballs that no repository tool could fetch before the pin existed.)
- **Draw #2.** The capture is not redone; `candidates.json` stays byte-identical. The walk is repeated online with the rule, reusing every cached result. Position 40 is skipped for this reason, and the walk goes on in salted order until 80 are pinned.

## Consequences

- Each newly pinned repository costs one more tarball download at walk time. The walk already streams every tarball once to hash it (`fetch_pin`).
- The manifest header counts the new reason under `skipped`, and `skipped_repos` names position 40, so the exclusion is visible in the committed draw.
- The rule excludes on extractability alone. A repository excluded by it might hold agents; this is a known, small coverage bias: one repository in 80 in draw #2.

## Sources

- ADR-0003 A2 (eligibility, cap), ADR-0012 O8 and O12 (guarded extraction, tree pin), ADR-0037 (capture and walk), ADR-0041 O1(a) (draw #2), ADR-0051 (the `.git` rule).
- `bench/corpora.py` (`extract_and_hash`, `archive_tree_sha256`); `scripts/tree_hashes.py`.

## Result (2027-01-01)

- The walk was repeated online under this rule at `b255e0d`. It went 162 deep, skipped position 40 with the reason `tarball refused by the guarded extraction`, and pinned `KuudoAI/amazon-ads-mcp` as the 80th repository. The other 79 pins and their order are unchanged, and `candidates.json` is byte-identical (SHA-256 `3581bd9449faf6bf9d02bc167a8facf3cc60f4fe9369e78d3869003d87c190de`).
- The online walk fetched every extraction verdict. Its 80 pins match `scripts/tree_hashes.py`, computed independently from the same cached tarballs.
- **What is committed, and when.**
  - Now, in `bench/fresh/`: `candidates.json` (the capture) and `walk.json` (every cached network result, with the 81 extraction verdicts). Together they fix the draw.
  - Later: the manifest. It is derived from those two files by `walk --offline --next N`, then `scripts/tree_hashes.py`, and is committed with each batch's labels, as draw #1's was (`a9b18c5`). `bench/label_stats.py` requires a labels file for every manifest repository (ADR-0037 O1, batches).
  - The first batch is `--next 15`: it walked 26 deep, and its 15 pins are the first 15 of the 80.
  - Rebuilt with `walk --offline --next 15` from the committed files alone, the manifest is byte-identical to the one `tree_hashes.py` pinned from the verified tarballs (SHA-256 `33c9628c71b7e3d9520654292a0d2ab1e2c59234796caff4d2c1025988b46053`).

## Status

Accepted 2027-01-01 (operator): option (a).

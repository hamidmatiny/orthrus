# ADR-0051: No git on corpus trees and no remote `$ref` retrieval (audit H1, H2)

## Context

- **The audit** (`docs/audits/2027-01-01-security-and-origin.md`, 2027-01-01) found two paths by which untrusted input could make the bench or the product act, and the operator approved fixing both on 2027-01-01.
- **H1, git on corpus roots.** `bench.scorer.run_dev.uncommitted` runs `git -C <path> status` on every labelled corpus directory, and that list includes each fetched corpus root under `~/.cache/orthrus`. Git discovers the nearest `.git` upward from `-C`. A `.git/config` inside a corpus tree is read as that repository's local config, and `core.fsmonitor` in it names a hook command that `git status` runs (git-config: the variable "contains the pathname of the ‘fsmonitor’ hook command"). Checked on 2027-01-01 in a scratch directory with git 2.50.1: a planted `core.fsmonitor = touch <marker>; false` wrote the marker on `git status --porcelain`.
  - Today no fetched corpus tree holds a `.git` (checked 2027-01-01: `find ~/.cache/orthrus/corpora -maxdepth 6 -iname .git` finds none in 160 trees). But `safe_extract` does not reject a `.git/` member by name, so a crafted tarball could plant one. The tree SHA-256 pin would refuse a changed tarball, but only after the pinned tree had first been set at labelling time.
- **H2, remote `$ref`.** A `jsonschema` validator built without a `registry` uses the library's default, which retrieves any unknown `$ref` URI over HTTP with `urllib.request.urlopen` (`jsonschema/validators.py`, `_warn_for_remote_retrieve`). No committed schema holds a remote `$ref`. But `wellknown.py` builds a validator from the `card_schema` entries of `policy/wellknown/paths.yaml`, and `--policy` lets a user supply that directory.

## Options considered

### H1

- **O1: keep `git status` on corpus roots, with hardened config.** Set `GIT_CONFIG_NOSYSTEM=1` and `GIT_CONFIG_GLOBAL` to the null device, plus `-c core.fsmonitor=false -c core.hooksPath=<null>`. This still reads the corpus's own `.git/config`, where other keys (`core.sshCommand`, `diff.external`, filters) can name commands. So each risky key has to be listed, and the list can never be shown to be complete.
- **O2: never run git in a corpus tree.** Run `git` only from the repository that holds the bench (`git -C <bench's parent>`), with the labelled paths as pathspecs, and skip any path outside that work tree. Cache trees are already pinned by tree SHA-256 at fetch (ADR-0012 O8), so a `git status` on them added nothing. Git still runs, so it also gets the hardened config of O1, for defence in depth.
- **O3: also refuse `.git` at extraction.** `safe_extract` gains `forbid_git`. With it, any member with a path component named `.git` (in any letter case, since macOS and Windows file systems ignore case) is refused with `PathEscape`, and `fetch` deletes the staging tree and the tarball.

### H2

- **O4: pass `registry=Registry()` at every call site.** Seven sites in `src/` and two in `bench/`, with nothing to stop the next site from leaving it out.
- **O5: one helper, `orthrus.safety.schema_validation.local_validator`, plus a guard test.** The helper passes a `referencing.Registry` whose `retrieve` refuses every URI, unless the caller passes its own registry (the vendored CycloneDX and SARIF schemas in `report/schemas.py`, the manifest schema in `identity/manifest.py`). A test fails on any `Validator(` construction in `src/`, `bench/` or `scripts/` outside the helper.

## Decision

- **H1: O2 and O3.** `uncommitted(repo, paths)` runs `git -C <repo> status --porcelain --untracked-files=all -- <relpath>` for each path inside `repo`, and no git at all for paths outside it. Git runs with the environment `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=<null device>`, `GIT_TERMINAL_PROMPT=0`, and the options `-c core.fsmonitor=false -c core.hooksPath=<null device>`. `bench.corpora.extract_and_hash` calls `safe_extract(..., forbid_git=True)`.
  - A `.git` directory planted inside a corpus directory of the bench repository is never read as a repository either. Git discovers from `<repo>` and treats the nested directory as untracked content; it does not load its config.
- **H2: O5.** Every validator is built through `local_validator`. Registries that are already passed keep working, because the helper passes them through. Check: those registries are built with `Registry()`, whose default `retrieve` already refuses.

## Consequences

- No behaviour changes on any committed corpus. The dev set lives inside the repository, so it is checked as before. Fetched corpora were never in a git work tree, so `git status` on them always failed and reported nothing.
- A tarball with a `.git` member can no longer be fetched. None of the 160 fetched trees holds one (checked above); a pinned repository that ever did would now be refused at fetch, not scanned.
- A schema with a remote `$ref` now fails validation, as an unresolvable reference, instead of being fetched. This fails closed (§0.6).
- Tests:
  - `tests/security/test_no_git_in_corpus.py`: a planted `.git/config` with `core.fsmonitor` inside a cache corpus root and inside a bench corpus directory writes no marker; a `.git` member, in a tar or a zip and in either case, is refused at extraction.
  - `tests/security/test_no_remote_refs.py`: a remote `$ref` calls no `urlopen`, through the helper and through a `card_schema` in a `--policy` directory; plus the construction guard.
- Breaks: E1459–E1471 (`scripts/evidence_breaks.yaml`).

## Sources

- Git, `git-config` documentation, `core.fsmonitor`, <https://git-scm.com/docs/git-config#Documentation/git-config.txt-corefsmonitor> (accessed 2027-01-01).
- Git, `git` documentation, environment variables `GIT_CONFIG_NOSYSTEM` and `GIT_CONFIG_GLOBAL`, <https://git-scm.com/docs/git#_environment_variables> (accessed 2027-01-01).
- python-jsonschema, "JSON (Schema) Referencing": the specifications "tend to discourage implementations (like this one) from automatically retrieving references over the network", <https://python-jsonschema.readthedocs.io/en/stable/referencing/> (accessed 2027-01-01).
- `jsonschema/validators.py` as installed from `uv.lock`, `_warn_for_remote_retrieve` and `_REMOTE_WARNING_REGISTRY` (read 2027-01-01).
- ADR-0012 O8 (pinned corpora), ADR-0040 O5 (committed corpora before scoring), the 2027-01-01 audit.

## Status

Accepted (operator, 2027-01-01: "H1: yes … H2: yes").

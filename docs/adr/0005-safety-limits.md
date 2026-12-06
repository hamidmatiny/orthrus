# ADR-0005: Safety limits and their default values

## Context

§0.8 requires limits on everything ORTHRUS parses: file size, total bytes per scan, file count, directory depth, archive nesting, decompression ratio, YAML aliases and anchors, JSON nesting, and log line length. Every limit lives in `policy/limits.yaml`, every policy entry needs a source (§0.6), and hitting a limit exits with code 3. No standard prescribes these numbers, so this ADR is their source.

A note on YAML: counting aliases alone does not stop a billion-laughs document. The classic payload uses about 90 alias events and expands to roughly 10^9 nodes, because each alias refers to an anchor that itself contains aliases. ruamel's composer shares nodes rather than copying them, so the damage happens later, when code walks the tree. The limit therefore has to bound the **expanded** node count, computed from the event stream before composition.

## Options considered

- **(a) Conservative fixed defaults in `policy/limits.yaml`, overridable only by supplying a different, schema-valid policy directory.** Chosen.
- (b) CLI flags per limit. Rejected: makes it easy to disable a guard casually, and outputs would no longer be fully described by `policy_versions`.
- (c) No limits on trusted local inputs. Rejected: no input is trusted (§0.8).

## Decision

Integer defaults (no floats, per ADR-0001):

| Limit (`id`) | Default | Rationale |
|---|---|---|
| `max_file_bytes` | 5 MiB (5242880) | Configs and source files that matter are far smaller; larger files are skipped with a note, not parsed. |
| `max_total_bytes` | 512 MiB (536870912) | Bounds the work of one scan; large monorepos can raise it via a reviewed policy. |
| `max_file_count` | 200000 | Bounds walker time and memory. |
| `max_dir_depth` | 64 | Real trees rarely exceed 20; deeper trees are usually generated or hostile. |
| `max_archive_nesting` | 2 | An archive inside an archive is allowed (release bundles); a third level is refused. |
| `max_decompression_ratio` | 100 | Typical source tarballs compress 4–10×; 100× leaves headroom and stops zip bombs (classic bombs exceed 1000×). |
| `max_yaml_aliases` | 100 | Real configs rarely use more than a handful of aliases. |
| `max_yaml_expanded_nodes` | 100000 | Bounds the tree size after alias expansion (billion-laughs guard). |
| `max_json_depth` | 64 | Real configs nest fewer than 10 levels; Python's own recursion limit must never be the guard. |
| `max_log_line_bytes` | 65536 | Squid/Envoy/Zeek lines are far shorter; longer lines are counted and skipped. |

Semantics: a value equal to the limit is allowed; one more than the limit is refused. Every limit has a test at exactly the limit and one past it.

**Bootstrap limits for policy files.** The policy loader has to parse `policy/limits.yaml` before any limits are known. Policy and schema files are therefore read with fixed, stricter bootstrap limits in code: 1 MiB per file, JSON depth 32, YAML expanded nodes 100000, and **zero YAML aliases** (policy files must not use anchors or aliases at all, which keeps them simple to review). These bootstrap values apply only to ORTHRUS's own policy and schema files, never to scanned input.

Behaviour on breach: per-file limits (`max_file_bytes`, `max_json_depth`, YAML limits, `max_log_line_bytes`) raise `LimitExceeded` naming the limit. The CLI maps `LimitExceeded` to exit code 3. Later phases decide per command whether a per-file breach aborts the scan or is recorded as a skipped file; that choice will be recorded in the phase's ADR and tested.

## Consequences

- Some legitimate inputs will be refused. The error names the limit, and a reviewed policy change can raise it; the policy version in every output records which limits applied.
- The YAML expansion check parses each YAML document twice (events, then load). This is acceptable for config-sized files.

## Sources

- Build spec `docs/BUILD_PROMPT.md` §0.8.
- Billion laughs attack, accessed 2026-12-06: https://en.wikipedia.org/wiki/Billion_laughs_attack
- Zip bomb ratios, accessed 2026-12-06: https://en.wikipedia.org/wiki/Zip_bomb

## Status

Proposed (Phase 1).

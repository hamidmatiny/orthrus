# ADR-0028: Tamper-evident log: a hash chain with signed checkpoints, a library and a stdin sidecar

## Context

Phase 8 (BUILD_PROMPT §7, §10 P8-A1 to P8-A4) adds `orthrus.tlog`, a log of material agent actions: tool calls, outbound destinations, file writes, credential reads by reference, and approvals. The bill asks for tamper-evident, portable logs (§2(a)(1)(H), §2(b)(2); `docs/bill-alignment.md`).

§7 fixes the chain and the signed checkpoint message:
- `h_0 = SHA-256("orthrus-tlog-v1\0" || log_id)`, `h_i = SHA-256(h_{i-1} || JCS(e_i))`;
- each entry carries `seq = i`, `prev = hex(h_{i-1})`, `ts` from an injected clock, `agent_id`, `action`, `target` and `attrs`;
- a checkpoint at `n` signs `"orthrus-checkpoint-v1\n" || log_id || "\n" || n || "\n" || hex(h_n)` with Ed25519, every N entries or T seconds;
- `orthrus log verify` reports the first failing index and its class: edit, deletion, reorder, truncation or bad signature (S3, mutations M04 and M05).

This ADR records the choices §7 leaves open:
- hash chain or Merkle tree;
- checkpoint format and portability;
- the sidecar interface;
- the exact rule that turns evidence into a class and an index.

**Threat model.** The attacker can rewrite the log files: edit, delete, reorder or truncate entries, and edit checkpoints. The attacker does not hold the checkpoint private key. As §7 requires, Limitations states that a tail cut after the last checkpoint cannot be detected unless checkpoints are published outside the log's control.

## Options considered

### O1. Structure: hash chain or Merkle tree
- **(a) The §7 hash chain. Chosen.**
  - **Append:** constant time. The appender needs only the last entry.
  - **Verify:** one pass over the log, in linear time.
  - **Third parties:** a verifier needs only SHA-256, JCS and Ed25519, which is the A4 standalone example.
  - **What it lacks:** inclusion proofs and consistency proofs between checkpoints. A verifier must read the whole log up to a checkpoint.
- (b) An RFC 9162 Merkle tree. Leaves are hashed as `HASH(0x00 || d)` and nodes as `HASH(0x01 || l || r)` (§2.1.1). Inclusion and consistency proofs are logarithmic (§2.1.3, §2.1.4; a consistency proof has at most `ceil(log2(n)) + 1` nodes). Rejected for v1:
  - ORTHRUS's verifier holds the whole log, which is local and single-writer, so proofs buy nothing in v1;
  - a tree needs more state, either stored or recomputed, and a larger standalone verifier;
  - it departs from §7's chain formula.
  - **Kept for later:** the README roadmap already lists "Merkle proofs (if not chosen)". Proofs matter when checkpoints are published to witnesses that do not hold the log.

### O2. Checkpoint format
- **(a) §7's message, stored as one JSON object per line. Chosen.**
  - **The record:** `{"log_id", "n", "head", "key_id", "sig", "ts"}`. The signature covers exactly §7's message.
  - **Key IDs and trust:** `key_id` is the Phase 7 key ID (SHA-256 of the raw public key, hex). Trust comes from the Phase 7 trust file (ADR-0025 O3); the record's `key_id` is only a hint.
  - **`ts` is not signed.** It is informational and tells the appender when the last checkpoint was made.
  - **Key validity windows are not applied.** A trust entry's `not_before` and `not_after` would need a trusted signing time, and the unsigned `ts` is not one. A key listed in the trust file verifies checkpoints of any age; to retire a key, remove it from the trust file.
- (b) A C2SP `tlog-checkpoint` in a C2SP `signed-note`. Rejected:
  - the checkpoint's third line must be "the root of the RFC 6962 Merkle hash tree", which a chain head is not;
  - its consistency rules assume a Merkle tree.
  - **Kept for later:** §7's message already has the same three facts (origin, size, hash), so a Merkle option could adopt C2SP later.

### O3. Sidecar interface
- **(a) A library call, plus `orthrus log append`, which reads JSON Lines on stdin. Chosen.** `append` is the only sidecar entry point, and the only tlog caller of `orthrus.clock` (§0.7).
  - **The library:** takes the clock as an argument, so every test uses a fixed clock.
  - **The writer:** takes an exclusive `flock` on the entries file while appending, and syncs each write to disk (`fsync`).
- (b) A Unix-socket daemon. Rejected for v1. It adds a long-running process, socket permissions and concurrent writers, and no phase needs it yet.
- (c) A library only. Rejected, because operators then have no way to log from a shell or a non-Python agent.

### O4. Entry content
- **`action` is one of:**
  - `tool_call`, `outbound`, `file_write`, `credential_read`, `approval`.
- **Field limits:**
  - `agent_id` and `target` are non-empty strings;
  - `ts` is RFC 3339 UTC with seconds (`YYYY-MM-DDTHH:MM:SSZ`);
  - `attrs` maps ASCII keys (`^[A-Za-z0-9_.-]{1,64}$`) to a string, integer, boolean, null or list of strings. No floats (§0.7) and no nested objects.
  - Integers (`seq`, checkpoint `n`, integer `attrs` values) lie within ±(2^53 − 1), the range RFC 8785 serialises exactly; an S3 property test found that a larger value passed a looser schema but could not be hashed.
- **Why ASCII keys and no floats:** with these limits, JCS equals Python's `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`. That is what the standalone verifier uses; a property test checks the two agree.
- **Each line** is at most `max_log_line_bytes` (`policy/limits.yaml`), checked on append and on verify.
- **No secrets.** A `credential_read` entry names the credential by reference (`env:OPENAI_API_KEY`), never its value. ORTHRUS cannot check this for values passed in by the caller, so `docs/tlog-format.md` states it as the caller's duty.

### O5. From evidence to class and index
Verification reads every line in order. A line that is not valid JSON or does not match the entry schema is an **edit** at its position. Then three checks run, and the finding with the lowest index is reported. On a tie, the order is: reorder, deletion, edit, truncation, bad signature.
- **Sequence.**
  - Let `p` be the first position whose `seq` is not `p`.
  - If `seq = p` appears later in the file, it is a **reorder** at `p`.
  - Otherwise it is a **deletion** at `p`, the first missing `seq`.
- **Links**, when the sequence is intact. Two kinds of link are checked:
  - `A_0`: `e_1.prev = hex(h_0)`;
  - `L_k`: `hex(SHA-256(unhex(e_k.prev) || JCS(e_k))) = e_{k+1}.prev`.

  For the first failing link (`L_k`, or `A_0` as k = 0):
  - if the next check also fails, the edit is in the next entry's `prev`, so it is an **edit** at `k+1`. The next check is `L_{k+1}`, or for the last entry `n` the same link to a checkpoint's head: `hex(SHA-256(unhex(e_n.prev) || JCS(e_n))) = head`. It must be local: the recomputed head depends on every earlier entry, so using it would move an edit to the wrong index;
  - otherwise it is an **edit** at `k`;
  - for `A_0`, it is an **edit** at 1.
- **Checkpoints.**
  - A checkpoint whose key is not trusted, or whose signature fails over §7's message, is a **bad signature** at its `n`. This includes a checkpoint whose `head` was changed.
  - A checkpoint whose `head` differs from the recomputed `hex(h_n)` is an **edit** at `n`.
  - A checkpoint whose `n` is past the last entry is a **truncation** at the first missing index.
  - A checkpoint for another `log_id` is a **bad signature**.

**Limits of this mapping, stated in the format document:**
- **A renumbered deletion** (seq rewritten to close the gap) leaves the same evidence as an edit, so it is reported as an edit. The deletion class covers the unrenumbered case. §7 lists "a prev mismatch" under deletion; with a contiguous sequence the two cannot be told apart, so the report names the entry whose bytes no longer match.
- **An edit to `seq` itself** is reported by the sequence check, as a reorder or a deletion.
- **The tail.** Deleting the last entries, or editing the last entry after the last checkpoint, is undetectable. Deleting the last entries before the last checkpoint is a truncation.

The S3 property tests use these definitions:
- edits change any field except `seq`, at an index no later than the last checkpoint;
- deletions remove one entry that is not the last;
- swaps exchange two adjacent entries;
- truncations cut the log below the last checkpoint;
- checkpoint tampering changes a checkpoint's `head`, `n` or `sig`.

## Decision

O1(a), O2(a), O3(a), O4 and O5:
- `src/orthrus/tlog/`: append, checkpoint, verify and export, all with an injected clock;
- the CLI: `orthrus log init | append | checkpoint | verify | export`;
- schemas: `tlog-entry-v1`, `tlog-checkpoint-v1`, `tlog-meta-v1` and `tlog-verify-v1`;
- `docs/tlog-format.md`, with a standalone verifier that uses only `hashlib` and `cryptography`. A test runs the verifier on an exported log and on tampered copies.
- **The export** is a directory holding:
  - `log.json` (the log ID and schema version);
  - `entries.jsonl` and `checkpoints.jsonl`, copied byte for byte;
  - `trust.json`, the trust-file entries for the keys that signed its checkpoints.
- **Mutations:**
  - M04: the hash link omits `prev`;
  - M05: the checkpoint signature is not checked.

  Both are caught by the S3 property tests.

## Consequences

- **What it detects:** any change to the log before the last checkpoint, given an untouched checkpoint key.
- **The tail:** a cut after the last checkpoint is not detected unless checkpoints are published elsewhere. README Limitations already says so.
- **Cost:** verification is linear in the log's length; there are no proofs (O1).
- **One writer per log,** enforced by a POSIX file lock. The sidecar is POSIX-only for now.
- **`ts` is the caller's clock,** read through `orthrus.clock` in the sidecar. Checkpoint `ts` is unsigned and informational only.

## Sources

- BUILD_PROMPT §7 (tamper-evident log), §9 S3 (mutations M04 and M05), §10 Phase 8.
- RFC 9162, CT version 2.0 (Experimental, December 2021): §2.1.1 Merkle Tree Hash, §2.1.3 inclusion proofs, §2.1.4 consistency proofs: https://www.rfc-editor.org/rfc/rfc9162 (accessed 2026-12-14).
- C2SP signed-note (note layout, key IDs, Ed25519 signature type): https://c2sp.org/signed-note (accessed 2026-12-14).
- C2SP tlog-checkpoint (origin, tree size, "the root of the RFC 6962 Merkle hash tree"): https://c2sp.org/tlog-checkpoint (accessed 2026-12-14).
- RFC 8785, JSON Canonicalization Scheme: https://www.rfc-editor.org/rfc/rfc8785 (ADR-0001).
- ADR-0001 (module layout, `tlog/`), ADR-0005 (limits), ADR-0025 (keys, trust file, key IDs).

## Status

Accepted, 2026-12-14 (Phase 8).

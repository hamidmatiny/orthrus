# ORTHRUS tamper-evident log format, version 1

This document describes the files `orthrus log export` writes. With them, anyone can check a log without ORTHRUS. The design is in ADR-0028; the formulas come from BUILD_PROMPT §7.

## Files

An export, like a live log directory, holds four files:

| File | Content | Schema |
|---|---|---|
| `log.json` | `{"schema_version": "1", "log_id": "<id>"}` | `schemas/tlog-meta-v1.schema.json` |
| `entries.jsonl` | One entry per line, in order | `schemas/tlog-entry-v1.schema.json` |
| `checkpoints.jsonl` | One signed checkpoint per line | `schemas/tlog-checkpoint-v1.schema.json` |
| `trust.json` | The public keys that signed the checkpoints, in ORTHRUS's trust-file format | `schemas/trust-v1.schema.json` |

`orthrus log verify` writes its result in the form `schemas/tlog-verify-v1.schema.json` describes.

## Entries

Each line is the RFC 8785 canonical JSON (JCS) of one entry, with these fields:

- `seq`: the entry's position, starting at 1.
- `prev`: the hex hash of the chain before this entry, `hex(h_{seq-1})`.
- `ts`: the time it was appended, in UTC to the second (`YYYY-MM-DDTHH:MM:SSZ`).
- `agent_id`: the agent that acted.
- `action`: one of `tool_call`, `outbound`, `file_write`, `credential_read` or `approval`.
- `target`: what it acted on. A credential is named **by reference** (`env:OPENAI_API_KEY`), never by value. The caller must ensure this: ORTHRUS cannot tell a secret value from any other string.
- `attrs`: a flat object.
  - **Keys:** ASCII, matching `^[A-Za-z0-9_.-]{1,64}$`.
  - **Values:** a string, an integer, a boolean, null or a list of strings. Floats and nested objects are not allowed.

**JCS without a JCS library.** With these limits, an entry's JCS bytes equal Python's `json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`. ORTHRUS's tests check this.

## The chain

```
h_0 = SHA-256("orthrus-tlog-v1" || 0x00 || log_id)
h_i = SHA-256(h_{i-1} || JCS(e_i))
```

Here `||` joins bytes. `log_id` is UTF-8, and hashes are joined as raw 32-byte values, not hex.

## Checkpoints

A checkpoint signs the head after entry `n`. Each line is:

```
{"head": hex(h_n), "key_id": "<hex>", "log_id": "<id>", "n": <n>, "sig": "<base64>", "ts": "<time>"}
```

- **`sig`** is an Ed25519 signature over these UTF-8 bytes, joined with `\n`:
  ```
  "orthrus-checkpoint-v1\n" || log_id || "\n" || decimal(n) || "\n" || hex(h_n)
  ```
- **`key_id`** is the hex SHA-256 of the signer's raw 32-byte public key. It is only a hint: the verifier decides which keys to trust.
- **`ts` is not signed.** For that reason the verifier ignores the trust file's `not_before` and `not_after` for checkpoint keys (ADR-0028 O2).

## What verification reports

`orthrus log verify` reports the first failure, as a class and an index:

| Class | Meaning | Index |
|---|---|---|
| `reorder` | `seq` is out of order | the first position whose `seq` is wrong |
| `deletion` | a `seq` is missing | the first missing `seq` |
| `edit` | an entry's content no longer matches the chain, or a line is unreadable | the entry whose bytes changed |
| `truncation` | the log ends before a checkpoint's index | the first missing index |
| `bad_signature` | a checkpoint is unsigned by a trusted key, its signature fails, it names another log, or it is unreadable | the checkpoint's `n` (0 if unreadable) |

When two failures have the same index, the earlier class in this table is reported. `verified_through` is the highest checkpoint index that verified, or 0 when any check failed.

**Limits:**
- **The tail.** Deleting entries after the last checkpoint, or editing the last entry after it, cannot be detected. Publish checkpoints somewhere the log's writer does not control.
- **Renumbering.** A deletion whose later entries were renumbered leaves the same evidence as an edit, so it is reported as an edit.
- **`seq` edits.** An edit to an entry's `seq` is reported as a reorder or a deletion.

## Standalone verifier

The script below uses only the Python standard library and `cryptography`. It recomputes the chain and checks every checkpoint against `trust.json`. It reports the first problem it meets, but does not classify it as `orthrus log verify` does.

Usage: `python verify_tlog.py <export directory>`. It prints `ok` and exits 0, or prints the problem and exits 1.

<!-- standalone-verifier -->
```python
import base64
import hashlib
import json
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def jcs(entry):
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def records(path):
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def main(directory):
    root = Path(directory)
    log_id = json.loads((root / "log.json").read_text("utf-8"))["log_id"]
    keys = {
        k["key_id"]: Ed25519PublicKey.from_public_bytes(base64.b64decode(k["public_key"]))
        for k in json.loads((root / "trust.json").read_text("utf-8"))["keys"]
    }
    heads = [hashlib.sha256(b"orthrus-tlog-v1\x00" + log_id.encode()).digest()]
    for i, entry in enumerate(records(root / "entries.jsonl"), 1):
        if entry["seq"] != i:
            return f"seq {entry['seq']} at position {i}"
        if entry["prev"] != heads[-1].hex():
            return f"prev mismatch at {i}"
        heads.append(hashlib.sha256(heads[-1] + jcs(entry)).digest())
    for cp in records(root / "checkpoints.jsonl"):
        n = cp["n"]
        message = f"orthrus-checkpoint-v1\n{log_id}\n{n}\n{cp['head']}".encode()
        key = keys.get(cp["key_id"])
        if key is None or cp["log_id"] != log_id:
            return f"untrusted checkpoint at {n}"
        try:
            key.verify(base64.b64decode(cp["sig"]), message)
        except InvalidSignature:
            return f"bad signature at {n}"
        if n >= len(heads):
            return f"truncated before {n}"
        if cp["head"] != heads[n].hex():
            return f"head mismatch at {n}"
    return None


if __name__ == "__main__":
    problem = main(sys.argv[1])
    print(problem or "ok")
    sys.exit(1 if problem else 0)
```

# ADR-0025: Agent identity: signed manifests with local Ed25519 keys, verified against what is deployed

## Context

Phase 7 (BUILD_PROMPT §10, P7-A1 to P7-A4) adds agent identity. The bill asks for verifiable provenance and identity that is not only self-attested (§2(a)(1)(G), §2(a)(4)(B)–(C); `docs/bill-alignment.md`). ORTHRUS answers with two independent signals:

1. **A signed manifest.** An agent's owner declares its tools, permissions, model, owner and configuration, and signs that declaration.
2. **An observed configuration digest.** `orthrus manifest verify` re-scans the code and compares what is deployed now with what was declared. A valid signature over a stale or swapped configuration still fails.

**Threat model (§4.3, AD3, AS3):**
- the manifest file and every key it names may be attacker-controlled;
- forged or altered manifests must fail;
- a valid signature over the wrong deployment must fail;
- malformed input must not crash or exhaust the verifier;
- private signing keys are an asset: a stolen key forges manifests.

**Constraints:**
- tests never touch the network;
- private keys are never written into the repository;
- output is deterministic (§0.7);
- dates come from `--as-of`, never the clock (§0.7).

**Where the configuration fragment is.** Static findings record one line for most kinds: the MCP server's key line, the CI step's `uses:` or `run:` line, the workload's name line, the IaC resource line. Code findings (framework agents, raw SDK loops, agent-CLI launches) record the call's full line span. A digest of only the recorded lines would miss most configuration changes, such as an MCP server's command or environment.

## Options considered

### O1. Signing keys

1. **Local Ed25519 keys by default (chosen).**
   - Free, offline and testable.
   - Signatures are deterministic: RFC 8032 §8.2 says "EdDSA signatures are deterministic", so the same manifest and key give the same envelope bytes.
   - Keys are 32 bytes. `cryptography` (PyCA) is already the crypto choice (ADR-0001).
2. **Sigstore keyless as the default.** Rejected as the default.
   - Signing needs an OpenID Connect identity: Fulcio binds an ephemeral key to that identity for a short time.
   - Signing contacts Sigstore services and logs to Rekor, so it needs the network.
   - Outside CI, the operator would need an interactive login.
3. **Sigstore keyless as an optional extra (accepted, but deferred).**
   - Sigstore keyless fits where an ambient OIDC identity exists, which in practice is a CI job.
   - `sigstore-python` (Apache-2.0) can verify offline from a bundle (`--offline`).
   - It is deferred to Phase 12, which builds the GitHub Action that would hold that identity. Until then, nothing in ORTHRUS imports `sigstore`, and no test needs it.
4. **GPG or SSH signatures.** Rejected. Key management and verification semantics vary across installations, and neither gives a payload-typed envelope.

### O2. Envelope and payload

1. **DSSE envelope around an in-toto Statement v1 (chosen).**
   - **Envelope:** `{"payload", "payloadType", "signatures": [{"keyid", "sig"}]}`, with payload and signature in standard base64.
   - **What is signed:** the signature covers `PAE(payloadType, payload)` = `"DSSEv1" SP LEN(type) SP type SP LEN(body) SP body`, with LEN in ASCII decimal. The payload type is bound into the signature.
   - **payloadType:** `application/vnd.in-toto+json`, as the in-toto envelope specification requires.
   - **The Statement:**
     - `_type` is `https://in-toto.io/Statement/v1`;
     - one subject: `name` is the agent ID, and `digest.sha256` is the SHA-256 of the JCS form of the manifest's `config_digests`;
     - `predicateType` is `https://github.com/hamidmatiny/orthrus/schemas/manifest-v1.schema.json`;
     - `predicate` is the manifest.
   - **Payload bytes:** the JCS form of the Statement.
2. **A detached signature over the JCS manifest.** Rejected. Nothing binds the signature to what kind of document it signs, and a verifier cannot tell a manifest signature from any other signature by the same key.
3. **JWS.** Rejected. Its algorithm header invites algorithm confusion, and DSSE was designed to avoid exactly that.

### O3. Which keys verify

1. **Only keys in an operator-supplied trust file (chosen).**
   - The trust file is `schemas/trust-v1.schema.json`. Each entry gives a key ID (SHA-256 of the raw 32-byte public key, hex), the public key (base64, 32 bytes), a name, and `not_before`/`not_after` dates.
   - DSSE's `keyid` is an "unauthenticated hint" that "MUST NOT be used for security decisions". It only selects which trusted key to try; the signature decides.
   - A key outside its validity window on the `--as-of` date fails with `key_expired` or `key_not_yet_valid`. That is S4's "expired key".
2. **Trust a public key carried in the envelope.** Rejected. Anyone can sign with their own key (threat model §4.3).

**Several signatures:** DSSE validity is "at least t of n unique trusted public keys", with t chosen by the application. ORTHRUS uses t = 1.

### O4. What a configuration digest covers

1. **The parsed configuration fragment for structured kinds, and the call's source span for code kinds, each with secret values masked (chosen).**
   - **Which fragment each detector supplies:**

     | Kind | Fragment |
     |---|---|
     | MCP server | the server's entry object |
     | CI step | the step mapping, with the job's effective `permissions` |
     | CI job (a Copilot coding-agent job) | the job mapping |
     | Kubernetes workload | the workload document |
     | IaC resource | the resource body |

   - **Code kinds:** the fragment is the text of the call's lines, with line endings and trailing spaces normalised.
   - **Masking:** before hashing, these values become `"<redacted>"`:
     - values under `env`, `environment` and `headers`;
     - the `value` of a Kubernetes env entry;
     - the value of any key whose name, upper-cased with `-` read as `_` and a leading `_` added, ends in a credential suffix from the scope policy (`policy/surfaces/scope.yaml`, so `api_key`, `password` and `GITHUB_TOKEN` all count).

     References such as `${{ secrets.X }}` or `${env:X}` are kept. So a manifest never carries a hash that depends on a secret value in those places.
   - **Encoding:** non-JSON scalars are canonicalised: numbers become their decimal text, and dates and other types their string form. This is because JCS refuses floats (ADR-0001).
   - **Digest:** `sha256(JCS({"kind", "fragment"}))`.
   - **Per agent:** a manifest lists one digest per location as `{file, sha256}`, sorted. Locations are compared by file and digest, not by line, so code that moves within a file does not change the digest set.
2. **A digest of the recorded line span only.** Rejected. For most kinds the span is one line, so a changed command, image or environment would go unseen.
3. **A digest of the whole file.** Rejected. Any unrelated edit would read as a mismatch, and a file can hold many agents.

   - **Masking inside a secret container:** structure, `name` fields and references are kept, and every other value is redacted. So adding, removing or renaming a variable changes the digest, but rotating its value does not.

**Residual risk.** A secret written as a literal in code (`api_key="sk-…"`), or in a field the masking rule does not name (an MCP `args` token, or a token in a `url` query string), is inside a hashed fragment. Brute-forcing it from the digest needs every other byte of the fragment and is infeasible for a high-entropy key, but a weak literal could be guessed. The digest is never the hash of the secret alone, and the S1 test checks exactly that.

### O5. Private-key handling

1. **`orthrus manifest keygen` writes the private key as PKCS#8 PEM, created exclusively with mode 0600 (chosen).**
   - The key is encrypted with a passphrase read from the environment variable named by `--passphrase-env`.
   - It refuses an existing file, and refuses any path inside a git work tree (any parent directory containing `.git`). A private key cannot be written into a repository by mistake.
   - The public half is written as a ready-to-use trust file.
2. **Store keys in the OS keychain.** Rejected for now: the API differs by platform and it is hard to test offline.

## Decision

O1 (1) now; O1 (3) deferred to Phase 12. O2 (1), O3 (1), O4 (1) and O5 (1).

**Schemas:** `manifest-v1`, `trust-v1`, `dsse-envelope-v1` (the envelope and Statement shape ORTHRUS reads) and `verify-v1` (the result), all under `schemas/`.

**Commands** (`src/orthrus/identity/`):

| Command | What it does |
|---|---|
| `orthrus manifest keygen --private FILE --trust-out FILE [--name NAME] [--not-before DATE] [--not-after DATE] [--passphrase-env VAR]` | Creates a key pair: the private key at `--private`, the public half as a trust file at `--trust-out`. |
| `orthrus manifest init PATH [--agent ID] --out DIR [--repo NAME] [--as-of DATE]` | Scans `PATH` and writes one unsigned manifest per agent, pre-filled with what the scan observed. The owner edits the declared fields before signing. |
| `orthrus manifest sign MANIFEST --key FILE [--passphrase-env VAR] --out FILE` | Validates the manifest against its schema and writes the DSSE envelope. |
| `orthrus manifest verify ENVELOPE --trust FILE --path PATH [--repo NAME] [--as-of DATE] [--out FILE]` | Prints a canonical JSON result (`verify-v1`). |

**What `verify` checks:**
- **The envelope:**
  - every input is read under the size limit, the JSON depth guard and duplicate-key refusal; a file that is not JSON is `envelope_invalid`, and one past a limit exits 3;
  - the envelope is checked against the DSSE shape, and the Statement and manifest against their schemas;
  - the subject digest and name must match the manifest.
- **Signatures:** the first trusted key that verifies, within its validity window, makes the signature good.
- **The deployment:** it re-scans `PATH` and finds the agent by ID. Then it compares, per field: `kind`, `name`, `owner`, `model`, `tools` (names and sources), `permissions` (per tool) and `config_digests`. Each field gets a status:
  - `match` or `mismatch`;
  - `unobserved`, when the scanner cannot observe the field yet. That covers an owner it cannot resolve (CODEOWNERS comes later), a model it reports as unknown, and permissions before risk classification exists (Phase 9). An unobserved field is reported but is neither a match nor a mismatch.

  `config_digests` and `tools` are always observed, so the second signal never rests only on what the manifest claims.
- **Result codes:** `verified`, or one or more of:
  - `envelope_invalid`;
  - `signature_invalid` (a wrong key, an altered payload or an altered signature);
  - `key_unknown`;
  - `key_expired`;
  - `key_not_yet_valid`;
  - `agent_not_found`;
  - `field_mismatch`, with a list of `{field, declared, observed}`.
- **Exit codes:**
  - 0: verified;
  - 1: a verification failure;
  - 2: a usage error, or an invalid trust file;
  - 3: a safety limit was hit.

## Consequences

- An agent passes `verify` only when a trusted key signed its manifest **and** today's code still matches the declaration. That is the two-signal identity the bill asks for. Mutation M06 (the verifier returns OK on a digest mismatch) must be caught.
- **Determinism:** manifests and envelopes are byte-deterministic for a given key. Tests generate a fresh key each run, and no private key, fixed seed or PEM private key is committed. A test fails if any PEM private key appears in the tree. That test covers generated files too: during this phase it caught an evidence report that quoted an ephemeral test key from a failure message. Since then, tests assert on booleans or hashes of key material, never on the bytes.
- **Detector changes** (a new policy version) can change what a re-scan observes. The manifest records the policy versions it was made with, and `verify` reports them next to the current ones, so a reader can tell a detector change from a deployment change.
- **The inventory's `manifest` field** (reference and status) is not filled in by a scan yet. Linking manifests into `scan` is a later step (Phase 12 at the latest), not part of this ADR.
- **Module dependencies:** `identity/` also depends on `discover.static` and `safety`, beyond the `model`, `report.canonical_json` and `cryptography` listed in ADR-0001's module table, because `verify` re-scans and reads untrusted files. Detectors hand each finding's configuration fragment to the scan, which stores only its digest on the finding, never the fragment.
- **Sigstore keyless** is deferred, as are a hardware key or OS keychain.

## Sources

- DSSE protocol (PAE definition; "Optional, unauthenticated hint" for KEYID; "(t, n)-ENVELOPE is valid if the enclosed signatures pass the verification against at least t of n unique trusted public keys"), https://github.com/secure-systems-lab/dsse/blob/master/protocol.md, accessed 2026-12-13.
- DSSE envelope (field names; "Either standard or URL-safe encoding is allowed"; "An envelope MAY have more than one signature"), https://github.com/secure-systems-lab/dsse/blob/master/envelope.md, accessed 2026-12-13.
- in-toto Statement v1 (`_type`, `subject`, `predicateType`, `predicate`), https://github.com/in-toto/attestation/blob/main/spec/v1/statement.md, accessed 2026-12-13.
- in-toto envelope layer (`payloadType` "MUST be set to `application/vnd.in-toto.<predicate>+json` or to `application/vnd.in-toto+json`"), https://github.com/in-toto/attestation/blob/main/spec/v1/envelope.md, accessed 2026-12-13.
- RFC 8032, EdDSA (32-byte public keys and 64-byte signatures for Ed25519; §8.2 "EdDSA signatures are deterministic"), https://www.rfc-editor.org/rfc/rfc8032, accessed 2026-12-13.
- `cryptography`, Ed25519 (`Ed25519PrivateKey.generate`, `sign`, `Ed25519PublicKey.from_public_bytes`, `verify` raising `InvalidSignature`), https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/, and key serialization (`BestAvailableEncryption`), https://cryptography.io/en/latest/hazmat/primitives/asymmetric/serialization/, accessed 2026-12-13.
- sigstore-python README ("Signing with sigstore-python depends on multiple Sigstore services"; `--offline` verification from a bundle; Apache 2.0), https://github.com/sigstore/sigstore-python, accessed 2026-12-13.
- Sigstore signing overview (Fulcio binds an ephemeral key to an OpenID Connect identity for a short time; signing events are logged in Rekor), https://docs.sigstore.dev/cosign/signing/overview/, accessed 2026-12-13.
- BUILD_PROMPT §0.7, §0.8, §0.10, §4, §9 (S4, M06), §10 Phase 7; `docs/threat-model.md` §4.3; ADR-0001 (crypto and keyless rows, O3); ADR-0010; ADR-0023.

## Status

Accepted, 2026-12-13.

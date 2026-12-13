# ADR-0024: HTML and Markdown reports, and `orthrus diff`

## Context

Phase 6 (P6-A3, P6-A4, P6-A5) adds reports for people, plus a diff between two inventories.

**Report contents are untrusted.** Agent names, descriptions, tool names, file paths and anchors all come from the scanned repository (threat model: "HTML/script injection into reports via agent names, tool names, descriptions").

**Safety rules (§0.8):**
- Jinja2 with `autoescape=True`;
- a strict CSP: `default-src 'none'; style-src 'sha256-…'; img-src data:`;
- no external URLs;
- no inline JS.

**S6 tests:**
- agent names with `<script>`, quotes and `javascript:` URLs are escaped;
- a CSP is present;
- the output contains no `http(s)://`.

**Delivery and Markdown risks:**
- A report is a local file, so the CSP can only come from a `<meta http-equiv>` element. CSP Level 3 allows that, except for `frame-ancestors`, `report-uri` and `sandbox`, and asks that the element come as early in the document as possible.
- Markdown reports are rendered by many viewers (GitHub, IDEs). Most of them render inline HTML and auto-link URLs.

## Options considered

### O1. Keeping URLs from repository text out of the HTML

The S6 condition "no `http(s)://` in output" has to hold even when a repository string contains a URL, for example an MCP server's endpoint in an anchor or a description.

1. **Defang every untrusted string before rendering (chosen).** Each `://` becomes `[:]//`, case-insensitively. The text stays readable and reversible, nothing in the report can be followed as a link, and a test can check the whole output.
2. **Escape only, and rely on the report having no `href`.** Rejected. A raw URL in text is still copied and clicked by readers, and the S6 check as written would fail.
3. **Drop strings that contain URLs.** Rejected: it loses evidence.

### O2. CSP and styles

1. **One `<style>` element whose SHA-256 is computed when the report is rendered and placed in a `<meta http-equiv="Content-Security-Policy">` as the first child of `<head>` (chosen).**
   - The policy is: `default-src 'none'; style-src 'sha256-<b64>'; img-src data:; base-uri 'none'; form-action 'none'`.
   - `base-uri` and `form-action` are added because `default-src` does not cover them.
   - There is no script, no `href`, no `src` and no form.
2. **`style-src 'unsafe-inline'`.** Rejected: it is weaker than the spec's rule.
3. **An external stylesheet file.** Rejected: an extra file to ship and keep beside the report, and the spec names a hash-pinned style.

### O3. Markdown safety

1. **Escape every untrusted string for CommonMark and for HTML (chosen).**
   - `&`, `<` and `>` become entities.
   - The characters that can open markup in a paragraph, heading or table cell are backslash-escaped: `\`, backtick, `*`, `_`, `[`, `]`, `|`, `~` and `#`.
   - Line breaks, tabs and control characters become one space, so a string cannot break a table row or start a block.
   - `://` is defanged as in O1. GFM's extended autolinks need no scheme, so `www.` becomes `www[.]`, and an e-mail-like `a@b.c` becomes `a[@]b.c`. A backslash escape would not do here: it is resolved before the autolink step sees the text.
2. **Put untrusted strings in code spans.** Rejected. A backtick inside the string ends the span, and many renderers still auto-link inside it.

### O4. `orthrus diff` output

1. **A canonical JSON document (`schemas/diff-v1.schema.json`), or the same content as Markdown with `--format md` (chosen).** The document holds:
   - added and removed agents;
   - changed agents, each with the names of the top-level fields that differ;
   - permission changes as added and removed (tool, source, class, evidence) tuples;
   - policy-version changes;
   - a summary.

   Everything is sorted, and the agent ID is the join key. IDs do not depend on line numbers (ADR-0001 O3), so a moved agent is "changed" (field `locations`), not removed and added.
2. **A text-only summary.** Rejected: a CI job could not read it, and nothing could be validated.
3. **A JSON Patch (RFC 6902) between the two documents.** Rejected. Array indices make it unreadable, and it does not express "permission added to tool X".

### O5. `diff` inputs are untrusted files

1. **Read each input under `policy/limits.yaml` (chosen).**
   - Size: the file-size cap.
   - Parse: `load_json`, with its depth guard and duplicate-key refusal.
   - Validation: against `inventory-v1.schema.json`.
   - Failures: an invalid or unparsable inventory exits 2, and a limit exits 3.
2. **Trust inventories because ORTHRUS wrote them.** Rejected. A diff is often run on files from CI artifacts or other people.

## Decision

O1 (1), O2 (1), O3 (1), O4 (1) and O5 (1).

**Reports** (`src/orthrus/report/html.py`, `markdown.py`, templates in `src/orthrus/report/templates/`):

- **Template environment:**
  - Jinja2 `Environment` with `autoescape=True` set explicitly, `StrictUndefined`, and a `FileSystemLoader` on the package's template directory.
  - Every untrusted string passes through `defang` before the template sees it.
  - The stylesheet is a packaged constant, inserted as trusted markup, and its hash goes into the CSP.
- **Report contents:**
  - tool version, `as_of` and policy versions;
  - counts by kind;
  - one row per agent, sorted by ID: name, kind, origin, framework, model, tools with permission classes, credential reference names, locations, autonomy, HITL gates, owner and risk;
  - skipped files with their reasons.
  - The HTML shows the anchors as escaped text, and the Markdown shows none.
- **What the reports never contain:** a link, a script, an image, an absolute URL or a secret value. Only reference names appear; values never reach the model (S1).
- **The Markdown report** uses the same data and order as the HTML, with each untrusted string escaped per O3.

**Diff** (`src/orthrus/report/diff.py`): `orthrus diff OLD.json NEW.json [--format json|md] [--out FILE] [--policy DIR]`.
- It writes to `--out`, or to stdout.
- It exits 0 when both inputs are valid. A non-zero "changes found" exit is not added before a phase asks for it.

## Consequences

- A reader sees `https[:]//host` where the repository had a URL. That is the price of the S6 condition and of reports that cannot send a click anywhere.
- The CSP hash ties the report to its exact stylesheet. Changing the CSS changes the hash, and the golden files with it.
- Mutation M08 (autoescape disabled) is caught by the S6 tests. Further mutations cover the defanging, the CSP element and the diff input limits.
- A diff of two inventories from different policy versions is allowed. Its `policy_changes` list says so, so a reader can tell a detector change from a code change.

## Sources

- W3C, Content Security Policy Level 3, Working Draft, 8 December 2026 (hash-source grammar; `<meta http-equiv>` delivery; directives not supported in meta; place meta early), https://www.w3.org/TR/CSP3/, accessed 2026-12-13.
- Jinja2 API, autoescaping ("If set to True the XML/HTML autoescaping feature is enabled by default"), https://jinja.palletsprojects.com/en/stable/api/#autoescaping, accessed 2026-12-13.
- CommonMark specification (backslash escapes, raw HTML, autolinks), https://spec.commonmark.org/0.31.2/, accessed 2026-12-13.
- RFC 6902, JSON Patch, https://www.rfc-editor.org/rfc/rfc6902, accessed 2026-12-13.
- BUILD_PROMPT §0.8, §3.4 (`orthrus diff OLD.json NEW.json`), §9 (S6, M08), §10 Phase 6; `docs/threat-model.md`; ADR-0001 O3 and the HTML row of its technology table; ADR-0005; ADR-0023.

## Status

Accepted, 2026-12-13.

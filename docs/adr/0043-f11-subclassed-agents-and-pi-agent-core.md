# ADR-0043: Fix F11, agents built from a subclass of a listed agent class, and pi-agent-core (pattern P2)

## Context

- **Pattern P2 (ADR-0040)** covers agents built from a constructor that `policy/surfaces/frameworks.yaml` does not list, or from a subclass of a listed agent class.
  - It has 6 misses: dev-2 5 repositories / 5, dev3 1 / 1.
  - ADR-0040 O5 predicted an upper bound of dev-2 +5 and dev3 +1.
- **The starting point is the ledger after F10b:** dev-2 108/146 (0.7397), dev3 5/17 (0.2941).
- **The six misses, by code shape:**

| Set | Shape | Framework | Seen in |
|---|---|---|---|
| dev-2 | `return MemoryRetrieverAgent(model=..., ...)`, where `class MemoryRetrieverAgent(CodeAgent)` is defined in the same file | smolagents (listed) | 1 repository |
| dev-2 | `new Agent({ initialState: { model, tools, ... } })` | pi-agent-core (not listed) | 2 repositories: this one, and dev3's |
| dev3 | `new Agent({ initialState: { model, tools, ... } })` | pi-agent-core (not listed) | (the same 2) |
| dev-2 | `defineAgent({ model, ... })` | eve (not listed) | 1 repository |
| dev-2 | `cogito.ExecuteTools(llm, fragment, opts...)` | cogito (not listed) | 1 repository |
| dev-2 | object literals `{ name, tools, ... }` returned from a function and used elsewhere as deepagents sub-agent specs | deepagents (listed) | 1 repository |

- **ADR-0040 O2(b) rejected entries for frameworks seen once,** the JANUS failure §0.11 records. So eve and cogito are out of scope.
- **pi-agent-core is seen in two repositories, one in each dev set.** Its constructor and tool list are documented by the vendor (see Sources).

## The rule, in words (written before its code)

F11 has two parts. They are scored as one fix, in steps F11a and F11b, each with its own delta line.

**F11a: a subclass of a listed agent class.** A call is a K1 agent of framework *X* when all of these hold:
1. In the same file, a class is declared whose base class, resolved through the file's imports, is a `constructor` of a `kind: constructor` signature for *X*, and the file imports one of that signature's `imports`. Examples:
   - Python: `class Mine(CodeAgent)`;
   - TypeScript/JavaScript: `class Mine extends Agent`;
   - Java: `class Mine extends Agent`;
   - C#: `class Mine : ChatClientAgent`.
2. The call constructs that subclass: `Mine(...)` in Python, `new Mine(...)` elsewhere.
3. The signature's other conditions (tools bound, unless `builtin_actions`) are met by the call's own arguments, or by the base-constructor call inside the subclass (`super().__init__(..., tools=...)`, `super({ tools })`, `base(...)`).

The finding is reported at the subclass call, with the base signature's framework and provider.

**F11b: pi-agent-core.** A new `frameworks.yaml` signature, written from the vendor's README, not from a repository:
- language `ts_js`, imports `@earendil-works/pi-agent-core`, constructor `Agent`;
- tools at the member path `initialState.tools` (ADR-0019 `tool_paths`);
- `implies_loop: true`, because the README states that the agent runs the tool loop itself;
- framework `custom`, because pi-agent-core is not in the ADR-0007 framework vocabulary (ADR-0007 O7).

*Reading of "the member path `initialState.tools`" (recorded 2026-12-30, before F11b's results were seen):* a JavaScript shorthand property `{ tools }` is the member `tools: tools`. The tree-sitter front-end records it as a member, as it already did for a key. Both pi-agent-core misses in the table use that form. No other TS/JS signature has `tool_paths`.

*The `./local-agent` test (operator, 2026-12-30).* A class named `Agent` imported from the project's own `./local-agent` is not a pi-agent-core agent. Two checks reject it: the file's imports must include the package, and the bare constructor name must resolve into it. Since `a8e3978` both go through one function, `ir.under()`. The evidence harness applies one find/replace per break, so a single break in `under()` changes both checks. Break E1317 (a relative import counts as inside every listed package) makes the test fail. The test is kept.

**Not covered, and reported as missed:**
- eve's `defineAgent` and cogito's `ExecuteTools`: frameworks seen once (ADR-0040 O2(b)).
- deepagents sub-agent specs written as object literals that a function returns. They are not constructor calls, and nothing in the file shows they become agents.
- A subclass declared in one file and constructed in another: F11a is same-file only.
- Go, which has no classes.
- Tools added only after construction (`agent.state.tools = [...]`, which the pi-agent-core README also documents).

## Why the rule is not fitted to the repositories that motivated it

- **F11a names no framework, class or repository.** It applies to every constructor signature in `frameworks.yaml`, in four languages, and adds no policy data. Subclassing a framework's agent class to give it fixed tools or a prompt is a general object-oriented use of any such class.
  - **Single-repo evidence (ADR-0040 O5):** its only dev evidence is one repository (smolagents). It is reported as unproven until draw #2.
- **F11b is one framework entry, taken from the vendor's README.** It is not one framework seen once: the shape occurs in two independent repositories in two different dev sets.
  - It is still an entry for one framework, so it does not generalise beyond pi-agent-core. Its effect on other code is measured only by draw #2.
- **Both parts face the 0.02 rule** on dev, dev-2, author-dev and dev3.
- **Dev fixtures,** labelled before any detector runs on them, give each part its nearest negative:
  - F11a: a subclass of a framework's *non-agent* class (a tool or model class) that is constructed. It must stay negative.
  - F11a: a subclass of a listed agent class, constructed with tools. It must be positive.
  - F11b: a pi-agent-core `Agent` without tools, and with no built-in actions. It must stay negative.

## Predicted gains (upper bound, written before any code)

| Step | dev-2 | dev3 |
|---|---|---|
| F11a | +1 (to 109/146, 0.7466) | +0 |
| F11b | +1 | +1 (to 6/17, 0.3529) |
| F11 total | +2 (to 110/146, 0.7534) | +1 (to 6/17, 0.3529) |

ADR-0040 O5's upper bound for P2 was dev-2 +5, dev3 +1. The three dev-2 misses that are left out (eve, cogito, deepagents specs) account for the difference.

## Result (2026-12-30, scored on committed code)

| Step | Commit | dev-2 | dev3 | dev |
|---|---|---|---|---|
| F11a | 48027f9 | +1 (109/146, 0.7466) | +0 | the strands fixture positive found; neither negative flagged |
| F11b | c68f721 | +1 (110/146, 0.7534) | +1 (6/17, 0.3529) | the pi-agent-core fixture without tools stays negative |
| F11 total | | +2, as predicted | +1, as predicted | |

- Each step was within the 0.02 rule. Scoring runs 12 to 15 were made on a clean tree.
- F11a stays "single-repo evidence", unproven until draw #2. Its dev-2 gain is the one smolagents repository.
- **Java:** no Java signature in `frameworks.yaml` is of kind `constructor`; all four are `chain`. So F11a records Java classes but cannot report a Java subclass under the current policy.

## Options considered

- **(a) F11a and F11b as above. Chosen.**
- (b) F11a only. This forgoes the one P2 shape seen in more than one repository.
- (c) Also add eve and cogito entries. Rejected by ADR-0040 O2(b): frameworks seen once.
- (d) Treat any class whose name ends in `Agent` as an agent. Rejected: a name heuristic, with nothing in the code to separate an agent from any other class.

## Decision

Adopt (a) (operator, 2026-12-30).

## Consequences

- One IR addition: classes per file, with their base classes resolved through imports, and the base-constructor call inside each. Front-ends: Python, TypeScript/JavaScript, Java and C#.
- One policy entry in `frameworks.yaml`, with a `policy_version` bump.
- F11 is marked single-repo evidence for F11a. F11b's evidence is two repositories.

## Sources

- ADR-0002 D1 (K1 framework agents), ADR-0007 O7 (custom), ADR-0010 O3 (constructor signatures), ADR-0019 (`tool_paths`), ADR-0040 (P2, O2, O5), ADR-0042 (F10).
- earendil-works/pi, `packages/agent` README (`@earendil-works/pi-agent-core`: `new Agent({ initialState: { systemPrompt, model, ... } })`, tools in `initialState.tools`, "If the assistant calls tools, the loop continues"): https://github.com/earendil-works/pi/tree/main/packages/agent (the package page with its README, reached from the old `pi-mono` path), accessed 2026-12-30. The npm page (https://www.npmjs.com/package/@earendil-works/pi-agent-core) refused automated access on 2026-12-30.
- smolagents, `CodeAgent`: https://pypi.org/project/smolagents/, accessed 2026-12-06 (as cited in `frameworks.yaml`).

## Status

Proposed 2026-12-30. Accepted 2026-12-30 (operator), as written, before any F11 code.

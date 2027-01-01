# ADR-0047: Fix F14, agents in Jupyter notebook code cells (pattern P3)

## Context

- **ADR-0040 P3:** ADR-0002 D2 says Jupyter notebooks are code and their code cells are labelled under the same rules. The static scanner reads no `.ipynb` file, so every agent in a notebook is missed. ADR-0040 O5 predicted dev-2 +15 and dev3 +0 for F14.
- **What the scanner does today** (`src/orthrus/discover/static/scan.py`): Python is read from files ending in `.py` only. A notebook is a JSON document (nbformat 4) whose `cells` array holds Markdown and code cells; each cell's `source` is a list of strings, one per line, or a single string.
- **The P3 misses**, read in the fetched dev-2 corpus on 2026-12-31: Roji-val/A2A_ADK_MCP L0011 to L0025, fifteen Google ADK `Agent(` constructions in `examples/adk_tutorial.ipynb`. The notebook has a Python kernel, list-form sources, and two `!pip install` lines. One more miss is the dev fixture `bench/dev/python/notebooks/explore.ipynb` L0019 (OpenAI Agents SDK), labelled in an earlier phase.
- **Other notebooks in the dev sets** (searched 2026-12-31): none in dev3, and none in dev-2 besides A2A_ADK_MCP. `bench/dev` holds only `explore.ipynb` before this ADR's fixtures.
- **nbformat** (the Jupyter notebook format, read 2026-12-31): multi-line strings such as code input "MAY be split into lists of strings" on disk, so `source` is one string or a list; the cell types are Markdown, code and raw; a code cell's outputs "correspond to messages produced as a result of executing the cell". The kernel's language is in `metadata.language_info.name` ("the programming language of the kernel") and in the kernel spec's `language` ("The name of the language of the kernel", Jupyter Client), which notebooks store under `metadata.kernelspec`.
- **IPython syntax that is not Python** (IPython tutorial, read 2026-12-31): line magics take "the rest of the line"; cell magics "are prefixed with a double `%%`" and take "the lines below it"; `!` runs a system shell command, and `files = !ls` captures its output. IPython's help syntax `obj?` is not Python either.

## The rule, in words (written before its code)

A notebook file (`.ipynb`) in the scan is read as Python when its language is Python, and its code cells go through the same K1 detectors as a `.py` file. Findings are reported at the notebook's own line numbers.

- **Which notebooks.** The language is `metadata.kernelspec.language`, else `metadata.language_info.name`. A notebook that names another language is not read. A notebook that names none is read as Python, nbformat's default kernel.
- **Which cells.** Only cells with `cell_type: code`. Markdown and raw cells are documentation (ADR-0002 D2), and a code cell's `outputs` are what it printed, not code; neither is read.
- **IPython syntax.**
  - A cell whose first non-blank line starts with `%%` is a cell magic; its body is another language or a directive, so the whole cell is left out.
  - A line whose first non-blank character is `%` or `!` (a line magic or shell escape) is read as a blank line.
  - A cell that still does not parse as Python on its own (for example `Agent?`) is left out. The other cells are still read.
- **One module.** The cells that parse are joined in order into one Python module, so an import in an earlier cell resolves a call in a later one, as in the running kernel. Top-level `await`, which notebooks allow, is parsed as the `.py` path already does.
- **Line numbers.** Each line of a cell is reported at the line of the notebook file that holds its JSON string. When a cell's `source` is one string, all its lines are on that one line of the file, and a finding there is reported at that line.
- **Safety.** The notebook is parsed with the JSON limits the scanner uses elsewhere (CLAUDE.md §0.8: file size, total bytes, nesting depth). Nothing in it is executed.
- **Test paths.** A notebook under a test path is not read, as for any code file (ADR-0002 D2).

**Not covered, and reported as missed:** code in cells of other languages (an `%%bash` cell that runs an agent CLI, an R or Julia kernel), notebooks in other formats (Jupytext `.py:percent` files are already `.py`; `.Rmd` and Quarto `.qmd` are not read), and code assembled at run time by `exec` or `%run`.

*Readings made while writing the code (recorded 2026-12-31, before F14 was scored):*
- **The detectors.** A notebook goes through the same five K1 detectors as a `.py` file (framework constructors, raw and bound tool loops, indirect loops, agent-CLI launches in code), factored into one helper in `scan.py` so both paths share it.
- **Line mapping.** Findings are detected on the joined module, then their `line_start` and `line_end` are mapped to the notebook's lines before the span digest is taken from the notebook's own bytes. The `anchor` text is the Python line, not the JSON line.
- **Positions.** The notebook is first parsed by `load_json` (size, depth, duplicate keys, no NaN); a second small reader over the same, now valid, text records the line each JSON string starts on.
- **A `source` item that is not text** (not nbformat) leaves its cell out. A notebook whose top level is not a JSON object is not read and not recorded as skipped.

## Why the rule is not fitted to the repositories that motivated it

- It reads no repository's file by name. It applies nbformat as documented and IPython's own syntax, and hands the cells to the existing detectors unchanged. No framework list is touched.
- The fixtures use three frameworks that the motivating notebooks do not (smolagents, pydantic-ai, and LangGraph in the negative), the single-string `source` form, and top-level `await`; the motivating notebook uses none of these.
- **Single-repo evidence (ADR-0040 O5):** all fifteen dev-2 misses come from one repository (A2A_ADK_MCP). F14's dev-2 gain is marked unproven until draw #2; it is not transfer evidence.

## Predicted gain (upper bound, written before any code; not changed after scoring)

| Label | Predicted |
|---|---|
| A2A_ADK_MCP L0011 to L0025 (dev-2) | found by F14, at the line of each `Agent(` source string |
| dev `python` L0019 (`explore.ipynb`) | found by F14 |

| | dev-2 | dev3 |
|---|---|---|
| F14 | **+15** (to at most 128/146 = 0.8767, from today's 113) | **+0** (stays at 11/19 = 0.5789) |

- **The one-repository effect (operator, 2026-12-31).** All fifteen predicted dev-2 gains are in one repository, Roji-val/A2A_ADK_MCP (7/22 found today). dev-2 is therefore reported two ways:
  - **pooled recall**, every positive counted once: from 113/146 = 0.7740 to at most 128/146 = 0.8767;
  - **the per-repository average** (ADR-0014 O7), the mean of recall over the 18 dev-2 repositories that have positives: from 0.6796 to at most 0.7175, because A2A_ADK_MCP's recall can rise from 7/22 to 22/22 and it is one repository of 18.
  - The pooled gain, whatever it turns out to be, comes from one repository. The delta line's summary and the result table below say so.

- ADR-0040's bound was dev-2 +15 and dev3 +0. F14 leaves none of the fifteen out.
- **dev:** L0019 and the two fixture positives below (L0046, L0047), at most +3. The four fixture negatives stay negative.
- **Main risk to precision:** code that only shows an agent (D2 documentation). A Markdown cell's fenced code block and a cell's printed output are never read. A notebook's other code, such as a `Runner` call or a tool function, is read as a `.py` file's would be, so any false positive there is one the `.py` path would also make.

## Fixtures (labelled before any F14 code runs)

These are in `bench/dev/python/`, committed in `f0c2238` (L0046 to L0050, relabel line R14) and `d17c383` (L0051, relabel line R15) after the operator's "go".

- **Positives:**
  - `notebooks/weather_tools.ipynb` L0046: a smolagents `CodeAgent(` in its own cell, imported two cells earlier. The first code cell holds `%pip install` and `!nvidia-smi`.
  - `notebooks/support_bot.ipynb` L0047: a pydantic-ai `Agent(` in a cell whose `source` is one JSON string, with a `@support.tool_plain` tool and a top-level `await`. An earlier cell is `Agent?` (IPython help), which is not Python.
- **Negatives that must stay negative:**
  - `notebooks/overview.ipynb` L0048: the import and `create_react_agent(` shown in a Markdown cell's fenced `python` block.
  - `notebooks/overview.ipynb` L0049: the same two lines in a code cell's printed `stream` output. The cell's own source is a `print` call.
  - `tests/notebooks/agent_smoke.ipynb` L0050: a pydantic-ai agent with `TestModel`, under a test path.
  - `notebooks/run_stats_r.ipynb` L0051 (operator addition, 2026-12-31; its own label commit and relabel line R15): a notebook whose `kernelspec.language` and `language_info.name` are R. One code cell holds a smolagents import and a `CodeAgent(` construction, Python text that the R kernel parses as R and fails on (the saved output is the R parse error), so it never runs. Read as Python, it would look like an agent.
- In code, each negative is a test asserting no finding, with a break that makes it fail: reading Markdown cells, reading outputs, dropping the test-path check, and dropping the language check (which must make the R-kernel test fail).
- Unit tests, also with breaks, cover: a notebook of another language; a notebook with no language; a cell magic; a line magic and a shell escape; a cell that does not parse, with a later cell still found; an import in an earlier cell; single-string and list sources, each at the right line; a notebook deeper than the JSON nesting limit; invalid JSON, recorded as unparseable.

## Result (2026-12-31, scored on committed code `5ea5519`, scoring runs 45 and 46)

| | Predicted (upper bound) | Actual |
|---|---|---|
| dev-2, pooled recall | +15 (to at most 128/146 = 0.8767) | +15 (113 to 128/146 = 0.8767): A2A_ADK_MCP L0011 to L0025 |
| dev-2, per-repository average (18 repositories) | 0.6796 to at most 0.7175 | 0.6796 to 0.7175 (+0.0379) |
| dev3 | +0 | +0 (stays at 11/19 = 0.5789) |
| dev | L0019, L0046, L0047 | +3 (70 to 73 of 78); no new false positive; L0048 to L0051 stay negative |

- **The whole pooled dev-2 gain comes from one repository.** Roji-val/A2A_ADK_MCP went from 7/22 to 22/22; no other dev-2 repository changed. Pooled recall rises by 0.1027, but the per-repository average, where that repository counts once among 18, rises by 0.0379. Neither is transfer evidence; transfer is judged on draw #2.
- No stratum on any dev set lost F1, so the 0.02 rule is met.
- Runs 43 and 44 are the same scoring on the same commit, made by running the delta command once without `--append` before appending; their totals equal runs 45 and 46.

## Options considered

- **(a) Read Python-kernel code cells, joined into one module, with IPython lines blanked and non-parsing cells left out. Adopted.**
- (b) Parse each cell as its own module. Rejected: an agent built in one cell from a class imported in another, the usual notebook layout and A2A_ADK_MCP's, would not resolve against its import.
- (c) Read every string in the notebook that parses as Python. Rejected: it reads Markdown code blocks and printed output, the D2 documentation negatives.
- (d) Convert with `nbconvert` or IPython's transformer. Rejected: a new dependency that runs a converter over untrusted input, where the rule needs only nbformat's JSON and three kinds of IPython line.

## Decision

Adopt (a) (operator, 2026-12-31). F14's code follows its two label commits and relabel lines (R14, R15).

## Consequences

- `.ipynb` files become K1 inputs. A new front end turns a notebook into Python source plus a map from its lines to the file's lines; the detectors run unchanged, and each finding's lines are mapped back before its digest is taken.
- The surfaces table gains no row: notebooks are read by the existing framework signatures.
- F14 is scored on committed code, with its own delta line, under the 0.02 rule. Its dev-2 result is reported as pooled recall and as the per-repository average, with the one-repository source stated. Evidence uses `make evidence-changed PHASE=13 BASE=<commit before the fix>`.

## Sources

- ADR-0002 D2 (notebooks are code; tests; documentation), ADR-0040 (P3, O5), ADR-0014.
- The fetched dev-2 corpus at the labelled lines, and the dev-2 and dev3 corpora searched for notebooks, 2026-12-31.
- nbformat, "The Notebook file format", https://nbformat.readthedocs.io/en/latest/format_description.html, accessed 2026-12-31.
- IPython tutorial, "Magic functions" and "System shell commands", https://ipython.readthedocs.io/en/stable/interactive/tutorial.html, accessed 2026-12-31.
- Jupyter Client, "Kernel specs", https://jupyter-client.readthedocs.io/en/stable/kernels.html, accessed 2026-12-31.

## Status

Accepted 2026-12-31.

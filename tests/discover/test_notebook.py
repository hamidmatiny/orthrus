"""ADR-0047 F14: agents in Jupyter notebook code cells."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from orthrus.discover.static.scan import scan
from orthrus.errors import LimitExceeded
from tests.discover.helpers import policy

PY = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}}
IMPORT = "from pydantic_ai import Agent\n"
BUILD = 'helper = Agent("openai:gpt-4o", tools=[lookup])\n'


def code(*lines: str, outputs: list[Any] | None = None) -> dict[str, Any]:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": outputs or [],
        "source": list(lines),
    }


def markdown(*lines: str) -> dict[str, Any]:
    return {"cell_type": "markdown", "metadata": {}, "source": list(lines)}


def notebook(cells: list[dict[str, Any]], meta: dict[str, Any] | None = None) -> str:
    doc = {"cells": cells, "metadata": PY if meta is None else meta, "nbformat": 4}
    return json.dumps(doc, indent=1, sort_keys=True) + "\n"


def line_of(text: str, fragment: str) -> int:
    hits = [n for n, line in enumerate(text.split("\n"), 1) if fragment in line]
    assert len(hits) == 1, hits
    return hits[0]


def agents(root: Path, files: dict[str, str], **kw: Any) -> list[tuple[str, int, int, str]]:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    result = scan(root, policy(), **kw)
    return [
        (f.file, f.line_start, f.line_end, f.signature)
        for f in result.findings
        if f.kind == "framework_agent"
    ]


# ---------------------------------------------------------------- positives, at the right line
def test_an_agent_in_a_list_source_is_found_at_its_notebook_line(tmp_path: Path) -> None:
    text = notebook([markdown("# Demo\n"), code(IMPORT), code(BUILD, 'helper.run_sync("hi")\n')])
    at = line_of(text, "helper = Agent(")
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", at, at, "py-pydantic-ai")]


def test_a_multi_line_construction_spans_its_notebook_lines(tmp_path: Path) -> None:
    cell = code("helper = Agent(\n", '    "openai:gpt-4o",\n', "    tools=[lookup],\n", ")\n")
    text = notebook([code(IMPORT), cell])
    first, last = line_of(text, "helper = Agent("), line_of(text, '    ")\\n"')
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", first, last, "py-pydantic-ai")]


def test_a_single_string_source_is_found_at_the_line_of_its_string(tmp_path: Path) -> None:
    cell = code()
    cell["source"] = IMPORT + "\n" + BUILD + 'result = await helper.run("hi")\n'
    text = notebook([markdown("# Demo\n"), cell])
    at = line_of(text, "helper = Agent(")
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", at, at, "py-pydantic-ai")]


def test_an_import_in_an_earlier_cell_resolves_a_later_construction(tmp_path: Path) -> None:
    text = notebook([code(IMPORT), code("x = 1\n"), code(BUILD)])
    at = line_of(text, "helper = Agent(")
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", at, at, "py-pydantic-ai")]


def test_line_magics_and_shell_escapes_are_read_as_blank_lines(tmp_path: Path) -> None:
    text = notebook([code("%pip install pydantic-ai -q\n", "!ls\n", IMPORT, BUILD)])
    at = line_of(text, "helper = Agent(")
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", at, at, "py-pydantic-ai")]


def test_a_cell_that_does_not_parse_is_left_out_and_later_cells_are_read(tmp_path: Path) -> None:
    text = notebook([code(IMPORT), code("Agent?\n"), code(BUILD)])
    at = line_of(text, "helper = Agent(")
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", at, at, "py-pydantic-ai")]


def test_a_notebook_that_names_no_language_is_read_as_python(tmp_path: Path) -> None:
    text = notebook([code(IMPORT, BUILD)], meta={})
    at = line_of(text, "helper = Agent(")
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", at, at, "py-pydantic-ai")]


# ---------------------------------------------------------------- negatives
def test_code_in_a_markdown_cell_is_not_read(tmp_path: Path) -> None:
    # No fence lines: they would fail to parse as Python, a second guard this test leaves out.
    text = notebook([markdown(IMPORT, BUILD), code("x = 1\n")])
    assert agents(tmp_path, {"demo.ipynb": text}) == []


def test_code_in_a_cell_output_is_not_read(tmp_path: Path) -> None:
    out = {"name": "stdout", "output_type": "stream", "text": [IMPORT, BUILD]}
    text = notebook([code('print(open("s.txt").read())\n', outputs=[out])])
    assert agents(tmp_path, {"demo.ipynb": text}) == []


def test_a_notebook_whose_kernel_is_r_is_not_read(tmp_path: Path) -> None:
    meta = {"kernelspec": {"display_name": "R", "language": "R", "name": "ir"}}
    text = notebook([code(IMPORT, BUILD)], meta=meta)
    assert agents(tmp_path, {"stats.ipynb": text}) == []


def test_the_language_is_read_from_language_info_when_kernelspec_has_none(tmp_path: Path) -> None:
    meta = {"kernelspec": {"name": "julia-1.10"}, "language_info": {"name": "julia"}}
    text = notebook([code(IMPORT, BUILD)], meta=meta)
    assert agents(tmp_path, {"abm.ipynb": text}) == []


def test_a_cell_magic_cell_is_left_out(tmp_path: Path) -> None:
    text = notebook([code(IMPORT), code("%%writefile copy_of_agent.py\n", BUILD)])
    assert agents(tmp_path, {"demo.ipynb": text}) == []


def test_a_notebook_under_a_test_path_is_not_read(tmp_path: Path) -> None:
    text = notebook([code(IMPORT, BUILD)])
    assert agents(tmp_path, {"tests/smoke.ipynb": text}) == []


# ---------------------------------------------------------------- hostile input
def test_a_cell_whose_source_is_not_text_is_left_out(tmp_path: Path) -> None:
    odd = code()
    odd["source"] = [42]
    text = notebook([code(IMPORT), odd, code(BUILD)])
    at = line_of(text, "helper = Agent(")
    assert agents(tmp_path, {"demo.ipynb": text}) == [("demo.ipynb", at, at, "py-pydantic-ai")]


def test_a_notebook_that_is_not_a_json_object_is_not_read(tmp_path: Path) -> None:
    (tmp_path / "list.ipynb").write_text('["from pydantic_ai import Agent"]\n')
    result = scan(tmp_path, policy())
    assert result.findings == [] and result.skipped == []


def test_a_notebook_deeper_than_the_json_limit_stops_the_scan(tmp_path: Path) -> None:
    (tmp_path / "deep.ipynb").write_text('{"cells": [], "metadata": ' + "[" * 80 + "]" * 80 + "}")
    with pytest.raises(LimitExceeded):
        scan(tmp_path, policy())


def test_invalid_json_is_recorded_as_unparseable(tmp_path: Path) -> None:
    (tmp_path / "broken.ipynb").write_text('{"cells": [\n')
    result = scan(tmp_path, policy())
    assert ("broken.ipynb", "unparseable: ParseError") in result.skipped

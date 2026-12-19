# Test evidence: phase 12, image check

`scripts/check_image.py` checks a built image (ADR-0036 O3). It needs Docker, so it is not a pytest
test and does not run under `make evidence` (ADR-0036, Context). Its checks were shown failing
under the named breaks below, run on 2026-12-19.

Each break was applied in a fresh copy of the build context (`Dockerfile`, `.dockerignore`,
`pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, `src`, `policy`, `schemas`) in a scratch
folder, never in the working tree. The copy was built as `orthrus:break-<id>`, and
`uv run python scripts/check_image.py orthrus:break-<id>` was run from the repository root.

| Break | What was broken | Result | Failing checks |
|---|---|---|---|
| IB1 | the image runs as root (`USER` line removed) | `image: 4/5 checks passed`, exit 1 | `FAIL C1 non-root numeric user: User=''` |
| IB2 | the entry point is an absolute path, not `orthrus` | `image: 4/5 checks passed`, exit 1 | `FAIL C2 entry point: Entrypoint=['/opt/orthrus/.venv/bin/orthrus']` |
| IB3 | the image user cannot read the virtual environment (`chmod -R go-rwx /opt/orthrus` before `USER`) | `image: 2/5 checks passed`, exit 1 | `FAIL C3 --version`, `FAIL C4 read-only scan writes the reports: exit 127, files []`, `FAIL C5 byte-identical to a host scan` |
| IB4 | the image's policy differs from the checkout's (the OpenAI Agents SDK signature imports a module nothing imports) | `image: 4/5 checks passed`, exit 1 | `FAIL C5 byte-identical to a host scan: differ: ['inventory.json', 'orthrus.sarif', 'report.html', 'report.md']` |

A first form of IB4 added a signature that matches nothing in `bench/dev`. It left the output
unchanged, and the check passed: it was a weak break, not a missed one. The form above removes a
signature that `bench/dev` uses.

The unbroken image, `orthrus:dev` built from the working tree, gives `image: 5/5 checks passed`.

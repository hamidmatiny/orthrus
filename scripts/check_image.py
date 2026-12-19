#!/usr/bin/env python3
"""Check a built ORTHRUS image (ADR-0036 O3).

Usage: ``uv run python scripts/check_image.py <image>``

Reads the image configuration with ``docker image inspect``, then runs the image with a
read-only root, no network, no capabilities and no privilege escalation, and checks:

- C1 the configured user is numeric and not root;
- C2 the entry point is ``["orthrus"]``;
- C3 ``--version`` prints this checkout's version;
- C4 a scan of ``bench/dev`` mounted read-only writes JSON, SARIF, HTML and Markdown to a mounted
  output directory, as the configured user;
- C5 those four files are byte-identical to the same scan run on the host with ``uv``.

Prints one line per check and a final ``image: <passed>/<total> checks passed``; exits 1 if any
check fails. Docker is required; no image is pulled or pushed.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-01"
FORMATS = "json,sarif,html,md"
OUTPUTS = ("inventory.json", "orthrus.sarif", "report.html", "report.md")
HARDENING = [
    "--rm",
    "--read-only",
    "--network",
    "none",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
]


def docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=False)


def digests(folder: Path) -> dict[str, str]:
    return {
        name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
        for name in OUTPUTS
        if (folder / name).is_file()
    }


def check_config(config: dict[str, object]) -> list[tuple[str, bool, str]]:
    user = str(config.get("User") or "")
    uid = user.split(":", 1)[0]
    return [
        ("C1 non-root numeric user", uid.isdigit() and uid != "0", f"User={user!r}"),
        (
            "C2 entry point",
            config.get("Entrypoint") == ["orthrus"],
            f"Entrypoint={config.get('Entrypoint')!r}",
        ),
    ]


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    image = argv[0]
    inspected = docker("image", "inspect", image)
    if inspected.returncode != 0:
        print(inspected.stderr.strip(), file=sys.stderr)
        return 2
    results = check_config(json.loads(inspected.stdout)[0]["Config"])

    version = tomllib.loads((REPO / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    proc = docker("run", *HARDENING, image, "--version")
    first = proc.stdout.splitlines()[0] if proc.stdout else proc.stderr.strip()
    results.append(("C3 --version", proc.returncode == 0 and first == f"orthrus {version}", first))

    with tempfile.TemporaryDirectory() as tmp:
        out, host = Path(tmp) / "out", Path(tmp) / "host"
        out.mkdir()
        host.mkdir()
        out.chmod(0o777)  # the image's user is not the caller's; nothing else is writable
        scan = ["scan", "/work", "--out", "/out", "--as-of", AS_OF, "--format", FORMATS]
        mounts = ["-v", f"{REPO / 'bench' / 'dev'}:/work:ro", "-v", f"{out}:/out"]
        proc = docker("run", *HARDENING, *mounts, image, *scan)
        got = digests(out)
        results.append(
            (
                "C4 read-only scan writes the reports",
                proc.returncode == 0 and sorted(got) == sorted(OUTPUTS),
                f"exit {proc.returncode}, files {sorted(got)} {proc.stderr.strip()[-200:]}",
            )
        )
        host_scan = subprocess.run(
            ["uv", "run", "--locked", "orthrus", "scan", str(REPO / "bench" / "dev"),
             "--out", str(host), "--as-of", AS_OF, "--format", FORMATS],
            cwd=REPO, capture_output=True, text=True, check=False,
        )  # fmt: skip
        want = digests(host)
        differ = sorted(n for n in OUTPUTS if got.get(n) != want.get(n))
        results.append(
            (
                "C5 byte-identical to a host scan",
                host_scan.returncode == 0 and len(want) == len(OUTPUTS) and not differ,
                f"differ: {differ}",
            )
        )

    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'} {name}" + ("" if ok else f": {detail}"))
    passed = sum(ok for _, ok, _ in results)
    print(f"image: {passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

# ADR-0036: Packaging: container image, GitHub Action, release workflow and SBOM

## Context

Phase 12 (BUILD_PROMPT §10 Phase 12, §0.9, §12) packages ORTHRUS:

- **P12-A1** a Dockerfile: pinned-digest base, non-root, compatible with `--read-only`, no network needed at runtime; a multi-arch build (`linux/amd64`, `linux/arm64`) verified locally with `docker buildx`.
- **P12-A2** an `action.yml` that runs `orthrus scan`, uploads SARIF to code scanning and uploads the HTML and Markdown reports as artifacts; a workflow in this repository runs the local Action against `bench/dev`.
- **P12-A3** `release.yml`, manual dispatch only: build, SBOM, `attest-build-provenance`, push to `ghcr.io`. **It does not run until the operator approves.**
- **P12-A4** `docs/bill-alignment.md` complete: every row has evidence that resolves to a passing test.
- **P12-A5** the README complete per §12, with every number filled by `make metrics`.

ADR-0001 left two choices to this phase: the container base (pinned-digest slim Python or distroless) and the SBOM tool (`cyclonedx-py` or `syft`).

**Facts checked on 2026-12-18.**

- `python:3.12-slim` is a multi-arch OCI index, digest `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`, on Debian trixie, with `PYTHON_VERSION=3.12.16`. It sets no user, so the image runs as root unless the Dockerfile changes that.
- `gcr.io/distroless/python3` ships Python 3.13 (its README). Debian 12's own `python3` is 3.11.2 (packages.debian.org), below `requires-python = ">=3.12"`.
- CI runs the whole suite on Python 3.12 only (`.github/workflows/ci.yml`).
- The uv image `ghcr.io/astral-sh/uv:0.11.26` (the uv version used here) has index digest `sha256:3d868e555f8f1dbc324afa005066cd11e1053fc4743b9808ca8025283e65efa5`.
- The evidence harness (ADR-0009) counts a collected test that never fails under any break as unproven, and it has no notion of a skipped test. A pytest test that skips when Docker is absent would therefore either break `make evidence` or need a Docker daemon in every break run.

## Options considered

### O1. Container base
- **(a) `python:3.12-slim`, pinned by its multi-arch index digest. Chosen.** The image runs the same Python minor version that CI tests. A non-root user is set in the Dockerfile.
- (b) `gcr.io/distroless/python3` (Python 3.13). Smaller, and no shell or package manager, which narrows what an attacker inside the container can use. Rejected for now: the container would run a Python version CI does not test, and a virtual environment built elsewhere must match its interpreter path exactly. Revisit when CI adds a 3.13 job.
- (c) A Chainguard or Wolfi Python image. Rejected: its free tier offers moving tags only, so a pinned digest ages without security updates unless re-pinned, the same as (a) but with less familiar tooling.

### O2. Image layout
- **(a) Two stages. Chosen.**
  - **Build stage** from the same pinned base. `uv` is copied from the digest-pinned uv image, not downloaded by script. `uv sync --locked --no-dev --no-editable` installs ORTHRUS and its locked dependencies into `/opt/orthrus/.venv`. The lock file decides every runtime version.
  - **Final stage** from the same pinned base. It copies only the virtual environment and sets `USER 65532:65532`, `PYTHONDONTWRITEBYTECODE=1`, `WORKDIR /work` and `ENTRYPOINT ["orthrus"]`.
  - **Read-only root.** Nothing is written outside `--out`, which the user mounts. Bytecode is not written.
  - **No `# syntax=` line.** A syntax directive pulls a BuildKit frontend image by tag; leaving it out keeps every image the build pulls pinned by digest. The pin test checks `FROM`, `COPY --from=` and any syntax directive.
- (b) One stage with `pip install`. Rejected: build tools and caches stay in the image, and `pip` resolves versions outside the lock file.

### O3. Checking the image
- **(a) A check script, run by a CI job. Chosen.** `scripts/check_image.py` reads the built image's configuration with `docker image inspect` and runs it with `--read-only --network none --cap-drop ALL --security-opt no-new-privileges`. It checks a non-root user, the entry point, `--version`, and a scan of a mounted fixture that writes JSON, SARIF, HTML and Markdown to a mounted output directory. A new `image` job in `ci.yml` builds the image for `linux/amd64` and runs the script on every push. The multi-arch build is verified locally with `docker buildx build --platform linux/amd64,linux/arm64`. The script is shown failing under named breaks of the Dockerfile in `docs/test-evidence/phase-12.md`.
- (b) A pytest test marked to skip without Docker. Rejected: see the evidence-harness fact under Context.
- **Static tests** (`tests/meta/test_packaging.py`) check the Dockerfile, `.dockerignore`, `action.yml` and both new workflows without Docker, and run in every break like any other test.

### O4. GitHub Action
- **(a) A composite Action. Chosen.** `action.yml` installs uv with the SHA-pinned `astral-sh/setup-uv`, runs `uv run --locked --no-dev --project "$GITHUB_ACTION_PATH" orthrus scan` on the caller's path, writes `inventory.json`, `orthrus.sarif`, `report.html` and `report.md` to a directory under `$RUNNER_TEMP`, uploads the SARIF with the SHA-pinned `github/codeql-action/upload-sarif` (needs `security-events: write` in the caller) and the reports with the SHA-pinned `actions/upload-artifact`.
  - Inputs: `path`, `fail-on` (a risk band, default empty), `sarif-threshold` (default `low`), `as-of` (default empty: today), `repo` (default: the caller's repository, used in agent IDs per ADR-0010 O6), `upload-sarif` (default `true`) and `artifact-name`.
  - Inputs reach the shell only as environment variables, never interpolated into a script, so an input cannot inject shell syntax (GitHub's secure-use guidance). A static test fails on any `${{ … }}` inside a `run:` block of the Action or of a workflow in this repository.
  - The reports are uploaded even when `--fail-on` makes the scan exit 1; the Action fails afterwards with the scan's exit code.
  - On a pull request from a fork, GitHub withholds `security-events: write`, so the SARIF upload is skipped with a notice instead of failing.
  - It uses the locked environment from the Action's own checkout, so it does not depend on an image that is not yet published (P12-A3).
- (b) A Docker Action built from the Dockerfile on every run. Rejected: it rebuilds the image on each caller's runner, which is slow, and it cannot run the code-scanning upload inside the container.
- (c) A Docker Action using the ghcr.io image. Rejected for now: no image is published until the operator approves a release. It can replace (a) later.
- **The test workflow** (`.github/workflows/action-test.yml`) runs `uses: ./` on `bench/dev` for pushes to `main` and pull requests, and checks that the four output files exist and that the Action's `exit-code` output is `0`. A second run with `fail-on: low` must fail, which proves the exit code is passed through after the reports are uploaded. The test workflow passes `upload-sarif: "false"`: uploading findings about the hand-made agents in `bench/dev` would open code-scanning alerts on this repository, and ADR-0003 counts open alerts in the release gate. The SARIF file itself is validated against the SARIF schema by `tests/report/test_sarif.py`. The upload step's condition is checked by the static tests.

### O5. Release workflow (P12-A3)
- **(a) `workflow_dispatch` only, behind a protected environment. Chosen.**
  - The only trigger is `workflow_dispatch`, with an existing tag as its input. The job names `environment: release`. The repository's `release` environment has the operator as required reviewer, so a dispatched run waits for the operator's approval before any step runs (§0.9).
  - Steps: check the tag's form; check out the tag; set up QEMU and Buildx; build `linux/amd64` and `linux/arm64` and push to `ghcr.io/<owner>/orthrus:<tag>`; generate a CycloneDX SBOM of the pushed image; `actions/attest-build-provenance` for the image digest, pushed to the registry; attach the SBOM to the GitHub release of that tag.
  - Permissions: none at workflow level; at job level `contents: write` (release asset), `packages: write`, `id-token: write`, `attestations: write`.
  - Every `uses:` is pinned by full commit SHA with a version comment, and the pin test covers `release.yml` like every workflow.
- (b) A release on tag push. Rejected: §0.9 forbids publishing without a yes.

### O6. SBOM tool
- **(a) `syft`, through the SHA-pinned `anchore/sbom-action`, on the pushed image, in CycloneDX JSON. Chosen.** An image SBOM must list the base image's Debian packages as well as the Python packages in the virtual environment; `syft` reads both.
- (b) `cyclonedx-py` on the virtual environment. Rejected as the release SBOM: it lists Python packages only, so the operating-system packages a scanner would flag are missing.

### O7. Bill alignment evidence (P12-A4)
- **(a) A meta test. Chosen.** Every row of the alignment table in `docs/bill-alignment.md` names test paths in its evidence column. The test checks that each path is a test file or a directory holding test files, and that each holds at least one test function; the whole suite then shows they pass. A row whose status is "Not addressed" names no test, and no row may still say "Planned" or "pending".
- (b) Hand-checked links. Rejected: §0.2 and §0.4 ask for evidence produced by a run.

### O8. README (P12-A5)
- **(a) Fill the §12 gaps. Chosen.** A quickstart for uv, Docker and the Action; a supported-surfaces table generated by `make metrics` from `policy/surfaces/`, between its own markers, with a test that the committed table matches a fresh generation; a release-gate row in the Results table, generated from the holdout ledger and ADR-0003's formula, marked as a preview because the decision is made at Phase 13; and the Roadmap from §12. No number is typed by hand.
- (b) A hand-written surfaces table. Rejected: §0.4.

## Decision

- **O1(a):** `python:3.12-slim` by index digest.
- **O2(a):** two stages, uv from a digest-pinned image, `--locked`, non-root, read-only compatible, no syntax directive.
- **O3(a):** `scripts/check_image.py` in a CI `image` job, plus static tests; multi-arch verified locally.
- **O4(a):** a composite Action; a test workflow running it on `bench/dev` without uploading to this repository's code scanning.
- **O5(a):** `release.yml`, dispatch only, behind the `release` environment with a required reviewer.
- **O6(a):** `syft` image SBOM in CycloneDX JSON.
- **O7(a), O8(a):** a meta test for alignment evidence; README sections generated or written without numbers.

## Consequences

- **The base digest ages.** A pinned digest does not receive Debian security updates until it is re-pinned. Re-pinning is a reviewed change; `docs/release-checklist.md` lists it.
- **The build backend is not locked.** `uv.lock` pins every runtime dependency, but the `hatchling` build backend that turns ORTHRUS into a wheel during the image build is resolved from PyPI by its lower bound. It does not end up in the image.
- **Nothing is published by this phase.** The image is built locally and in CI only. Publishing waits for the operator's yes (§0.9).
- **The Action needs `security-events: write`** in the caller's workflow to upload SARIF.
- **The Action's own upload path is not exercised in this repository's CI.** A caller's first run is its first real test; the step is a single pinned upload with a fixed condition.
- **CI gets slower** by one job that builds the image, in parallel with the checks job.

## Sources

- BUILD_PROMPT §0.9, §10 Phase 12, §12; ADR-0001 (technology table), ADR-0003 (gate), ADR-0009 (evidence harness), ADR-0010 O6 (repository name in IDs), ADR-0023 (SARIF), ADR-0024 (reports).
- Docker Hub, `python:3.12-slim` image index, inspected with `docker buildx imagetools inspect` on 2026-12-18.
- Distroless Python README: https://github.com/GoogleContainerTools/distroless/blob/main/python3/README.md (accessed 2026-12-18).
- Debian package `python3` in bookworm: https://packages.debian.org/bookworm/python3 (accessed 2026-12-18).
- GitHub Docs, "Creating a composite action": https://docs.github.com/en/actions/tutorials/create-actions/create-a-composite-action (accessed 2026-12-19).
- GitHub Docs, "Using artifact attestations": https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations (accessed 2026-12-19).
- GitHub Docs, "Managing environments for deployment" (required reviewers): https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments (accessed 2026-12-19).
- GitHub Docs, "Uploading a SARIF file to GitHub": https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/integrate-with-existing-tools/upload-sarif-file (accessed 2026-12-19).
- GitHub Docs, "Secure use reference" (an intermediate environment variable for untrusted input): https://docs.github.com/en/actions/reference/security/secure-use (accessed 2026-12-19).
- `actions/attest-build-provenance` v4.2.2, `anchore/sbom-action` v0.24.4, `docker/build-push-action` v7.4.0, `docker/setup-buildx-action` v4.4.1, `docker/setup-qemu-action` v4.4.0, `docker/login-action` v4.8.0, `actions/upload-artifact` v7.0.2, `github/codeql-action` v4.39.7: release tags and commit SHAs read with `gh api` on 2026-12-18.

## Status

Accepted, 2026-12-19 (Phase 12).

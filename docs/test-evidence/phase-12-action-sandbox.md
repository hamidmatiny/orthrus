# Phase 12: the GitHub Action, end to end in a sandbox repository

The operator asked for this test on 2026-12-19, before any Marketplace listing. In this repository the Action's test workflow passes `upload-sarif: "false"` (ADR-0036, The test workflow). That means the code-scanning upload had never run until this test.

## Set-up

- **Repository:** [hamidmatiny/orthrus-action-sandbox](https://github.com/hamidmatiny/orthrus-action-sandbox). It is public and was created on 2026-12-19. Its commit is `1cb9fb547060bf470603c0e42e8685e12e7963c8`.
- **Fixtures:** `fixtures/` holds `bench/dev/python` (27 files), `bench/dev/mcp_config` (17 files) and `bench/dev/ts_js` (12 files). They were copied from this repository without `labels.yaml` or `__pycache__`. They are hand-made test agents, and the sandbox README says so.
- **Workflow:** `.github/workflows/orthrus.yml` runs on a push to `main`.
  - It sets top-level `permissions: {}`, and the job is granted `contents: read` and `security-events: write`.
  - It checks the repository out with `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` and `persist-credentials: false`.
  - It runs:

    ```yaml
    - id: orthrus
      uses: hamidmatiny/orthrus@caf80194396bde03609f403eed9b03d5f04673b4 # main after Phase 12
      with:
        path: fixtures
        as-of: "2026-12-01"
    ```

  - Every other input keeps its default: `upload-sarif: "true"`, `sarif-threshold: low`, `artifact-name: orthrus-reports`, and `repo` set to the calling repository.

## The run

The run is [actions/runs/50506460883](https://github.com/hamidmatiny/orthrus-action-sandbox/actions/runs/50506460883), triggered by the push. Its conclusion was success, and the job took 21 s.

Step outcomes, from `gh run view 50506460883 -R hamidmatiny/orthrus-action-sandbox --log`:

```
##[end-action id=orthrus.__astral-sh_setup-uv;outcome=success;conclusion=success;duration_ms=673]
##[end-action id=orthrus.scan;outcome=success;conclusion=success;duration_ms=2735]
##[end-action id=orthrus.__run;outcome=skipped;conclusion=skipped;duration_ms=0]
##[end-action id=orthrus.__github_codeql-action;outcome=success;conclusion=success;duration_ms=6671]
##[end-action id=orthrus.__actions_upload-artifact;outcome=success;conclusion=success;duration_ms=1523]
##[end-action id=orthrus.__run_2;outcome=success;conclusion=success;duration_ms=13]
exit-code=0
```

`orthrus.__run` is the fork notice. It was skipped, as it should be on a push. The upload step logged `Successfully uploaded results` and `Analysis upload status is complete.`

## SARIF reached code scanning

```
$ gh api repos/hamidmatiny/orthrus-action-sandbox/code-scanning/analyses \
    --jq '.[] | [.tool.name, .category, .commit_sha[0:7], .results_count, .rules_count, .error] | @tsv'
ORTHRUS	orthrus	1cb9fb5	36	7	

$ gh api "repos/hamidmatiny/orthrus-action-sandbox/code-scanning/alerts?per_page=100" \
    --jq 'length, ([.[].rule.id] | group_by(.) | map("\(.[0]) \(length)") | .[])'
36
framework_agent 22
mcp_server_config 14
```

The analysis is recorded under tool `ORTHRUS` and category `orthrus`, with no error. It has 36 results, matching the 36 results in the uploaded `orthrus.sarif`, and code scanning opened 36 alerts.

## The artifact was uploaded

```
$ gh api repos/hamidmatiny/orthrus-action-sandbox/actions/runs/50506460883/artifacts \
    --jq '.artifacts[] | [.name, .size_in_bytes, .expired, .digest] | @tsv'
orthrus-reports	14347	false	sha256:a3cb63add5102014aed1e57491c3b9908fdbbfe0cb74cdd6e8684907ec870d6d
```

`gh run download 50506460883 -R hamidmatiny/orthrus-action-sandbox -n orthrus-reports` returned `inventory.json`, `orthrus.sarif`, `report.html` and `report.md`.

## The artifact matches a local scan byte for byte

I ran the same scan on the operator's Mac at `caf8019`, with the Action's own arguments:

```
uv run --locked orthrus scan <sandbox>/fixtures --out <dir> --format json,sarif,html,md \
  --sarif-threshold low --as-of 2026-12-01 --repo hamidmatiny/orthrus-action-sandbox
```

It exited 0. For each of the four files, the artifact copy and the local copy have one distinct SHA-256 between them:

```
inventory.json 1 distinct
orthrus.sarif 1 distinct
report.html 1 distinct
report.md 1 distinct
```

## Not covered by this run

- **A pull request from a fork.** In that case the upload is skipped and the notice is printed. Only the static test (`tests/meta/test_packaging.py`) checks that condition.
- **`fail-on` passing through after the uploads.** This repository's `action-test` workflow covers it, with `upload-sarif: "false"`.
- **Re-runs.** The sandbox keeps its 36 open alerts. They are expected there, and nothing in this repository's release gate reads them.

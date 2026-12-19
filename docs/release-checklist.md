# Pre-release checklist

Manual items that the operator completes before any release or tag. Automated gate conditions are in ADR-0003; this list covers what a script cannot check.

- [ ] **Bill status (operator, by hand):** open https://www.congress.gov/bill/119th-congress/house-bill/10362 in a browser and confirm the latest action. The last known action is "referred to committees, 2026-09-14" (govinfo IH text). If it has changed, or the bill has lapsed or been reintroduced, update `docs/bill-alignment.md`, the README Limitations and every "H.R. 10362 (119th), as introduced" citation before release.
- [ ] **Pending verification:** no policy entry under `policy/` refers to a host, path, version or API that ADR-0001 Appendix A still marks PENDING VERIFICATION.
- [ ] **Base images (ADR-0036):** re-read the digests of `python:3.12-slim` and `ghcr.io/astral-sh/uv` with `docker buildx imagetools inspect`. If the base has moved, re-pin it in the `Dockerfile` in a reviewed commit and let CI rebuild and check the image before the release.
- [ ] **Release environment (ADR-0036 O5):** `gh api repos/hamidmatiny/orthrus/environments/release --jq '.protection_rules'` still lists the operator as required reviewer before `release.yml` is dispatched. Dispatching it publishes an image to ghcr.io, which needs the operator's yes (§0.9).

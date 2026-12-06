# Pre-release checklist

Manual items that the operator completes before any release or tag. Automated gate conditions are in ADR-0003; this list covers what a script cannot check.

- [ ] **Bill status (operator, by hand):** open https://www.congress.gov/bill/119th-congress/house-bill/10362 in a browser and confirm the latest action. The last known action is "referred to committees, 2026-09-14" (govinfo IH text). If it has changed, or the bill has lapsed or been reintroduced, update `docs/bill-alignment.md`, the README Limitations and every "H.R. 10362 (119th), as introduced" citation before release.
- [ ] **Pending verification:** no policy entry under `policy/` refers to a host, path, version or API that ADR-0001 Appendix A still marks PENDING VERIFICATION.

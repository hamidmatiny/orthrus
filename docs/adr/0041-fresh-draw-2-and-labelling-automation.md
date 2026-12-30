# ADR-0041: Fresh draw #2, and an option to automate labelling (draft)

## Context

- Draw #1 was withdrawn before any scoring and is dev set dev3 (ADR-0039). The ADR-0003 A2 fresh-set conditions therefore need a second draw, after the recall round (ADR-0040).
- **Draw #1's yield:** 17 positives in 8 of its first 15 repositories, after the architect's review (ADR-0037 O7). At that yield, A2's stop rule (at least 60 positives in at least 20 repositories) needs roughly 50 repositories, within A2's cap of 80.
- **Labelling was the bottleneck:**
  - The labeller (Grok, in chat) was rate-limited, and five of its chats were deleted.
  - Each answer was copied by hand.
  - Three answers failed the check on a prompt gap.
- **The operator asked for a draft only (2026-12-30).** Nothing here is decided.

## Options considered

### O1. Draw #2 procedure
- **(a) The A2 procedure again, with a new salt, a capture after the recall round, and a new freeze. Recommended.** In order:
  1. The recall round ends (ADR-0040): its last fix line is in the ledger.
  2. The commit that records this ADR's decisions is tagged `detector-frozen-draw2`, and `FREEZE_TAG` in `bench/freeze.py` names that tag. The guard then applies again as soon as `bench/fresh/` exists.
  3. **New salt:** `orthrus-adr-0041-fresh-draw-2`, committed before the capture. A salt fixed after the recall round cannot have been chosen to favour the fixed detector, because the candidates are not yet known.
  4. **Capture once**, after the freeze tag, with A2's seven topics and the O1(b) qualifiers of ADR-0037. `collect` refuses to run again.
  5. **Walk** in salted order, under the same eligibility rules. Exclude every repository already in a set, now including dev3's 15 (`OTHER_SETS`).
  6. **Kit, labels and check** as ADR-0037 O5 and O7. `bench(labels): fresh …` commits come after the operator's "go" and **before any scan**.
  7. **Score once,** totals only, under a new unseal id.
- **Effect on the gate:** A2 names a salt and one capture. Draw #2 needs **Amendment A3** to ADR-0003, which adds no condition and changes none. A3 would only say:
  - draw #1 was withdrawn unscored;
  - A2's conditions apply to draw #2 with the new salt;
  - the A2 salt and capture record draw #1.
  - **For the operator.**
- (b) Continue draw #1's walk past its first 15 repositories. Rejected: the list was captured before the recall round, and its first repositories are now seen. Draw #2's value is that nothing in it has been seen.

### O2. Labelling automation (an option, for the operator)
- **(a) A script under `bench/` that sends each kit folder to a free-tier, non-Claude model API and runs the checker. Recommended if the operator accepts the vendor terms below.**
  - **Where:** `bench/label_bot.py`, never `src/`. It is benchmark tooling, outside the product and its deny-by-default network rule (§0.10).
  - **What it sends, per folder:** `prompt.md`, plus every text file of the pinned tree with line numbers (`<n>: <line>`), read from the verified cache. That is the tree the anchor check uses.
  - **What it saves:** the model's reply as `answer.md`. Then it runs `scripts/fresh_kit.py check` and writes `check.txt` and `status.md`.
  - **Retry:** if the check fails, it may send the fix message once, in the same conversation, and save the reply as the new `answer.md`. The first reply is kept as `answer-1.md`.
  - **Network:** nothing is sent without `--send`. A dry run prints the request size, the estimated tokens and the folder list.
  - **The API key:** read only from an environment variable (`GEMINI_API_KEY`). It is never written to disk, in a log, in `answer.md` or in the repository. A test fails if any tracked file contains a string shaped like a Google API key.
  - **Pacing:**
    - one request at a time;
    - on HTTP 429 the script waits for the server's `RetryInfo` delay, and otherwise stops;
    - it stops for the day when the daily quota is reached;
    - it records each request's time and size in `bench_label_bot.log`, under `~/.cache/orthrus/` (never in the repository).
  - **Independence:**
    - The labeller must not be Claude, the model family that builds the detector (ADR-0026 O1).
    - One labeller labels the whole draw. If the vendor changes mid-draw, the operator decides whether to restart.
  - **No detector runs on the trees.** The script only reads files, sends them, saves replies and runs the mechanical check, as ADR-0037 O5 allows.
- (b) Keep labelling by hand in a chat. Free and already working, but slow, and exposed to chat deletion and rate limits.
- (c) A paid API. Out of scope for this draft: the operator asked for free tiers.

### O3. Which free tier (vendor documentation, read 2026-12-30)
- **(a) Google Gemini API, free tier, model `gemini-3.8-flash`. Recommended, with the terms below.**
  - **Context:** 1,048,576 input tokens and 65,536 output tokens. That fits every repository the walk accepts, since the walk already skips repositories with too many files. The script refuses a request over the limit and leaves that folder for hand labelling.
  - **Price:** its free-tier input and output are "Free of charge".
  - **Rate limits:**
    - Google's documentation does not publish free-tier RPM, TPM or RPD for text models. It says limits "can be viewed in Google AI Studio".
    - "Rate limits are applied per project, not per API key."
    - "Requests per day (RPD) quotas reset at midnight Pacific time."
    - "Specified rate limits are not guaranteed and actual capacity may vary."
    - The script therefore paces by the server's replies, not by fixed numbers.
  - **Terms of unpaid services**, Gemini API Additional Terms, effective 23 March 2026:
    - Google "uses the content you submit to the Services and any generated responses to provide, improve, and develop Google products and services and machine learning technologies".
    - "human reviewers may read, annotate, and process your API input and output".
    - "Do not submit sensitive, confidential, or personal information to the Unpaid Services."
    - "You may use only Paid Services when making API Clients available to users in the European Economic Area, Switzerland, or the United Kingdom."
    - "You must be 18 years of age or older to use the APIs."
  - **What that means here:** everything sent is public, permissively licensed source at a pinned commit, plus this repository's own public prompt. No secret or personal data is sent. A repository's files can still contain committed secrets or personal data (an author's name and email, a leaked key). The script cannot filter them: running ORTHRUS's secret patterns on the trees before labelling would be a scan. So the operator should accept that residual risk before choosing this.
- (b) Groq, free plan. Rejected:
  - the only published table is the "base limits for the Developer plan";
  - in it, the large text models allow 8K tokens a minute, too small to send a repository in one request;
  - the "Free Plan Limits" figures were not in the fetched page.
  - (Groq's Services Agreement says Groq "is not permitted to use Inputs or Outputs for training", which is better for data use.)
- (c) Mistral, free mode. Rejected: its documentation says free mode includes "no API usage". Model requests fail with HTTP 402.
- (d) xAI (Grok, the draw #1 labeller) through its API. No free tier is documented on its models page, and its rate-limit page returned 404. For the operator: paid use would keep the same labeller as draw #1.

## Decision

None yet: a draft for the operator. Recommended: O1(a), with Amendment A3. O2(a) and O3(a) only if the operator accepts the Gemini unpaid-services terms; otherwise O2(b).

## Consequences

- Under O1(a), draw #2 cannot start until the recall round ends and the new freeze tag exists.
- Under O2(a):
  - Labelling no longer needs copy and paste, and the check runs at once.
  - The model sees only the repository and the prompt, with no human in the loop. The operator's 20-label sample review (§0.11) is therefore the main independent check, and should stay.
  - A vendor change to free-tier limits or terms can stop the script part-way. The draw then continues by hand (O2(b)).

## Sources

- Google, "Rate limits", Gemini API: https://ai.google.dev/gemini-api/docs/rate-limits (redirects to aistudio.google.com/docs/rate-limits), accessed 2026-12-30.
- Google, "Gemini API Additional Terms of Service": https://ai.google.dev/gemini-api/terms (effective 23 March 2026), accessed 2026-12-30.
- Google, model page "Gemini 3.8 Flash": https://aistudio.google.com/docs/models/gemini-3.8-flash (token limits, free-tier pricing), accessed 2026-12-30.
- Google, "Billing": https://aistudio.google.com/docs/billing ("New accounts begin on the Free Tier"), accessed 2026-12-30.
- Groq, "Rate Limits": https://console.groq.com/docs/rate-limits, accessed 2026-12-30.
- Groq, "Services Agreement": https://console.groq.com/docs/legal/services-agreement (last modified 22 June 2026, section 4.2), accessed 2026-12-30.
- Mistral, "Usage and rate limits": https://docs.mistral.ai/admin/user-management-finops/tier, and "Error glossary": https://docs.mistral.ai/resources/error-glossary, accessed 2026-12-30.
- xAI, "Models": https://docs.x.ai/docs/models (redirects to docs.grok.com), accessed 2026-12-30.
- ADR-0003 A2; ADR-0026 O1; ADR-0037 O1, O5 to O7; ADR-0039; ADR-0040.

## Status

Proposed 2026-12-30 (draft; the operator decides).

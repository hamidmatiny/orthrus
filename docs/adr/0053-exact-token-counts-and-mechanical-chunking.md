# ADR-0053: Exact token counts, and mechanical chunking of kit folders over the input limit

## Context

- **The draw #2 dry run** (ADR-0041 O3(a), 2027-01-02) refused 8 of the first 15 kit folders because they are over the 1,048,576-token input limit of `gemini-3.8-flash` (ADR-0041 O4(a)). The refusal used an estimate: characters divided by four.
- **Lockfiles and large files do not explain the size.** Most of each over-limit folder is ordinary files, so leaving out lockfiles would bring none of the 8 under the limit (measured 2027-01-02, totals per folder only).
- **The operator's decisions (2027-01-02):**
  - (a) Count tokens exactly with Gemini's `countTokens`. It sends the same body as `--send`, so it needs the key and the same consent, and the operator runs it.
  - (b) Folders still over the limit are split mechanically by directory, and each piece is labelled on its own. The split uses nothing from ORTHRUS's detection rules. A loop that crosses pieces is labelled uncertain, never guessed.
  - (c) Anything that still cannot be sent is labelled by hand (ADR-0041 O4).

## Options considered

### Counting
- **(a) `--count-tokens`: post each body that `--send` would send to `models/gemini-3.8-flash:countTokens`, and record the count. Chosen (operator).** The count comes from the model's own tokenizer, so a folder is chunked only when it really is over the limit.
- **(b) Keep the estimate.** Rejected: it can refuse a folder that fits, or pass one that does not.

### Splitting
- **(a) By directory: top level first, then subdirectories where needed, with consecutive small groups packed into one piece. Chosen (operator).** Files that live together stay together, and the split reads only paths and sizes.
- **(b) By a token budget over the sorted file list, ignoring directories.** Rejected: it cuts related files apart at arbitrary points.
- **(c) Keep only "relevant" files, found by searching for SDK or framework names.** Rejected: that is a detection rule. It would bias the labels towards what a detector sees, which is what the fresh set must not do (ADR-0003 A2, Labelling).
- **(d) Label every over-limit folder by hand.** Kept only as the fallback (c above), because hand labelling is slow and was the bottleneck of draw #1.

## Decision

- **`--count-tokens`** is a third mode, beside the dry run and `--send`, and it cannot be combined with `--send`.
  - Like `--send`, it needs `GEMINI_API_KEY`, and it is run only by the operator.
  - For every pending first request, it posts `{"contents": …}`, byte for byte the body `--send` would post, to the `countTokens` endpoint, with the key in the `x-goog-api-key` header.
  - It records `totalTokens` in the folder's `tokens.json`, keyed by the body's SHA-256, so a count never applies to a different body.
  - A folder whose count is over the limit gets its pieces counted in the same run.
  - 429 handling is the same as for `--send`. A refused body (HTTP 400 or 413) is recorded as refused, and the run goes on.
- **When a folder is chunked.** If it has a count for its current body, the count decides; otherwise the estimate does. A folder is chunked when that number is over 1,048,576. A folder that has a `pieces/` directory stays chunked.
- **The piece budget** is three quarters of the input limit, by estimate (786,432), for the whole piece request: the prompt, the piece note, the full path list and the piece's files. The remaining quarter absorbs the estimate's error and the follow-up turns. Each piece's exact count is taken by `--count-tokens` before it is sent, and a piece whose count is over the limit is refused.
- **The split** (`bench/label_chunks.py`) uses only the paths and estimated sizes of the included files, in path order:
  1. A directory whose files fit the budget is one group.
  2. Otherwise, the files directly in it form one group, or several consecutive runs in path order if they do not fit together. Each subdirectory is then split the same way, in path order.
  3. Consecutive groups are packed greedily into pieces while they fit.
  4. A single file that does not fit the budget on its own means the folder cannot be chunked: it is labelled by hand (ADR-0041 O4).
- **A piece request** is the delivered prompt (ADR-0041) with a piece note, then the list of every included path in the repository, then the piece's files with numbered lines, then the list of files left out. The note says:
  - which piece this is and which groups it holds;
  - label only sites in this piece's files;
  - if deciding a site needs a file in another piece (the model client, the tools or the loop), label it `uncertain`, rule `D3`, with a note that starts "crosses pieces:" and names the other file, and never guess;
  - number labels from L0001, because they are renumbered when the pieces are merged;
  - ADR-0002's 10% cap on uncertain labels applies to the merged set, not to one piece.
- **Each piece is its own conversation**, in `pieces/pNN/` (`answer.md`, `labeller.json`, `check.txt`).
  - Its answer is checked at once with `scripts/fresh_kit.py`'s `check_answer`, the same checker as for whole folders, plus one more rule: every label's file is in the piece.
  - A failed check is never retried automatically. A follow-up goes to that piece only (`--folder NN --piece K --follow-up check|questions`), in the same conversation.
- **The merge.** When every piece has passed, the labels are concatenated in piece order and renumbered L0001, L0002, …, with nothing else changed.
  - The folder's `answer.md` gets a merged turn: each piece's full answer, with its JSON fence renamed `json-piece` so only one JSON block remains, then the merged JSON block.
  - The folder is then checked by `fresh_kit check`, as a whole folder is.
  - `pieces/plan.json` records the budget and each piece's groups and files. It is checked on every later run, so a changed tree or prompt cannot reuse old pieces.
- **The record.** The folder's `labeller.json` lists every piece request, and the label review and the stop report which repositories were chunked.

## Amendment: counting before any piece is sent (operator, 2027-01-02, recorded before the code)

- **Evidence.** The operator counted the 7 whole folders that fit (04, 05, 06, 08, 10, 11, 14) with `--count-tokens`. Every exact count is above the estimate, by a factor of 1.24 to 2.04:

| Folder | Estimate (characters / 4) | Exact (`countTokens`) | Exact / estimate |
|---|---|---|---|
| 04 | 139837 | 204783 | 1.46 |
| 05 | 509824 | 782522 | 1.53 |
| 06 | 457610 | 678751 | 1.48 |
| 08 | 45755 | 56570 | 1.24 |
| 10 | 75141 | 153427 | 2.04 |
| 11 | 533910 | 836788 | 1.57 |
| 14 | 492344 | 792646 | 1.61 |

  Code tokenizes below 4 characters per token, so a piece filled to the 786,432-token estimate could be well over the limit.
- **No whole-body count for a folder far over the limit.** A folder whose estimate is over twice the input limit is not counted whole, because no exact count could bring it under. `--count-tokens` counts its pieces directly. The 8 large folders of draw #2 are 3 to 14 times over, and counting them whole would upload about 116 MB for nothing.
- **A refused whole body.** If `countTokens` refuses a folder's whole body (HTTP 400 or 413), the refusal is recorded in `tokens.json`. The folder is then treated as over the limit whatever its estimate says, is chunked, and its pieces are counted in the same run.
- **Every piece needs an exact count before it is sent.** `--send` refuses a piece that has no exact count, or whose count leaves no room for one follow-up. The room is 73,728 tokens: the model's longest answer (65,536 output tokens) plus 8,192 for the follow-up text. So a piece must count at most 1,048,576 − 73,728 = 974,848 tokens.
- **Re-splitting.** If any piece of a folder counts over 974,848 (or its body is refused), `--count-tokens` re-splits the whole folder and counts the new pieces, with the same mechanical rule and a smaller budget. The new budget is taken from each over piece's own estimate: that estimate × 974,848 / its exact count, less 10% (half its estimate if its body was refused). The smallest of these is used, and it is always below the old budget, so an over piece can never be re-formed unchanged. (Corrected before any use, 2027-01-02: the first rule scaled the old budget, which is larger than the piece; under it the same pieces were re-formed and recounted without progress.)
  - The budget in use is recorded in the folder's `tokens.json`, and `pieces/plan.json` records it when the first piece is sent.
  - A folder is never re-split once a piece has been sent.
  - After 4 rounds without every piece fitting, the folder goes to hand labelling (ADR-0041 O4).
  - Counts are keyed by body SHA-256, so a piece that did not change is not counted again.

## Amendment: the free tier's per-minute token limit caps each request (operator, 2027-01-02, recorded before the code)

- **Evidence.** The operator's first `--send` answered 04 (204,783 exact tokens) after one 56-second RetryInfo wait. The next folder, 05 (782,522 exact tokens), got HTTP 429 twice. Its quota details named the metric `generativelanguage.googleapis.com/generate_content_free_tier_input_token_count`, `limit: 250000`, model `gemini-3.8-flash`, "Generate content input tokens per minute limit exceeded on Free Tier" (server time 2027-01-02T14:05:00Z, recorded in `label_bot.log`). A request over the per-minute limit can never succeed. ORTHRUS stays on the free tier, with no billing, ever (operator).
- **Google's published limits.** The rate-limits page gives no free-tier value for this model. It says limits "can be viewed in Google AI Studio", are "applied per project, not per API key", and that requests-per-day quotas "reset at midnight Pacific time" (accessed 2027-01-02). So label_bot takes the limit from the 429 itself.
- **Where the limit is recorded.** `bench/gemini_free_tier.json` records the per-minute input-token limit, 250,000, with the 429 above as its source.
  - When a later 429 carries quota details (the `QuotaFailure` violations' `quotaMetric`, `quotaId` and `quotaValue`, or the `limit: N` in its message), label_bot records each violated quota in `<out>/rate_limits.json`, with its metric, value and the server time.
  - A per-minute input-token value recorded there overrides the committed one.
  - A per-day quota is recorded the same way. The daily limits are known only from AI Studio or from such a 429.
- **The maximum for one request** is min(input limit, per-minute limit) − 73,728 (the follow-up room), which is 176,272 exact tokens today. It applies to whole folders and to pieces alike.
  - A whole folder now also needs an exact count under the maximum before it is sent.
  - The whole-body count is skipped when the estimate is over 2 × this maximum, not 2 × the input limit.
  - Folders 05, 06, 11 and 14 are now chunked. Folder 10 (153,427 exact tokens) still fits whole.
- **The first piece budget** is 9/20 of the maximum (79,322 estimated tokens), not three quarters of the input limit. The estimate undercounted by up to 2.04× (the table above), so 9/20 keeps a piece of that ratio under the maximum. A piece still over after counting is re-split as before.
- **Pacing.** label_bot never sends more than the per-minute limit in any 60 seconds. Before each generateContent request it waits until the window has room. It does not rely on a 429.
  - Bench code reads no local clock (ADR-0007 O11), so each request's age is a lower bound. That bound is (the latest server `Date` seen, plus the seconds label_bot has slept since then) minus (the request's own `Date` + 1 second, because `Date` is truncated to the second). Elapsed time is never overestimated, so the wait is never too short.
  - The window is kept in `<out>/sent.json`, so a later run continues it. A request whose reply never came (Ctrl-C, a network error) counts as sent at the latest known time.
  - A first request weighs its exact count. A follow-up weighs the first request's exact count plus 73,728, capped at the per-minute limit.
  - `countTokens` calls are not paced. Their quota is not the generate-content metric the 429 named, and the operator's 7 counts (3,505,487 tokens, with server times from 02:45:09Z to 02:45:20Z) drew no 429.
- **Progress.** Before each generateContent request label_bot prints "`<label>`: waiting for the reply, up to 10 min" (the HTTP timeout is 600 seconds), and "pacing: waiting N s" before any pacing wait.
- **Ctrl-C.**
  - Every file label_bot writes is written whole: to a temporary file, then renamed.
  - A reply's files (`answer.md`, `labeller.json`, the window, the check) are saved as one step, during which Ctrl-C is deferred until the step ends.
  - On Ctrl-C label_bot prints no traceback. It lists what this run saved ("nothing was saved" if nothing), and exits with status 130.
- **HTTP 503** ("high demand", seen on 10) is unchanged: the run stops, nothing is saved, and the folder is sent again later.
- **Folders already answered whole stay whole** (added 2027-01-02, before the code). A folder whose `answer.md` came from a whole-folder request (04, 08) is never re-planned as pieces, even though 04's count is now over the maximum.
- **Follow-ups over the per-minute limit are refused.** A follow-up weighs the first request's exact count plus the characters / 4 of the turns it adds. If that is over the per-minute limit it is refused, because it could never be sent. It goes to hand labelling (ADR-0041 O4). A folder 04 follow-up, for example, would carry 204,783 tokens before its added turns.

## Consequences

- A chunked repository costs one request per piece, so it uses more of the free tier's daily quota.
- Agents whose parts sit in different pieces become uncertain labels. The merged set's uncertain share is reported by `bench/label_stats.py` against ADR-0002's 10% cap. If chunking pushes it over the cap, the labelling-rules ADR is revised before any scoring, as ADR-0002 D3 requires.
- A piece sees every path but not the other pieces' contents, so a chunked repository's labels may miss cross-piece context. Which repositories were chunked is recorded, and their labels go through the same review as the others.
- The split is mechanical and independent of content: files of the same sizes at the same paths give the same pieces whatever they contain. A test checks this.

## Sources

- ADR-0002 D1–D3 (the rules, uncertain labels and their cap), ADR-0003 A2 (labelling before any scan), ADR-0037 O5 (the labelling tool never runs ORTHRUS), ADR-0041 O3(a), O4(a) (the bot, the limit, hand labelling).
- Gemini API, `models.countTokens` (https://ai.google.dev/api/tokens, accessed 2027-01-02).
- Gemini API, "Rate limits" (https://ai.google.dev/gemini-api/docs/rate-limits, which redirects to https://aistudio.google.com/docs/rate-limits, accessed 2027-01-02).
- The HTTP 429 quota details of 2027-01-02T14:05:00Z (server time), recorded in `~/.cache/orthrus/label_bot.log` and quoted in `bench/gemini_free_tier.json`.

## Status

Accepted 2027-01-02 (operator): counting (a), splitting (a), fallback to hand labelling.

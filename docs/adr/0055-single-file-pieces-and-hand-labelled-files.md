# ADR-0055: Single-file pieces, and hand labelling only the files that fit no request

## Context

ADR-0053 splits a folder that is over the per-request maximum into pieces of at most a budget of estimated tokens. Since the amendment of 2027-01-02, that maximum is 176,272 exact tokens, and the first budget is 9/20 of it. A file whose block is over the room a piece leaves for files makes the whole folder impossible to chunk, and the whole folder goes to hand labelling (ADR-0041 O4). At the stop of 2027-01-02 this held for 7 of draw #2's 15 folders (01, 02, 03, 07, 11, 12, 13).

ADR-0054 (b) takes documentation, data, lockfiles and bundles out of the requests, but leaves code and data files that are still too large. On 2027-01-02 the operator chose ADR-0054 (b) together with single-file pieces (option (b) below), with hand labelling only for the files that still do not fit.

## Options considered

- **(a) Hand-label every folder that has one oversize file** (ADR-0041 O4, the rule until now). It is the most hand work, and a single large file sends a whole repository to hand labelling.
- **(b) Let a piece that is a single file use the whole per-request maximum, and hand-label only the files that fit in no request.** The budget is an estimate kept low so that a piece of many files stays under the maximum. One file alone can be given the exact maximum, because it is counted exactly before it is sent like every piece.
- **(c) Split an oversize file by line ranges.** Rejected: one agent's model client, tools and loop often sit in one file, and a labeller who sees half a file would mark them uncertain or miss them.

## Decision

**(b)**, decided by the operator on 2027-01-02.

- **Single-file pieces.** The split follows ADR-0053, with one change. A file whose block is over the room a piece leaves for files (the budget minus the fixed part and the note slack) no longer stops the split. It becomes a piece by itself, in its place in path order, and is never merged with another file. Its group in the piece note is the file's path, marked "(one file)".
- **A single-file piece may go up to the exact maximum**, 176,272 exact tokens (min(input limit, per-minute limit) minus the follow-up room), instead of the estimated budget. It is counted exactly with `--count-tokens` before it is sent, like every piece, and is sent only if its exact count is at most the maximum.
- **Hand files.** A file is labelled by hand, and only that file, when either of these holds:
  1. Its single-file piece is over the maximum by the estimate (the piece's fixed part, the note slack and the file's block, in characters / 4). It is not counted, because the estimate undercounted all 7 bodies counted so far (by 1.24 to 2.04 times, ADR-0053), so it could not count under the maximum.
  2. Its single-file piece counted over the maximum. This is recorded in the folder's `tokens.json` under `hand_files`, with its exact count. It is not a reason to re-split, because a smaller budget cannot make one file smaller.

  A multi-file piece that counts over the maximum is re-split as before (ADR-0053 amendment). The smaller budget may turn more files into single-file pieces.
- **The rest of the folder goes through the bot as usual.** A hand file keeps its place in the folder's piece list, numbered with the others, so the merge keeps path order. label_bot never sends a hand piece.
- **The ready prompt.** `label_bot.py --hand` writes each hand piece's request to `pieces/pNN/request.md`. It writes nothing to the network. The request is exactly the first user turn label_bot would send for that piece: the standard template, the same delivery wording, and the piece note naming the one file. The operator sends it by hand, in a chat of the operator's choice (ADR-0041 O4), and saves the reply as `pieces/pNN/answer.md`. The next `--hand` run checks it with the piece check (the fresh_kit checker plus the in-piece rule). Once every piece has passed, it merges the pieces into the folder's `answer.md` and runs `fresh_kit check`. A failed check on a hand piece is a follow-up the operator sends in the same chat, with the text of `check.txt`. Nothing edits a label.
- **The piece plan records the hand pieces.** `pieces/plan.json` lists which pieces are hand pieces, so a change after the first piece is sent is refused, as any plan change is.
- **Stale counts stay.** Counts taken for bodies that are no longer planned stay in `tokens.json` as history. They are never deleted.

## Consequences

- Fewer folders go wholly to hand labelling. A folder with one very large file costs one hand prompt instead of a whole hand-labelled repository.
- A single-file piece costs one request for one file, so a folder with several large files uses more of the daily quota.
- A hand prompt can be larger than the free tier's per-minute limit, so it cannot be sent through the API on the free tier. Which interface the operator uses for it is recorded in the hand piece's answer, not by label_bot.
- A label in a hand file that needs another piece's file is uncertain (`D3`, note "crosses pieces:"), as in every piece.

## Sources

- ADR-0041 O4 (hand labelling), ADR-0053 and its amendments of 2027-01-02 (the split, the maximum, counting before sending, the measured undercount), ADR-0054 (the file types left out).
- The operator's decision of 2027-01-02 (options 2 and 3 of that day's stop).

## Status

Accepted 2027-01-02 (operator).

# Pipeline baseline (2026-12-12)

Taken from the recorded sessions in `runs/`. Nothing was run on a box. Pipeline version: commit `9eb2006`.

Rerun with:

```
python3 replay/baseline.py runs            # free, no model calls
python3 replay/model_baseline.py all       # model calls; answers are cached in replay/cache.json
```

## Numbers

| Part | Measure | Baseline | Sessions used |
|---|---|---|---|
| Driver | Sessions that did not finish | 3 of 106 (3%) | all |
| Driver | Finished below the floor (60 min / 15 files / 800 lines) | 8 of 52 (15%) | newer |
| Driver | Finished at the 12-turn limit | 5 of 103 (5%) | all finished |
| Prompt writer | Prompts opening with "ok" | 273 of 712 (38%) | all |
| Prompt writer | Prompts breaking today's "ok" rule | 163 of 712 (23%) | all |
| Prompt writer | Prompts repeating an earlier one | 0 of 712 | all |
| Prompt writer | Prompts flagged by the claims check | 99 of 361 (27%) | newer |
| Prompt writer | Same, first prompt of a session only | 27 of 52 (52%) | newer |
| Prompt writer | Same, later prompts only | 72 of 309 (23%) | newer |
| Checker | Turns judged not done | 20 of 361 (6%) | newer |
| Checker | "Not done" verdicts a second look disagreed with | 4 of 20 (20%) | newer |
| Checker | Sessions recorded as 0 files and 0 lines | 3 of 52 | newer |
| Committer | Commit subjects breaking the format rules | 0 of 50 | newer |
| Committer | Commit subjects not matching the session | 0 of 50 | newer |

"Newer" means the 52 finished sessions that have checker data. Older sessions ran before the checker existed.

## What the numbers say

1. **Claims are the biggest problem.** About one prompt in four says or implies the user saw, tried or knew
   something the assistant never showed. The saved prompts already went through the live claims check, so this is
   what slips past it.
2. **First prompts are flagged half the time, and many of those flags are probably wrong.** A session's first
   prompt describes where the project stands ("it can already open and save one file"). The user does know that,
   from earlier sessions, but the claims check only sees the current session. This is a fault in the check, or in
   how the first prompt words it, and needs a decision before it is counted against the writer.
3. **"ok" openings are too common**: 38% of prompts, against a rule of about one in five.
4. **The checker is wrong on about one "not done" verdict in five**, each causing a needless fix request.
5. **The size measurement returned zero for three whole sessions** (minicad m4, miniterm m1 and m3). Cause not
   yet confirmed.
6. **The committer is clean.** No reason to change it.

## Limits of this baseline

- The claims and verdict numbers come from a model judging, so they carry some noise. Rerunning without the cache
  would move them by a few points.
- Replay cannot show how the assistant would react to a different prompt; the saved replies answer the old ones.
- minicode milestone 8 accounts for 12 of the flagged prompts on its own. Its roadmap asks the user to report
  bugs they met, which the claims rule forbids, so that is a roadmap problem more than a writer problem.

## Changes made on 2026-12-12 and what replay showed

| Change | File | Before | After (replay) | Kept |
|---|---|---|---|---|
| Claims check sees the notes of earlier sessions and the whole session, not only the last 3 replies | `pipeline.py` `claim_check` | 99 saved prompts flagged (27 first prompts, 72 later) | 59 flagged (11 first, 48 later); 3 of 80 clean prompts newly flagged | yes |
| Reply review reads the start of a long reply as well as its end | `checker.py` `review` | 4 of 20 "not done" verdicts wrong | all 4 fixed; 13 of 16 right ones kept; 3 of 40 "done" turns newly flagged | yes, second wording |
| Same, first wording ("a result anywhere counts") | `checker.py` `review` | as above | 4 fixed but only 11 of 16 right ones kept | no, too lenient |
| Session size is measured from the commit the chat started on | `checker.py` `measure`, `pipeline.py` | 3 sessions measured as 0 files, 0 lines | cannot be replayed; needs a live run | yes, unproven |

Prompt replay (40 saved turns from the five projects, bug rounds left out, today's writer with the new claims check):

| Measure | Saved prompts | Rewritten today |
|---|---|---|
| Flagged by the claims check | 6 | 1 |
| Open with "ok" | 18 | 0 |
| Break the "ok" rule | 10 | 0 |
| Average words | 53 | 42 |

So most of the "ok" and claims numbers in the baseline come from older versions of the prompt writer; today's writer
already does much better on the same situations. Of the 59 prompts still flagged, 22 are in the two "bug round"
milestones (minicode 8, minidraw 8), whose roadmaps tell the user to report things they tried themselves.

Old files are kept as `pipeline.bak-1212.py` and `checker.bak-1212.py`.

## Orchestrator replay (2026-12-12)

`python3 replay/orchestrator.py [--variant own-size]`: today's wrap-up / carry-on / ask-bigger decisions over 48
recorded sessions that have checker data. The box, the reply review and the agent are frozen (recorded values).

- Same decisions as recorded: 45 of 48. The 3 that differ are old "bigger" signals from an earlier turn limit.
- Wrap-up turn matches the recorded end in 46 of 48. The other 2 (miniterm 1 and 3) measured 0 files after the agent
  committed its own work; the start-commit fix of today covers that case for projects that commit between chats.
- Ended below the floor: 6. Three from the 0-files measurement, one early stop (minicad 1), two out of turns
  (minicode 8 on size, the weak minilog 2 on time).
- The hour decides almost every wrap-up: size was met no later than the hour in 44 of 48, after the first prompt
  in 36. Counting only the session's own work (own-size variant) changes no decision.
- Sessions that met the floor end a median 24 minutes past the hour. In 9 of 42 the floor was met two or more turns
  before the minimum-turns rule (4) allowed a wrap-up; those ran 26 to 117 minutes past the hour.
- "Ask for bigger work": given in 5 sessions, all in projects set to small asks, where the writer never sees it.
  4 recovered anyway; the one that needed it (weak minilog 2, 9 signals from turn 3) ended at 45 minutes.
  The signal looks only at minutes: minicode 8 ran out of turns short on size with no signal.
- Measurement holds earlier sessions' work when nothing is committed on the box between chats (minilog 2:
  31 files / 9,803 lines measured, 17 / 4,401 its own; minidraw 10: 39 / 4,776 against 20 / 1,453).

### Two fixes after the orchestrator replay (2026-12-12, backups pipeline.bak-1212b.py / checker.bak-1212b.py)

- "Ask for bigger work" now reaches the writer in small-ask projects too, and must stay inside the current
  milestone. `replay/bigger_replay.py` on the weak minilog 2 (turns 3, 5, 8, 10): with the signal dropped the writer
  asks a 37 to 51 word tweak; with it passed, a 88 to 135 word whole feature from the milestone (the query language).
  First wording let one ask jump to milestone 3; fixed and replayed.
- Size is measured against a copy of the folder taken when the chat starts (/root/.pipeline-base/<job> on the box,
  not readable by the chat user), falling back to the starting commit. Checked on delta against minilog 2:
  17 files, +4204 -197, the same as the session's own commit (was 31 files, 9,801 lines).

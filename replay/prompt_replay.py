#!/usr/bin/env python3
"""Prompt replay: write the next message again with today's prompt writer, from the saved state of old sessions,
and score old and new the same way. Everything else is frozen: no box, the saved replies stand in for the agent.

  python3 replay/prompt_replay.py [N] [tag]"""
import json, random, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import model_baseline as mb, pipeline, after
ROOT = HERE.parent
N = int(sys.argv[1]) if len(sys.argv) > 1 else 40
TAG = sys.argv[2] if len(sys.argv) > 2 else "w1"
PROJECTS = ["minipdf", "minicode", "minicad", "miniterm", "minidraw"]
BUG_ROUNDS = {("minicode", 8), ("minidraw", 8)}
pipeline.WRITER_MODEL = "claude-opus-5-5"
pipeline.log = lambda *a: None


def main():
    random.seed(11)
    pool = []
    for proj, s, turns, _ in mb.sessions():
        n = int(s[-2:])
        if proj in PROJECTS and (proj, n) not in BUG_ROUNDS:
            pool += [(proj, s, n, i, turns) for i in range(len(turns) - 1)]   # not the wrap-up message
    sample = random.sample(pool, N)

    def one(x):
        proj, s, n, i, turns = x
        cfg = json.loads((ROOT / ("roadmap-%s.json" % proj)).read_text())
        notes = after.notes_for(proj, n)
        transcript = [{"prompt": t["prompt"], "reply": t["reply"]} for t in turns[:i]]
        d = ROOT / "runs" / proj / s
        advice = (json.loads((d / ("turn-%02d.json" % i)).read_text()).get("next") or "continue") if i else "continue"
        verdict = turns[i - 1]["check"] if i else None
        key = "%s/%s/%d" % (proj, s, i + 1)

        def write():
            try:
                return {"text": pipeline.write_prompt(cfg, cfg["trajectories"][n - 1], n, notes, transcript, advice, False,
                                                      {t["prompt"] for t in transcript}, verdict)}
            except Exception as e:
                return {"text": "", "error": str(e)[:120]}
        new = after.cached("prompt-%s/%s" % (TAG, key), write)["text"]
        old = turns[i]["prompt"]
        judge = lambda tag, text: after.cached("judge-%s/%s" % (tag, key), lambda: {"why": pipeline.claim_check(text, transcript, notes, cfg.get("empty", ""))})["why"] if text else ""
        return key, old, new, judge("old", old), judge(TAG, new), pipeline.too_many_ok(old, transcript), pipeline.too_many_ok(new, transcript) if new else False
    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(one, sample))
    ok = lambda t: bool(pipeline.OK_START.match(t))
    made = [r for r in res if r[2]]
    print("prompts replayed: %d (writer gave up on %d)" % (len(made), len(res) - len(made)))
    print("%-34s %8s %8s" % ("", "saved", "new"))
    print("%-34s %8d %8d" % ("flagged by the claims check", sum(bool(r[3]) for r in made), sum(bool(r[4]) for r in made)))
    print("%-34s %8d %8d" % ('open with "ok"', sum(ok(r[1]) for r in made), sum(ok(r[2]) for r in made)))
    print("%-34s %8d %8d" % ('break the "ok" rule', sum(r[5] for r in made), sum(r[6] for r in made)))
    print("%-34s %8d %8d" % ("average words", sum(len(r[1].split()) for r in made) / len(made), sum(len(r[2].split()) for r in made) / len(made)))
    print("\nNEW PROMPTS STILL FLAGGED:")
    for r in made:
        if r[4]:
            print("  %s: %s\n     -> %s" % (r[0], r[2][:200].replace("\n", " "), r[4][:160]))


if __name__ == "__main__":
    main()

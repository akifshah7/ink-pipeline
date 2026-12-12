#!/usr/bin/env python3
"""Replay of the "ask for bigger work" signal: at each turn of a recorded session where the checker gave it, write
the next message again with today's writer, once with the signal dropped (as before) and once passed on.
Everything else is frozen: the saved prompts and replies stand in for the session.

  python3 replay/bigger_replay.py runs/minilog/weak-m2-traj-02 fleet/minilog.bak-1212.json [turns...]"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import pipeline
pipeline.WRITER_MODEL = "claude-opus-5-5"
pipeline.log = lambda *a: None

d, cfg = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())
n = int(d.name[-2:])
state = json.loads((d.parent / "state.json").read_text())
notes = state["notes"][:n - 1]
T = []
for f in sorted(d.glob("turn-[0-9][0-9].json")):
    T.append({"prompt": (d / (f.stem + ".prompt.txt")).read_text(), "reply": (d / (f.stem + ".reply.txt")).read_text(),
              "line": json.loads(f.read_text()), "check": json.loads((d / (f.stem + ".check.json")).read_text())})
want = [int(x) for x in sys.argv[3:]] or [i for i, t in enumerate(T[:-2], 1) if t["check"]["ask"] == "bigger"]


def one(i):
    transcript = [{"prompt": t["prompt"], "reply": t["reply"]} for t in T[:i]]
    sent = set(state["sent"][:10 * 0]) | {t["prompt"] for t in T[:i]}
    v = T[i - 1]["check"]
    off = dict(v, ask="next")
    advice = T[i - 1]["line"].get("next") or "continue"
    a = pipeline.write_prompt(cfg, cfg["trajectories"][n - 1], n, notes, transcript, advice, False, set(sent), off)
    b = pipeline.write_prompt(cfg, cfg["trajectories"][n - 1], n, notes, transcript, advice, False, set(sent), v)
    return i, T[i]["prompt"], a, b


with ThreadPoolExecutor(4) as ex:
    for i, rec, a, b in ex.map(one, want):
        print("\n=== after turn %d (%.0f min so far)" % (i, T[i - 1]["check"]["minutes"]))
        print("RECORDED      (%3d words): %s" % (len(rec.split()), " ".join(rec.split())))
        print("SIGNAL DROPPED(%3d words): %s" % (len(a.split()), " ".join(a.split())))
        print("SIGNAL PASSED (%3d words): %s" % (len(b.split()), " ".join(b.split())))

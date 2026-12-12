#!/usr/bin/env python3
"""Baseline from recorded runs: no box, no model calls. Reads runs/<project>/traj-NN and prints one table.

Usage: python3 replay/baseline.py [runs_dir] [--json out.json]"""
import json, re, sys, difflib
from pathlib import Path

FLOOR = {"minutes": 60, "files": 15, "lines": 800}
MAX_TURNS = 12
OK_START = re.compile(r"^\W*(ok|okay|k)\b", re.I)


def load(p):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def session(d):
    turns = []
    for tj in sorted(d.glob("turn-[0-9][0-9].json")):
        n = tj.stem
        t = load(tj) or {}
        pr, rp = d / (n + ".prompt.txt"), d / (n + ".reply.txt")
        turns.append({"t": t, "check": load(d / (n + ".check.json")),
                      "prompt": pr.read_text() if pr.exists() else "", "reply": rp.read_text() if rp.exists() else ""})
    if not turns:
        return None
    end = load(d / "end.json")
    prompts = [t["prompt"] for t in turns if t["prompt"]]
    checks = [t["check"] for t in turns if t["check"]]
    last = checks[-1] if checks else {}
    minutes = sum(float(t["t"].get("seconds") or 0) for t in turns) / 60
    oks = [bool(OK_START.match(p)) for p in prompts]
    ok_breaks = sum(1 for i, o in enumerate(oks) if o and (any(oks[max(0, i - 2):i]) or sum(oks[:i]) + 1 > max(1, (i + 1) // 5 + 1)))
    repeats = sum(1 for i, p in enumerate(prompts) for q in prompts[:i]
                  if difflib.SequenceMatcher(None, p[:600], q[:600]).ratio() > 0.7)
    lines = (last.get("added", 0) + last.get("deleted", 0)) if last else None
    return {
        "turns": len(turns), "minutes": round(minutes, 1), "files": last.get("files"), "lines": lines,
        "finished": bool(end and end.get("done")), "state": (end or {}).get("state"),
        "has_checks": bool(checks),
        "met_floor": bool(checks) and minutes >= FLOOR["minutes"] and (last.get("files") or 0) >= FLOOR["files"] and (lines or 0) >= FLOOR["lines"],
        "hit_max": len(turns) >= MAX_TURNS,
        "prompts": len(prompts), "ok_starts": sum(oks), "ok_breaks": ok_breaks, "repeats": repeats,
        "prompt_words": round(sum(len(p.split()) for p in prompts) / max(len(prompts), 1)),
        "fix_asks": sum(1 for c in checks if c.get("ask") == "fix"),
        "bigger_asks": sum(1 for c in checks if c.get("ask") == "bigger"),
        "not_done": sum(1 for c in checks if c.get("work_done") is False),
        "min_per_turn": round(minutes / len(turns), 1),
    }


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = Path(args[0] if args else "runs")
    rows = []
    for proj in sorted(p for p in root.iterdir() if p.is_dir()):
        for d in sorted(proj.rglob("traj-[0-9][0-9]")):
            s = session(d)
            if s:
                s["project"], s["session"] = proj.name, str(d.relative_to(proj))
                rows.append(s)
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(rows, indent=1))
    fin = [r for r in rows if r["finished"]]
    chk = [r for r in fin if r["has_checks"]]
    P = sum(r["prompts"] for r in rows)
    C = sum(r["turns"] for r in rows if r["has_checks"])
    pct = lambda a, b: "%d of %d (%d%%)" % (a, b, round(100 * a / b) if b else 0)
    print("recorded sessions: %d in %d projects; finished: %d; with checker data: %d" % (len(rows), len({r['project'] for r in rows}), len(fin), len(chk)))
    print("\nDRIVER")
    print("  sessions not finished (stopped or failed):", pct(len(rows) - len(fin), len(rows)))
    print("  finished below the floor (60 min / 15 files / 800 lines):", pct(sum(not r["met_floor"] for r in chk), len(chk)))
    print("  finished at the 12-turn limit:", pct(sum(r["hit_max"] for r in fin), len(fin)))
    if chk:
        print("  median minutes %.0f, turns %.0f, minutes per turn %.1f" % tuple(sorted(r[k] for r in chk)[len(chk) // 2] for k in ("minutes", "turns", "min_per_turn")))
    print("\nPROMPT WRITER")
    print("  prompts recorded:", P)
    print("  prompts opening with ok:", pct(sum(r["ok_starts"] for r in rows), P))
    print("  prompts that break today's ok rule:", pct(sum(r["ok_breaks"] for r in rows), P))
    print("  prompts repeating an earlier one in the session:", pct(sum(r["repeats"] for r in rows), P))
    print("  average prompt length: %d words" % round(sum(r["prompt_words"] * r["prompts"] for r in rows) / max(P, 1)))
    print("\nCHECKER")
    print("  turns checked:", C)
    print("  judged not done:", pct(sum(r["not_done"] for r in rows), C))
    print("  asked for a fix:", pct(sum(r["fix_asks"] for r in rows), C))
    print("  asked for bigger work:", pct(sum(r["bigger_asks"] for r in rows), C))
    print("\nPER PROJECT (finished sessions with checker data)")
    for p in sorted({r["project"] for r in chk}):
        rs = [r for r in chk if r["project"] == p]
        print("  %-22s sessions %2d  below floor %2d  at limit %2d  avg min %5.0f  avg lines %6.0f" % (
            p, len(rs), sum(not r["met_floor"] for r in rs), sum(r["hit_max"] for r in rs),
            sum(r["minutes"] for r in rs) / len(rs), sum((r["lines"] or 0) for r in rs) / len(rs)))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Orchestrator replay: the "carry on, ask bigger, wrap up or stop" decisions, replayed over recorded sessions.

Everything else is frozen: the box (the recorded size numbers stand in for it), the reply review (its recorded
verdict), the agent (its recorded turn times). Only today's decision code runs: checker.check, and the loop's rule
for which prompt is the last one (copied from pipeline.run_trajectory; keep the two in step).

A replay follows the recorded session only up to the turn where the decision differs: after that the session would
have gone another way, so a later wrap-up than the recorded one is reported as "would carry on", not simulated.

Usage: python3 replay/orchestrator.py [--variant own-size] [--json out.json]
  own-size: the size numbers count only the session's own work (what was there when the chat began is taken off)."""
import json, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import checker  # noqa: E402

HOME = Path.home()


def load(p):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return None


def config(project):
    for p in (HERE / "fleet" / (project + ".json"), HERE / ("roadmap-%s.json" % project)):
        c = load(p)
        if c and c.get("trajectories"):
            c.setdefault("max_turns", 12)
            c.setdefault("min_turns", 4)
            return c
    return None


def own_size(project, state, n):
    """Files and lines of milestone n's own commit in the local copy (None when it cannot be read)."""
    done = {d["n"]: d for d in (state or {}).get("done", [])}
    if n not in done or not done[n].get("commit"):
        return None
    repo = HOME / "Desktop" / project
    r = subprocess.run(["git", "-C", str(repo), "show", "--shortstat", "--format=", done[n]["commit"]], capture_output=True, text=True)
    m = re.search(r"(\d+) files? changed(?:, (\d+) insertions?\(\+\))?(?:, (\d+) deletions?\(-\))?", r.stdout)
    return {"files": int(m.group(1)), "lines": int(m.group(2) or 0) + int(m.group(3) or 0)} if m else None


def is_last(cfg, t, verdict):
    """The loop's rule (pipeline.run_trajectory, sized sessions): is prompt t the wrap-up?"""
    return t >= cfg["max_turns"] or bool(verdict and (verdict["must_end"] or (t > cfg["min_turns"] and verdict["may_end"])))


def replay(cfg, turns, carry):
    """Run today's decisions over the recorded turns. carry: size to take off every measurement (own-size variant)."""
    verdicts, wrap_at = [], None
    for i, t in enumerate(turns, 1):
        rec = t["check"]
        if wrap_at is None and is_last(cfg, i, verdicts[-1] if verdicts else None):
            wrap_at = i
        checker.measure = lambda *a, rec=rec: {"files": max(rec["files"] - carry["files"], 0),
                                                "added": max(rec["added"] + rec["deleted"] - carry["lines"], 0), "deleted": 0}
        checker.review = lambda *a, rec=rec: {"done": rec["work_done"], "problem": rec.get("problem") or ""}
        verdicts.append(checker.check(cfg, None, None, "", [x["t"] for x in turns[:i]], [{"prompt": "", "reply": ""}], i))
    return verdicts, wrap_at


def main():
    variant = sys.argv[sys.argv.index("--variant") + 1] if "--variant" in sys.argv else "as-recorded"
    rows = []
    for d in sorted((HERE / "runs").glob("*/*traj-[0-9][0-9]")):
        project = d.parent.name
        cfg, state = config(project), load(d.parent / "state.json")
        turns = [{"t": load(f) or {}, "check": load(d / (f.stem + ".check.json"))} for f in sorted(d.glob("turn-[0-9][0-9].json"))]
        if not cfg or not cfg.get("floor") or not turns or any(t["check"] is None for t in turns):
            continue
        n = int(d.name[-2:])
        kept = d.name.startswith("traj-")
        last = turns[-1]["check"]
        own = own_size(project, state, n) if kept else None
        # What the measurement held that the session did not make: the last measurement less the session's own commit.
        over = {"files": max(last["files"] - own["files"], 0), "lines": max(last["added"] + last["deleted"] - own["lines"], 0)} if own else None
        carry = over if (variant == "own-size" and over) else {"files": 0, "lines": 0}
        verdicts, wrap_at = replay(cfg, turns, carry)
        floor = cfg["floor"]
        mins = [v["minutes"] for v in verdicts]
        first_time = next((i for i, m in enumerate(mins, 1) if m >= floor["minutes"]), None)
        first_size = next((i for i, v in enumerate(verdicts, 1) if v["files"] >= floor["files"] and v["added"] >= floor["lines"]), None)
        first_may = next((i for i, v in enumerate(verdicts, 1) if v["may_end"]), None)
        bigger = [i for i, v in enumerate(verdicts, 1) if v["ask"] == "bigger"]
        differs = [i for i, (v, t) in enumerate(zip(verdicts, turns), 1)
                   if (v["may_end"], v["must_end"], v["ask"]) != (t["check"]["may_end"], t["check"]["must_end"], t["check"]["ask"])]
        rows.append({
            "session": "%s %s" % (project, d.name), "kept": kept, "turns": len(turns), "minutes": mins[-1],
            "below_floor": bool(verdicts[-1]["short"]), "short": verdicts[-1]["short"], "at_limit": len(turns) >= cfg["max_turns"],
            "wrap_replayed": wrap_at, "ended": len(turns), "first_time": first_time, "first_size": first_size, "first_may": first_may,
            "bigger": bigger, "ask_small": cfg.get("ask") == "small", "differs": differs,
            "not_done": [i for i, v in enumerate(verdicts, 1) if not v["work_done"]],
            "over": over, "own": own, "measured": {"files": last["files"], "lines": last["added"] + last["deleted"]},
            "past_floor_min": round(mins[-1] - floor["minutes"], 1),
        })

    N = len(rows)
    print("orchestrator replay, variant: %s, %d recorded sessions with checker data\n" % (variant, N))

    same = [r for r in rows if not r["differs"]]
    print("1. Same decisions as recorded: %d of %d sessions" % (len(same), N))
    for r in rows:
        if r["differs"]:
            print("   differs  %-28s at turns %s" % (r["session"], r["differs"]))

    # The wrap-up turn: the session ends on it, or one later when the wrap-up had to be asked again.
    early = [r for r in rows if r["wrap_replayed"] and r["wrap_replayed"] < r["ended"]]
    late = [r for r in rows if not r["wrap_replayed"] or r["wrap_replayed"] > r["ended"]]
    print("\n2. Wrap-up turn: replay says the same turn the session ended on in %d of %d" % (N - len(early) - len(late), N))
    for r in early:
        print("   replay wraps up earlier  %-28s at turn %s, the session ran to %d (%s)" % (
            r["session"], r["wrap_replayed"], r["ended"], "wrap-up asked again" if r["not_done"] else "other"))
    for r in late:
        print("   replay would carry on    %-28s ended at turn %d with %.0f min (%s)" % (r["session"], r["ended"], r["minutes"], ", ".join(r["short"]) or "floor met"))

    below = [r for r in rows if r["below_floor"]]
    print("\n3. Ended below the floor: %d of %d" % (len(below), N))
    for r in below:
        why = "ran out of turns" if r["at_limit"] else "stopped before the turn limit (a failure or a hold, not a decision)"
        print("   %-28s %d turns, %.0f min, short of %s: %s" % (r["session"], r["turns"], r["minutes"], ", ".join(r["short"]), why))

    met = [r for r in rows if not r["below_floor"]]
    over_ = sorted(r["past_floor_min"] for r in met)
    print("\n4. Sessions that met the floor: %d. Minutes past the hour at the end: median %.0f, largest %.0f" % (
        len(met), over_[len(over_) // 2] if over_ else 0, over_[-1] if over_ else 0))
    print("   turns: " + ", ".join("%d turns x%d" % (k, sum(1 for r in met if r["turns"] == k)) for k in sorted({r["turns"] for r in met})))

    size_first = [r for r in rows if r["first_size"] and (not r["first_time"] or r["first_size"] <= r["first_time"])]
    size_binds = [r for r in rows if r["first_time"] and (not r["first_size"] or r["first_size"] > r["first_time"])]
    t1 = [r for r in rows if r["first_size"] == 1]
    print("\n5. Which part of the floor decides the wrap-up")
    print("   size (files and lines) met no later than the hour: %d of %d; size met after the first prompt already: %d" % (len(size_first), N, len(t1)))
    print("   size was the part still missing once the hour was reached: %d" % len(size_binds))
    for r in size_binds:
        print("     %-28s hour at turn %s, size at turn %s" % (r["session"], r["first_time"], r["first_size"]))

    asked = [r for r in rows if r["bigger"]]
    print("\n6. \"Ask for bigger work\" signal: given in %d of %d sessions (%d signals)" % (len(asked), N, sum(len(r["bigger"]) for r in asked)))
    print("   of those sessions, ended below the floor or at the turn limit: %d; recovered: %d" % (
        sum(1 for r in asked if r["below_floor"] or r["at_limit"]), sum(1 for r in asked if not (r["below_floor"] or r["at_limit"]))))
    print("   given to a project set to small asks (the writer never sees it): %d of %d sessions" % (sum(1 for r in asked if r["ask_small"]), len(asked)))
    missed = [r for r in rows if (r["below_floor"] and r["at_limit"]) and not r["bigger"]]
    print("   sessions that ran out of turns below the floor with no signal at all: %d" % len(missed))
    for r in asked:
        print("     %-28s first at turn %d of %d, %d signals, ended %.0f min%s" % (
            r["session"], r["bigger"][0], r["turns"], len(r["bigger"]), r["minutes"], " BELOW" if r["below_floor"] else ""))

    have = [r for r in rows if r["over"]]
    big = [r for r in have if r["over"]["lines"] > 0.25 * max(r["own"]["lines"], 1) and r["over"]["lines"] > 300]
    zero = [r for r in rows if r["measured"]["files"] == 0]
    print("\n7. Size measurement against the session's own commit (%d sessions with a commit to compare)" % len(have))
    print("   measured nothing at all: %d; measured clearly more than the session made: %d" % (len(zero), len(big)))
    for r in sorted(big, key=lambda r: -r["over"]["lines"])[:12]:
        print("     %-28s measured %d files, %d lines; own work %d files, %d lines" % (
            r["session"], r["measured"]["files"], r["measured"]["lines"], r["own"]["files"], r["own"]["lines"]))

    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()

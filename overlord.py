#!/usr/bin/env python3
"""The overlord: runs several projects' orchestrators (pipeline.py, kept alive by watch.sh) across the machines in
fleet.json, one project per free slot, and writes a report of all of them.

  overlord.py run      start what can start, keep going until every project is done; report.md is rewritten each minute
  overlord.py report   write report.md once and print it

fleet.json:
  {"machines": [{"name": "delta", "server": "root@1.2.3.4", "chat_user": "eve", "slots": 1}],
   "personas": {"asha": "careful, asks to see things working, ..."},
   "projects": [{"roadmap": "roadmap-minisheet.json", "persona": "asha"}]}

A project keeps the machine it was first given (fleet-state.json), since its chats' folders live there."""
import json, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLEET, STATE, REPORT = HERE / "fleet.json", HERE / "fleet-state.json", HERE / "report.md"


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def running(roadmap):
    return subprocess.run(["pgrep", "-f", "watch.sh %s " % roadmap], capture_output=True).returncode == 0


def project_state(name):
    return load(HERE / "runs" / name / "state.json", {"done": []})


def effective(fleet, entry, machine):
    """The roadmap a project runs with: its own file plus this machine and this persona."""
    cfg = json.loads((HERE / entry["roadmap"]).read_text())
    cfg.update(server=machine["server"], chat_user=machine["chat_user"])
    if entry.get("to"):  # only the first milestones for now (a trial before the whole project)
        cfg["trajectories"] = cfg["trajectories"][:int(entry["to"])]
    if entry.get("persona"):
        cfg["persona"] = fleet.get("personas", {}).get(entry["persona"], entry["persona"])
    out = HERE / "fleet" / (cfg["project"] + ".json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(cfg, indent=1))
    return cfg, "fleet/%s.json" % cfg["project"]


def rows(fleet, placed):
    out = []
    for entry in fleet["projects"]:
        cfg = json.loads((HERE / entry["roadmap"]).read_text())
        name, st = cfg["project"], project_state(json.loads((HERE / entry["roadmap"]).read_text())["project"])
        log = HERE / ("run-%s.log" % name)
        text = log.read_text(errors="replace").splitlines() if log.exists() else []
        floor = cfg.get("floor") or {}
        sessions = []
        for d in st["done"]:
            c = d.get("check") or {}
            flags = []
            if floor.get("minutes") and (d.get("minutes") or 0) < floor["minutes"]:
                flags.append("short")
            if floor.get("files") and c and c.get("files", 0) < floor["files"]:
                flags.append("few files")
            sessions.append({"n": d["n"], "theme": d["theme"], "turns": d["turns"], "minutes": d.get("minutes"),
                             "files": c.get("files"), "lines": (c.get("added", 0) + c.get("deleted", 0)) if c else None, "flags": flags})
        out.append({"project": name, "machine": placed.get(name, "-"), "persona": entry.get("persona", "-"),
                    "done": len(st["done"]), "total": min(len(cfg["trajectories"]), int(entry.get("to") or 99)), "running": running("fleet/%s.json" % name),
                    "failed": sum("did not produce a package" in l for l in text), "stopped": any("too many restarts" in l for l in text),
                    "last": (text[-1][:110] if text else ""), "sessions": sessions})
    return out


def report(fleet, placed):
    R = rows(fleet, placed)
    L = ["# Runs, %s" % time.strftime("%d %b %H:%M"), "", "| Project | Machine | Persona | Milestones | State | Failed chats | Short sessions |", "|---|---|---|---|---|---|---|"]
    for r in R:
        state = "done" if r["done"] >= r["total"] else "STOPPED" if r["stopped"] else "running" if r["running"] else "waiting"
        L.append("| %s | %s | %s | %d of %d | %s | %d | %d |" % (r["project"], r["machine"], r["persona"], r["done"], r["total"], state,
                                                             r["failed"], sum(bool(s["flags"]) for s in r["sessions"])))
    for r in R:
        L += ["", "## %s" % r["project"], ""]
        if r["running"]:
            L += ["Now: `%s`" % r["last"], ""]
        if r["sessions"]:
            L += ["| # | Milestone | Prompts | Agent minutes | Files changed | Lines changed | Flags |", "|---|---|---|---|---|---|---|"]
            for s in r["sessions"]:
                show = lambda v: "-" if v is None else str(v)
                L.append("| %d | %s | %d | %s | %s | %s | %s |" % (s["n"], s["theme"], s["turns"], show(s["minutes"]), show(s["files"]), show(s["lines"]), ", ".join(s["flags"])))
    REPORT.write_text("\n".join(L) + "\n")
    return R


def main():
    fleet, placed = load(FLEET, None), load(STATE, {})
    if not fleet:
        sys.exit("no fleet.json")
    if sys.argv[1:] == ["report"]:
        report(fleet, placed)
        print(REPORT.read_text())
        return
    if sys.argv[1:] != ["run"]:
        sys.exit(__doc__)
    machines = {m["name"]: m for m in fleet["machines"]}
    while True:
        R = {r["project"]: r for r in report(fleet, placed)}
        busy = {m: 0 for m in machines}
        for r in R.values():
            if r["running"] and r["machine"] in busy:
                busy[r["machine"]] += 1
        for entry in fleet["projects"]:
            name = json.loads((HERE / entry["roadmap"]).read_text())["project"]
            r = R[name]
            if r["running"] or r["done"] >= r["total"] or r["stopped"]:
                continue
            m = placed.get(name) or next((k for k, v in machines.items() if busy[k] < v.get("slots", 1)), None)
            if not m or busy[m] >= machines[m].get("slots", 1):
                continue
            _, path = effective(fleet, entry, machines[m])
            placed[name] = m
            STATE.write_text(json.dumps(placed, indent=1))
            subprocess.Popen(["nohup", str(HERE / "watch.sh"), path, "run-%s.log" % name], cwd=str(HERE),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
            busy[m] += 1
            print(time.strftime("%H:%M:%S"), "started", name, "on", m, flush=True)
            time.sleep(240)  # stagger the starts
        if all(r["done"] >= r["total"] or r["stopped"] for r in R.values()):
            report(fleet, placed)
            print(time.strftime("%H:%M:%S"), "all projects done or stopped", flush=True)
            return
        time.sleep(60)


if __name__ == "__main__":
    main()

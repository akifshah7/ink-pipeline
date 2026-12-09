#!/usr/bin/env python3
"""recover.py roadmap.json: if the next milestone's chat was packaged but its project never pushed, push it now."""
import json, sys
from pathlib import Path
import pipeline as p

cfg = json.loads(Path(sys.argv[1]).read_text())
run_dir = p.HERE / "runs" / cfg["project"]
sfile = run_dir / "state.json"
state = json.loads(sfile.read_text()) if sfile.exists() else {"done": [], "notes": [], "sent": []}
n = len(state["done"]) + 1
if n > len(cfg["trajectories"]):
    sys.exit(0)
dirs = sorted(run_dir.glob("**/traj-%02d/end.json" % n), key=lambda f: f.stat().st_mtime)
if not dirs:
    sys.exit(0)
out = dirs[-1].parent
end, start = json.loads(dirs[-1].read_text()), json.loads((out / "start.json").read_text())
if end.get("state") not in ("delivered", "upload_skipped") or not end.get("package") or end.get("job") != start.get("job"):
    sys.exit(0)
if "without the model requests" in (end.get("problem") or "") or "version changed" in (end.get("problem") or ""):
    p.log("milestone %d: the package is incomplete (%s); not pushed, the milestone runs again" % (n, end["problem"]))
    sys.exit(0)
transcript = []
for f in sorted(out.glob("turn-*.prompt.txt")):
    reply = f.with_name(f.name.replace("prompt", "reply"))
    if reply.exists():
        transcript.append({"prompt": f.read_text(), "reply": reply.read_text()})
traj = cfg["trajectories"][n - 1]
summary = p.summarize(cfg, traj, transcript)
commit = p.push_back(cfg, start["project"], start["job"], summary["commit"])
state["notes"].append(summary["notes"])
state["sent"] += [t["prompt"] for t in transcript if t["prompt"] not in state["sent"]]
state["done"].append({"n": n, "theme": traj["theme"], "chat": "recovered", "turns": len(transcript), "state": end.get("state"),
                      "package": end.get("package"), "job": start.get("job"), "commit": commit})
sfile.write_text(json.dumps(state, indent=1))
p.log("recovered milestone %d: pushed %s: %s" % (n, commit, summary["commit"]))

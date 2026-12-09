#!/usr/bin/env python3
"""The checker: looks at the work of a chat after each prompt and tells the orchestrator (pipeline.py) what it found.

It measures the session (agent time, files and lines changed since the chat began), asks a model whether the last
reply did what was asked, and compares the session with the floor and ceiling in the roadmap:

  "floor":   {"minutes": 60, "files": 15, "lines": 800}   a session may not wrap up below all of these
  "ceiling": {"minutes": 180}                             past this, wrap up now

A roadmap with no "floor" gets no verdict on size (the old behaviour)."""
import json, re, shlex


def measure(ssh, cfg, project):
    """Files and lines changed in the project since the chat began (its starting commit), build folders left out."""
    q = shlex.quote(project)
    cmd = ("cd %s && runuser -u %s -- sh -c 'git --no-optional-locks diff --numstat $(git rev-parse -q --verify origin/HEAD || echo HEAD) -- . \":!build\" \":!bin\" \":!target\" \":!scratch\"; "
           "echo ==; git --no-optional-locks ls-files --others --exclude-standard | while read f; do printf \"%%s\\t\" \"$(wc -l < \"$f\" 2>/dev/null || echo 0)\"; echo \"$f\"; done'"
           % (q, shlex.quote(cfg["chat_user"])))
    code, out, _ = ssh(cfg["server"], cmd, timeout=120)
    files = added = deleted = 0
    if code != 0:
        return None
    tracked, _, untracked = out.partition("==")
    for l in tracked.strip().splitlines():
        p = l.split("\t")
        if len(p) == 3:
            files += 1
            added += int(p[0]) if p[0].isdigit() else 0
            deleted += int(p[1]) if p[1].isdigit() else 0
    for l in untracked.strip().splitlines():
        p = l.split("\t")
        if len(p) == 2:
            files += 1
            added += int(p[0].strip() or 0) if p[0].strip().isdigit() else 0
    return {"files": files, "added": added, "deleted": deleted}


def review(ask_model, prompt, reply):
    """Did the last reply do what was asked? One short model call; a failure to answer counts as no finding."""
    system = ("You check a coding assistant's reply against what its user asked. Answer with one JSON object and nothing else: "
              '{"done": true or false, "problem": "<empty, or one plain sentence a user would say: what was not done, is broken, or was only claimed without being shown>"}. '
              "done is false only when the reply itself shows the ask was skipped, left half done, failing, or not checked at all.")
    try:
        text = ask_model(system, "THE USER ASKED:\n%s\n\nTHE ASSISTANT'S REPLY (end of it):\n%s" % (prompt, reply[-4000:]), tries=2)
        d = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        return {"done": bool(d.get("done", True)), "problem": str(d.get("problem") or "")[:300]}
    except Exception:
        return {"done": True, "problem": ""}


def check(cfg, ssh, ask_model, project, turns, transcript, turn_no):
    """turns: the driver's result line of each prompt so far. Returns the facts and what the orchestrator should do next:
    may_end (the session is big enough to wrap up), must_end (too long), ask ("bigger", "fix" or "next") and why."""
    floor, ceiling = cfg.get("floor") or {}, cfg.get("ceiling") or {}
    minutes = sum(float(t.get("seconds") or 0) for t in turns) / 60.0
    m = measure(ssh, cfg, project) or {"files": int(turns[-1].get("files") or 0), "added": 0, "deleted": 0, "unmeasured": True}
    r = review(ask_model, transcript[-1]["prompt"], transcript[-1]["reply"]) if transcript else {"done": True, "problem": ""}
    short = []
    if minutes < floor.get("minutes", 0):
        short.append("%d of %d minutes" % (minutes, floor["minutes"]))
    if m["files"] < floor.get("files", 0):
        short.append("%d of %d files" % (m["files"], floor["files"]))
    if not m.get("unmeasured") and m["added"] + m["deleted"] < floor.get("lines", 0):
        short.append("%d of %d lines" % (m["added"] + m["deleted"], floor["lines"]))
    must_end = bool(ceiling.get("minutes")) and minutes >= ceiling["minutes"]
    left = cfg["max_turns"] - turn_no
    pace = minutes / max(turn_no, 1)
    # Too small so far for the prompts that are left: the next asks must be bigger.
    behind = bool(short) and floor.get("minutes") and left > 0 and minutes + pace * left < floor["minutes"]
    ask = "fix" if not r["done"] and r["problem"] else ("bigger" if behind else "next")
    return {"minutes": round(minutes, 1), "files": m["files"], "added": m["added"], "deleted": m["deleted"],
            "work_done": r["done"], "problem": r["problem"], "short": short, "may_end": not short and r["done"],
            "must_end": must_end, "ask": ask}

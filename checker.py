#!/usr/bin/env python3
"""The checker: looks at the work of a chat after each prompt and tells the orchestrator (pipeline.py) what it found.

It measures the session (agent time, files and lines changed since the chat began), asks a model whether the last
reply did what was asked, and compares the session with the floor and ceiling in the roadmap:

  "floor":   {"minutes": 60, "files": 15, "lines": 800}   a session may not wrap up below all of these
  "ceiling": {"minutes": 180}                             past this, wrap up now

A roadmap with no "floor" gets no verdict on size (the old behaviour)."""
import json, re, shlex


# Every file of the project that git does not ignore, build folders left out (run inside the project's folder).
LIST_FILES = "git -c safe.directory='*' ls-files -co --exclude-standard -z -- . ':!build' ':!bin' ':!target' ':!scratch'"


def measure_from_copy(ssh, cfg, project):
    """Files and lines changed since the chat began, against the copy of the folder taken when it started
    (cfg["_base_dir"]). None when there is no copy or the comparison fails."""
    bd = cfg.get("_base_dir") or ""
    if not re.fullmatch(r"/root/\.pipeline-base/[A-Za-z0-9._-]+", bd):
        return None
    cmd = ("test -d %s || exit 3; d=$(mktemp -d /root/.pipeline-now.XXXXXX) && cd %s && %s | rsync -a --from0 --files-from=- . \"$d\"/ && "
           "cd /root && { git diff --no-index --numstat --no-renames %s \"$d\"; echo \"== $?\"; }; rm -rf \"$d\""
           % (shlex.quote(bd), shlex.quote(project), LIST_FILES, shlex.quote(bd)))
    code, out, _ = ssh(cfg["server"], cmd, timeout=300)
    body, sep, status = out.rpartition("== ")
    if code != 0 or not sep or status.strip() not in ("0", "1"):
        return None
    files = added = deleted = 0
    for l in body.strip().splitlines():
        p = l.split("\t")
        if len(p) == 3:
            files += 1
            added += int(p[0]) if p[0].isdigit() else 0
            deleted += int(p[1]) if p[1].isdigit() else 0
    return {"files": files, "added": added, "deleted": deleted}


def measure(ssh, cfg, project):
    """Files and lines changed in the project since the chat began, build folders left out: against the copy of the
    starting folder when there is one, else against the starting commit."""
    m = measure_from_copy(ssh, cfg, project)
    if m is not None:
        return m
    q = shlex.quote(project)
    # From the commit the chat started on (cfg["_base"], set by the orchestrator): against HEAD alone, work the agent
    # commits itself measures as nothing (miniterm 1 and 3, minicad 4: 0 files after 9 prompts).
    base = cfg.get("_base") if re.fullmatch(r"[0-9a-f]{40}", cfg.get("_base") or "") else "$(git rev-parse -q --verify origin/HEAD || echo HEAD)"
    cmd = ("cd %s && runuser -u %s -- sh -c 'git --no-optional-locks diff --numstat %s -- . \":!build\" \":!bin\" \":!target\" \":!scratch\"; "
           "echo ==; git --no-optional-locks ls-files --others --exclude-standard | while read f; do printf \"%%s\\t\" \"$(wc -l < \"$f\" 2>/dev/null || echo 0)\"; echo \"$f\"; done'"
           % (q, shlex.quote(cfg["chat_user"]), base))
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
    """Did the last reply do what was asked? One short model call; a failure to answer counts as no finding.
    A long reply is shown from both ends: results are often reported near the top and left out of the closing list
    (4 of 20 "not done" verdicts were wrong for that reason, replay of 2026-12-12)."""
    system = ("You check a coding assistant's reply against what its user asked. Answer with one JSON object and nothing else: "
              '{"done": true or false, "problem": "<empty, or one plain sentence a user would say: what was not done, is broken, or was only claimed without being shown>"}. '
              "done is false only when the reply itself shows the ask was skipped, left half done, failing, or not checked at all: "
              "for example when it admits that part of what was asked still does not work or was left as an open item. "
              "Something is not missing just because the closing summary leaves it out: look for it in the rest of the reply "
              "first. The middle of a long reply may be cut from what you see.")
    shown = reply if len(reply) <= 9000 else reply[:3000] + "\n[... middle of the reply cut ...]\n" + reply[-6000:]
    try:
        text = ask_model(system, "THE USER ASKED:\n%s\n\nTHE ASSISTANT'S REPLY:\n%s" % (prompt, shown), tries=2)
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

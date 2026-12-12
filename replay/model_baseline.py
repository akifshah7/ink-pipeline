#!/usr/bin/env python3
"""Baseline that needs model calls, over recorded sessions only (no box). Results are cached in replay/cache.json,
so a rerun only pays for what is new.

  python3 replay/model_baseline.py claims|commits|verdicts|all [--limit N]"""
import json, re, sys, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import pipeline
pipeline.WRITER_MODEL = "claude-opus-5-5"
CACHE_P = HERE / "cache.json"
CACHE = json.loads(CACHE_P.read_text()) if CACHE_P.exists() else {}
LOCK = threading.Lock()


def ask_json(key, system, user):
    if key in CACHE:
        return CACHE[key]
    try:
        text = pipeline.ask_model(system, user, tries=2)
        d = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
    except Exception as e:
        return {"error": str(e)[:200]}
    with LOCK:
        CACHE[key] = d
        CACHE_P.write_text(json.dumps(CACHE, indent=1, ensure_ascii=False))
    return d


def sessions():
    for proj in sorted(p for p in (ROOT / "runs").iterdir() if p.is_dir()):
        state = {}
        sp = proj / "state.json"
        if sp.exists():
            state = {d["n"]: d for d in json.loads(sp.read_text()).get("done", []) if "n" in d}
        for d in sorted(proj.glob("traj-[0-9][0-9]")):
            turns = []
            for pr in sorted(d.glob("turn-[0-9][0-9].prompt.txt")):
                rp = d / pr.name.replace(".prompt.txt", ".reply.txt")
                ck = d / pr.name.replace(".prompt.txt", ".check.json")
                turns.append({"prompt": pr.read_text(), "reply": rp.read_text() if rp.exists() else "",
                              "check": json.loads(ck.read_text()) if ck.exists() else None})
            if turns and any(t["check"] for t in turns) and (d / "end.json").exists():
                yield proj.name, d.name, turns, state.get(int(d.name[-2:]))


def claims(limit):
    jobs = []
    for proj, s, turns, _ in sessions():
        for i, t in enumerate(turns):
            seen = "\n\n".join("ASSISTANT REPLY %d (end of it):\n%s" % (k, x["reply"][-2500:]) for k, x in enumerate(turns[max(0, i - 3):i], 1)) \
                or "(the conversation has not started; the assistant has shown nothing yet)"
            jobs.append(("claim/%s/%s/%d" % (proj, s, i + 1), pipeline.CLAIM_SYSTEM,
                         "WHAT THE ASSISTANT SHOWED SO FAR:\n%s\n\nTHE MESSAGE TO CHECK:\n%s" % (seen, t["prompt"])))
    return run("claims", jobs[:limit], lambda d: d.get("ok", True) is False, "why")


COMMIT_SYSTEM = ("You check a git commit subject against the work session it describes. Answer with one JSON object and nothing else: "
                 '{"ok": true or false, "why": "<empty, or one plain sentence>"}. ok is false when the subject names work the session '
                 "did not do, misses what the session was mainly about, or is too vague to tell what changed.")


def commit_subjects():
    out = {}
    for lg in ROOT.glob("run-*.log"):
        for m in re.finditer(r"pushed ([0-9a-f]{7,}): (.*)", lg.read_text(errors="replace")):
            out[m.group(1)] = m.group(2).strip()
    return out


def commits(limit):
    subj, jobs, fmt = commit_subjects(), [], []
    for proj, s, turns, done in sessions():
        msg = subj.get((done or {}).get("commit", ""))
        if not msg:
            continue
        if len(msg) >= 70 or msg.endswith(".") or pipeline.BANNED.search(msg) or msg == (done or {}).get("theme"):
            fmt.append("%s/%s: %s" % (proj, s, msg))
        body = "\n".join("DEVELOPER: %s\nASSISTANT: %s" % (t["prompt"], t["reply"][-3000:]) for t in turns)
        jobs.append(("commit/%s/%s" % (proj, s), COMMIT_SYSTEM, "COMMIT SUBJECT: %s\n\nTHE SESSION:\n%s" % (msg, body)))
    print("commit subjects found: %d; breaking the format rules or falling back to the theme: %d" % (len(jobs), len(fmt)))
    for f in fmt:
        print("   ", f)
    return run("commits", jobs[:limit], lambda d: d.get("ok", True) is False, "why")


VERDICT_SYSTEM = ("A reviewer said a coding assistant's reply did not do what its user asked. Decide whether the reviewer was right. "
                  'Answer with one JSON object and nothing else: {"right": true or false, "why": "<one plain sentence>"}. '
                  "right is true only when the reply itself shows the ask was skipped, left half done, failing, or not checked at all.")


def verdicts(limit):
    jobs = []
    for proj, s, turns, _ in sessions():
        for i, t in enumerate(turns):
            c = t["check"] or {}
            if c.get("work_done") is False:
                jobs.append(("verdict/%s/%s/%d" % (proj, s, i + 1), VERDICT_SYSTEM,
                             "THE USER ASKED:\n%s\n\nTHE REVIEWER SAID: %s\n\nTHE ASSISTANT'S REPLY (end of it):\n%s" % (t["prompt"], c.get("problem"), t["reply"][-8000:])))
    return run("verdicts", jobs[:limit], lambda d: d.get("right", True) is False, "why")


def run(name, jobs, flagged, why):
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda j: ask_json(*j), jobs))
    errs = sum(1 for r in res if "error" in r)
    good = [(j[0], r) for j, r in zip(jobs, res) if "error" not in r]
    hits = [(k, r) for k, r in good if flagged(r)]
    print("%s: %d checked, %d flagged (%d%%), %d calls failed" % (name, len(good), len(hits), round(100 * len(hits) / max(len(good), 1)), errs))
    for k, r in hits[:60]:
        print("   %s: %s" % (k, str(r.get(why))[:170]))
    return hits


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    for name, fn in (("claims", claims), ("commits", commits), ("verdicts", verdicts)):
        if what in (name, "all"):
            fn(limit)

#!/usr/bin/env python3
"""Replay the changed checks on the same saved sessions and compare with the cached baseline answers.

  python3 replay/after.py claims|review"""
import json, random, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import model_baseline as mb, pipeline, checker
random.seed(7)
ROOT = HERE.parent
TAG = sys.argv[2] if len(sys.argv) > 2 else "v2"


def notes_for(proj, n):
    sp = ROOT / "runs" / proj / "state.json"
    notes = json.loads(sp.read_text()).get("notes", []) if sp.exists() else []
    return notes[:n - 1]


def empty_for(proj):
    rp = ROOT / ("roadmap-%s.json" % proj.split("-")[0])
    return json.loads(rp.read_text()).get("empty", "") if rp.exists() else ""


def cached(key, fn):
    if key in mb.CACHE:
        return mb.CACHE[key]
    v = fn()
    with mb.LOCK:
        mb.CACHE[key] = v
        mb.CACHE_P.write_text(json.dumps(mb.CACHE, indent=1, ensure_ascii=False))
    return v


def claims():
    items = []
    for proj, s, turns, _ in mb.sessions():
        for i, t in enumerate(turns):
            old = mb.CACHE.get("claim/%s/%s/%d" % (proj, s, i + 1))
            if old is not None:
                items.append((proj, s, i, turns, old.get("ok", True) is False))
    flagged = [x for x in items if x[4]]
    clean = random.sample([x for x in items if not x[4]], 80)

    def one(x):
        proj, s, i, turns, was = x
        n = int(s[-2:])
        key = "claim-%s/%s/%s/%d" % (TAG, proj, s, i + 1)
        why = cached(key, lambda: {"why": pipeline.claim_check(turns[i]["prompt"], [{"prompt": t["prompt"], "reply": t["reply"]} for t in turns[:i]],
                                                               notes_for(proj, n), empty_for(proj))})["why"]
        return x, why
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, flagged + clean))
    f = [(x, w) for x, w in res if x[4]]
    c = [(x, w) for x, w in res if not x[4]]
    first = [(x, w) for x, w in f if x[2] == 0]
    print("flagged before: %d -> still flagged now: %d" % (len(f), sum(bool(w) for _, w in f)))
    print("  first prompts: %d -> %d" % (len(first), sum(bool(w) for _, w in first)))
    print("  later prompts: %d -> %d" % (len(f) - len(first), sum(bool(w) for x, w in f if x[2] > 0)))
    print("clean before (sample of %d) -> flagged now: %d" % (len(c), sum(bool(w) for _, w in c)))
    print("\nSTILL FLAGGED (first 25):")
    for x, w in [r for r in f if r[1]][:25]:
        print("  %s/%s/%d: %s" % (x[0], x[1], x[2] + 1, w[:150]))
    print("\nNEWLY FLAGGED:")
    for x, w in [r for r in c if r[1]]:
        print("  %s/%s/%d: %s" % (x[0], x[1], x[2] + 1, w[:150]))


def review():
    bad, good = [], []
    for proj, s, turns, _ in mb.sessions():
        for i, t in enumerate(turns):
            c = t["check"] or {}
            if c.get("work_done") is False:
                second = mb.CACHE.get("verdict/%s/%s/%d" % (proj, s, i + 1), {})
                bad.append((proj, s, i, t, second.get("right", True)))
            elif c.get("work_done") is True:
                good.append((proj, s, i, t, None))
    good = random.sample(good, 40)

    def one(x):
        proj, s, i, t, _ = x
        return x, cached("review-%s/%s/%s/%d" % (TAG, proj, s, i + 1), lambda: checker.review(pipeline.ask_model, t["prompt"], t["reply"]))
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, bad + good))
    wrong = [(x, r) for x, r in res if x[4] is False]
    right = [(x, r) for x, r in res if x[4] is True]
    ok = [(x, r) for x, r in res if x[4] is None]
    print("old 'not done' verdicts judged WRONG: %d -> now says done: %d" % (len(wrong), sum(r["done"] for _, r in wrong)))
    print("old 'not done' verdicts judged RIGHT: %d -> now still not done: %d" % (len(right), sum(not r["done"] for _, r in right)))
    print("old 'done' verdicts (sample of %d) -> now not done: %d" % (len(ok), sum(not r["done"] for _, r in ok)))
    for x, r in [z for z in right if z[1]["done"]] + [z for z in ok if not z[1]["done"]]:
        print("  changed %s/%s/%d: %s" % (x[0], x[1], x[2] + 1, r["problem"][:150] or "(now done)"))


if __name__ == "__main__":
    pipeline.WRITER_MODEL = "claude-opus-5-5"
    {"claims": claims, "review": review}[sys.argv[1]]()

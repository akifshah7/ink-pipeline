#!/usr/bin/env python3
"""Run a project's trajectories through the Ink driver, one after another.

  pipeline.py roadmap.json [--from N] [--to M]

Each trajectory is one chat: start on the repo, send prompts written by a user simulator,
end, copy the finished project back, commit and push it so the next trajectory starts from it.
State is kept in runs/<project>/state.json, so a rerun goes on with the next trajectory."""
import argparse, json, os, re, shlex, subprocess, sys, time
from pathlib import Path
import checker

HERE = Path(__file__).resolve().parent
BANNED = re.compile(r"\b(ink|pipeline|trajector(y|ies)|benchmarks?|automation|automated|simulat\w*|dataset|data collection|harness|chatbot|language model|llm)\b", re.I)
LETTERS = "abcdefghijklmnopqrstuvwxyz"
HARD = re.compile(r"left the environment incomplete|will be held|can ship", re.I)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def ssh(server, command, stdin=None, timeout=3600):
    p = subprocess.run(["ssh", "-T", "-o", "ServerAliveInterval=30", server, command], input=stdin,
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def drive(cfg, args, stdin=None, timeout=3600):
    cmd = "setsid -w setpriv --clear-groups python3 /root/drive.py --as %s %s" % (shlex.quote(cfg["chat_user"]), args)
    code, out, err = ssh(cfg["server"], cmd, stdin, timeout)
    line = {}
    for l in reversed(err.strip().splitlines()):
        m = re.match(r"^(start|turn|end|answer|wait|status) (\{.*\})$", l.strip())
        if m:
            line = json.loads(m.group(2))
            break
    return code, out, line, err


WRITER_MODEL = os.environ.get("WRITER_MODEL", "")   # the model that plays the user and reviews replies; roadmap key "writer_model"


def ask_model(system, user, tries=3):
    for _ in range(tries):
        p = subprocess.run(["claude", "-p", "--system-prompt", system, "--tools", "", "--no-session-persistence"]
                           + (["--model", WRITER_MODEL] if WRITER_MODEL else []),
                           input=user, capture_output=True, text=True, timeout=300, cwd=str(HERE))
        text = p.stdout.strip()
        if p.returncode == 0 and text:
            return text
        time.sleep(5)
    raise RuntimeError("the prompt writer gave no answer: " + p.stderr[-300:])


ASK_SMALL = """- One small ask per message: a single flag, a single behaviour, a single fix. Something that takes a few minutes, not a whole stage of the plan. Never bundle two or more features into one message, and never ask for "everything" or "all of" a goal at once; the goals get covered over several messages.
- Do not ask for extra work around the ask: no "and add tests and update the docs and benchmark it" unless that is the one thing you want this time. Do not ask for reports, tables, full comparisons or long explanations.
- Say what you want in everyday words, not how to build it. Examples of the tone: "can you make -n work with several files too", "hm that printed the filename twice, can you look", "nice. now -i please"."""
# A product-sized session: each message is a whole piece of the product, the kind of ask that keeps an engineer busy
# for a good part of an hour and touches many files.
ASK_BIG = """- One whole piece of the product per message: a complete feature as its user meets it, end to end (what is on screen, how it behaves, how it is saved, what happens on bad input), the kind of thing that takes an engineer most of an hour and touches many files. Not a single flag or a one-line fix, and not the whole plan at once.
- You may add one or two sentences on how it should behave in the cases you care about. You expect it to work when the assistant says it is done, so you can say you want to see it working (a test run, a screenshot, real output).
- Say what you want in everyday words, not how to build it. Examples of the tone: "now formulas. cells that start with = should work out sums, ranges like A1:B9, the usual + - * /, and update when a cell they point at changes. show me a sheet where that works", "hm the sort broke the formulas that pointed at those rows, can you fix that and make sure undo puts it back"."""


def user_system(cfg):
    persona = ("\nHow you come across: " + cfg["persona"]) if cfg.get("persona") else ""
    return USER_SYSTEM.format(about=cfg["about"], persona=persona, ask=ASK_BIG if cfg.get("floor") and cfg.get("ask") != "small" else ASK_SMALL)


USER_SYSTEM = """You write the next message a developer types to their coding assistant. You are that developer.
Output only the message itself: no quotes, no preface, no explanation.

Who you are: {about}{persona}

How you write:
- Like a real person typing fast at a terminal: casual, short (1 to 3 sentences), lowercase is fine, no bullet lists, no markdown, no formal wording. Small typos or a dropped word now and then are fine.
{ask}
- React to what the assistant just said in a few words when it fits, then the next ask. Vary how: a word on the result itself ("that count looks right", "hm that's wrong", "nice"), or no reaction at all. Open with "ok" only now and then, never out of habit and never in two messages running.
- Never ask for anything to be installed or downloaded, never ask to add a crate, never ask to push or publish.
- Never mention chats, sessions, turns, prompts, AI, models, tests of the assistant, or how many messages are left.
- Never repeat a message you already sent.
- Never name AGENTS.md or the other setup files the repo started with (a list of what is installed, say); the assistant finds those itself. The project's own notes (a design note, a feature list, a changelog) may be named once they exist.
- You are not at the program yourself: all you know of it is what the assistant wrote and showed in this conversation. Never say you saw, felt, tried, clicked, dragged, typed into, ran or "ran into" anything, and never describe how the program looked or behaved for you. When you want to know how something looks or behaves, ask the assistant to show it (a screenshot, a test run, the real output).
- Only call something broken when the assistant's own words or output in this conversation show it; point at what it showed. Never state as fact what another program or tool prints or does: ask the assistant to run it and compare."""


# How a session's first message is shaped: one per session, in turn, so a project's sessions do not all open alike.
OPENERS = [
    "go straight to what you want first today, in your own words, and only then add that it should look through the notes before starting. No recap of what exists.",
    "start from something the program still cannot do that you want it for, which leads into what you want first (a wish, not something you watched it do). Mention reading the notes in passing, naming at most one file.",
    "ask it to have a look around the repository and its notes first and tell you in a couple of lines where things stand, and say what you want to get into after that.",
    "say what this sitting is about in half a sentence, then the first concrete thing; tell it to check the notes so it does not redo or break what is there. Do not list what is already built.",
    "open with the first ask as a question (can we..., how hard would it be to...), then say the notes in the repo explain how things are done so far.",
    "one short line on where you left off last time, as you would remember it (loosely, not a list of features), then what is next; say to read the changelog and design notes before touching code.",
    "start with a greeting or a remark, then the first thing you want, and tell it the project keeps its notes in the repo and to go by those.",
]


def user_context(cfg, traj, n, notes, transcript, advice, last, verdict=None):
    parts = ["THE PROJECT PLAN (for you only; the assistant has not seen it):"]
    for i, t in enumerate(cfg["trajectories"], 1):
        mark = "  <- you are working on this now" if i == n else ("  (done)" if i < n else "")
        parts.append("%d. %s: %s%s" % (i, t["theme"], t["goals"] if i <= n else "(later)", mark))
    if traj.get("style"):
        parts.append("\nHOW THIS SESSION GOES: " + traj["style"])
    if notes:
        parts.append("\nWHAT EXISTS SO FAR (from your earlier work sessions on this project):")
        parts += ["Session %d: %s" % (i, s) for i, s in enumerate(notes, 1)]
    else:
        parts.append("\nNothing exists yet beyond " + cfg.get("empty", "an empty Cargo project that prints its name") + ".")
    if transcript:
        parts.append("\nTHIS WORK SESSION SO FAR:")
        for t in transcript:
            parts.append("YOU: " + t["prompt"])
            parts.append("ASSISTANT: " + t["reply"][-3500:])
    else:
        if n == 1:
            parts.append("\nThis is the very first session of the project: nothing has been built and there was no earlier "
                         "session, so do not speak of a last time, of where you left off, or of design notes or a changelog to catch up on (none exist yet). "
                         "Open as someone starting a new project today.")
        else:
          parts.append("\nThis work session has not started. The assistant starts with only the repository in front of it, "
                     "and remembers nothing of earlier sessions, so somewhere in this first message it has to be told to read "
                       "up on the project before changing anything (the repository's own notes: DESIGN.md, FEATURES.md, "
                       "CHANGELOG.md, if they exist). How you open it this time: " + OPENERS[(n * 7 + len(cfg["project"])) % len(OPENERS)])
        earlier = []
        for f in sorted((HERE / "runs" / cfg["project"]).glob("traj-*/turn-01.prompt.txt")):
            if f.parent.name != "traj-%02d" % n:
                earlier.append("- " + " ".join(f.read_text().split())[:170])
        if earlier:
            parts.append("\nHOW YOU OPENED YOUR EARLIER SESSIONS (do not open like any of these: not the same first words, "
                         "not the same sentence shape, not the same order of recap, files and ask):\n" + "\n".join(earlier[-8:]))
    if last:
        parts.append("\nNEXT MESSAGE: this is your last message of the session. Ask it to " + (traj.get("wrap") or cfg["default_wrap"])
                     + ". Use your own words, as one short message.")
    elif verdict and verdict["ask"] == "fix":
        parts.append("\nNEXT MESSAGE: something from your last ask is not right: " + verdict["problem"]
                     + " Say so in your own words, as someone who just read the reply and is pointing at what it says or shows, and ask for it to be put right and shown working.")
    elif verdict and verdict["ask"] == "bigger":
        # Also for a project set to small asks: there the signal used to be dropped, and a session that fell behind
        # stayed behind (minilog 2, 2026-12-12: 9 signals from turn 3, ended at 45 minutes).
        parts.append("\nNEXT MESSAGE: your asks so far were small. Ask now for the next whole piece of this session's goals, "
                     "a complete feature end to end that touches several parts of the code, in one message. It has to come from the "
                     "milestone you are working on now, never from a later one."
                     + (" For this one message the rule of one small ask does not apply: take the next item of this session's "
                        "goals that is not built yet and ask for all of it." if cfg.get("ask") == "small" else ""))
    elif advice == "widen":
        parts.append("\nNEXT MESSAGE: ask for something from this session's goals that touches other parts of the code "
                     "(another feature, its tests, its docs), not more polish of the same spot.")
    else:
        parts.append("\nNEXT MESSAGE: carry on with this session's goals. Pick the most natural next thing.")
    return "\n".join(parts)


CLAIM_SYSTEM = ("You check one message a developer is about to send to their coding assistant. The developer has never used "
                "or watched the program: all they know is what the assistant wrote and showed in this conversation, and what "
                "their own notes from earlier work sessions say exists. "
                "Answer with one JSON object and nothing else: "
                '{"ok": true or false, "why": "<empty, or one plain sentence naming the words at fault>"}. '
                "ok is false when the message (a) says or implies the developer saw, felt, tried, clicked, dragged, ran or "
                "used the program or anything else themselves, or describes how it looked or behaved for them; or (b) reports "
                "a fault, or states what a program or tool prints or does, that neither the assistant's replies nor the "
                "developer's notes show. "
                "Asking for something to be built, changed, shown, run or compared is always fine. So is reacting to what "
                "the assistant itself reported anywhere in the conversation, and so is saying where the project stands when "
                "the notes say the same (what exists, what was left unfinished).")


def claim_check(text, transcript, notes=None, empty=""):
    """Does the draft claim something its writer cannot know? One short model call; no answer counts as no finding.
    The check sees what the writer may know: the notes of earlier sessions (or the empty starting point), the end of
    every reply of this session (briefly for older ones) and most of the last three."""
    known = ("THE DEVELOPER'S NOTES FROM EARLIER WORK SESSIONS:\n" + "\n".join("Session %d: %s" % (i, s) for i, s in enumerate(notes, 1))) if notes \
        else ("NO EARLIER WORK SESSIONS. The project starts as: " + (empty or "an empty project that prints its name") + ".")
    older, recent = transcript[:-3], transcript[-3:]
    seen = "\n\n".join(["ASSISTANT REPLY %d (end of it, shortened):\n%s" % (i, t["reply"][-900:]) for i, t in enumerate(older, 1)]
                        + ["ASSISTANT REPLY %d (start and end of it):\n%s" % (i, t["reply"] if len(t["reply"]) <= 5000 else t["reply"][:1200] + "\n[...]\n" + t["reply"][-3800:])
                           for i, t in enumerate(recent, len(older) + 1)]) or "(this conversation has not started; the assistant has shown nothing yet)"
    try:
        answer = ask_model(CLAIM_SYSTEM, "%s\n\nWHAT THE ASSISTANT SHOWED SO FAR IN THIS CONVERSATION:\n%s\n\nTHE MESSAGE TO CHECK:\n%s" % (known, seen, text), tries=2)
        d = json.loads(re.search(r"\{.*\}", answer, re.S).group(0))
        return "" if d.get("ok", True) else (str(d.get("why") or "it claims something you could not know")[:240])
    except Exception:
        return ""


OK_START = re.compile(r"^\W*(ok|okay|k)\b", re.I)


def too_many_ok(text, transcript):
    """An "ok" opening is fine now and then: not when either of the last two messages opened with it, and not when
    it would make more than about one in five of the session's messages."""
    if not OK_START.match(text):
        return False
    before = [bool(OK_START.match(t["prompt"])) for t in transcript]
    return any(before[-2:]) or (sum(before) + 1) > max(1, (len(before) + 1) // 5 + 1)


def write_prompt(cfg, traj, n, notes, transcript, advice, last, sent, verdict=None):
    system = user_system(cfg)
    context = user_context(cfg, traj, n, notes, transcript, advice, last, verdict)
    for _ in range(5):
        text = ask_model(system, context).strip().strip('"').strip()
        bad = BANNED.search(text)
        why = ""
        if len(text) >= 25 and not bad and text not in sent and too_many_ok(text, transcript):
            why = ('it opens with "ok" again; you have opened with it too often lately. Open another way: react to the '
                   'result itself in a few words, or go straight to the ask')
        elif len(text) >= 25 and not bad and text not in sent:
            why = claim_check(text, transcript, notes, cfg.get("empty", ""))
            if not why:
                return text
            log("draft rejected by the claim check:", why)
            why = ("it says something you cannot know (%s). You have not used the program; ask to be shown instead, "
                   "and only point at faults the assistant's own output shows" % why)
        context += "\n\n(Your last draft was rejected: %s. Write a different one.)" % (
            why or ("it used the word '%s'" % bad.group(0) if bad else "it was too short or a repeat"))
    raise RuntimeError("no usable prompt after 5 drafts")


def tree_mark(cfg):
    """A fingerprint of the project's folder on the box (the git HEAD plus every file git does not ignore), taken
    when a chat ends and again before the next one starts: nothing may change in between. Ignored files (build
    output, scratch) are left out: clean_ignored removes them before each chat."""
    code, out, _e = ssh(cfg["server"], "cd %s && { git -c safe.directory='*' rev-parse HEAD; git -c safe.directory='*' ls-files -co "
                        "--exclude-standard -z | LC_ALL=C sort -z | xargs -0 -r sha256sum; } | sha256sum | cut -c1-32"
                        % shlex.quote(cfg["folder"]), timeout=900)
    return out.strip() if code == 0 and len(out.strip()) == 32 else ""


def clean_ignored(cfg):
    """Before a chat starts in the project's folder: remove what git ignores (build output, scratch), as a fresh clone
    would not have it. The kit holds a session that runs a built program left by the session before (minidraw 10,
    2026-12-11: "ignored_file bin/minidraw", there before the first prompt and used). Ink's own .ink stays."""
    u = shlex.quote(cfg["chat_user"])
    code, out, err = ssh(cfg["server"], "cd %s && runuser -u %s -- env HOME=/home/%s git clean -fdXq -- . ':!.ink' && echo cleaned"
                         % (shlex.quote(cfg["folder"]), u, u), timeout=300)
    return code == 0 and "cleaned" in out


def summarize(cfg, traj, transcript):
    system = ("You summarize a developer's work session on their project. Answer with one JSON object and nothing else: "
              '{"commit": "<one line git commit subject, imperative, under 70 characters, no trailing period>", '
              '"notes": "<3 to 6 plain sentences: what now exists and works, what was left unfinished or known broken>"}')
    body = "Session theme: %s\n\n" % traj["theme"] + "\n".join(
        "DEVELOPER: %s\nASSISTANT: %s" % (t["prompt"], t["reply"][-3000:]) for t in transcript)
    for _ in range(3):
        text = ask_model(system, body)
        m = re.search(r"\{.*\}", text, re.S)
        try:
            d = json.loads(m.group(0))
            if d.get("commit") and d.get("notes") and not BANNED.search(d["commit"]):
                return d
        except Exception:
            pass
    return {"commit": traj["theme"], "notes": "Worked on: " + traj["goals"]}


def push_back(cfg, project_path, job, message):
    local = Path(os.path.expanduser(cfg["local"]))
    # The job's own link names the project wherever it is now: a finished project is moved out of ~/work.
    for _ in range(6):
        code, out, _e = ssh(cfg["server"], "p=$(readlink -f %s/project) && test -f \"$p/%s\" && echo \"$p\""
                            % (shlex.quote(job), cfg.get("marker", "Cargo.toml")))
        project_path = out.strip()
        if project_path:
            break
        time.sleep(10)
    else:
        raise RuntimeError("the finished project was not found on the server")
    for attempt in range(3):
        done = subprocess.run(["rsync", "-a", "--delete", "--exclude", ".git", "--exclude", "target", "--exclude", "build", "--exclude", ".ink",
                               "--exclude", "scratch",
                               "%s:%s/" % (cfg["server"], project_path), str(local) + "/"])
        if done.returncode == 0:
            break
        time.sleep(10)
        project_path = ssh(cfg["server"], "readlink -f %s/project" % shlex.quote(job))[1].strip() or project_path
    else:
        raise RuntimeError("copying the finished project back failed")
    git = ["git", "-C", str(local)]
    subprocess.run(git + ["add", "-A"], check=True)
    if subprocess.run(git + ["diff", "--cached", "--quiet"]).returncode == 0:
        log("nothing changed in the project; no commit")
        return None
    subprocess.run(git + ["commit", "-q", "-m", message], check=True)
    if cfg.get("push"):  # off unless the project file says "push": true (the user's decision, 2026-12-10)
        subprocess.run(["env", "-u", "GITHUB_TOKEN"] + git + ["push", "-q", "origin", "HEAD"], check=True)
    else:
        log("not pushed to GitHub (push is off); the commit is local only")
    return subprocess.run(git + ["rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()


def run_trajectory(cfg, n, state, run_dir):
    traj = cfg["trajectories"][n - 1]
    out = run_dir / ("traj-%02d" % n)
    out.mkdir(parents=True, exist_ok=True)
    name = cfg.get("chat_prefix", "grep") + LETTERS[(n - 1) % 26] + LETTERS[int(time.time()) % 26]
    model = (" --env TERM_MODEL=%s" % shlex.quote(cfg["model"])) if cfg.get("model") else ""
    # RESUME_CHAT=<chat name>: carry on a chat whose pipeline was stopped (its files are in this milestone's folder).
    resume = os.environ.pop("RESUME_CHAT", "")
    if resume:
        name = resume
        log("trajectory %d (%s): carrying on chat %s" % (n, traj["theme"], name))
        code, err, start = 0, "", json.loads((out / "start.json").read_text())
    else:
        log("trajectory %d (%s): starting chat %s" % (n, traj["theme"], name))
        if cfg.get("folder"):
            # The chain between chats: the folder must be exactly as the last finished chat left it.
            left = state["done"][-1].get("tree") if state["done"] else cfg.get("start_tree")
            if not clean_ignored(cfg):
                log("could not clear the ignored build output in %s; not starting" % cfg["folder"])
                return False
            now = tree_mark(cfg)
            if left and now != left:
                log("the folder changed since the last chat ended (%s then, %s now); not starting. Nothing may touch %s between chats."
                    % (left, now or "unreadable", cfg["folder"]))
                return False
            log("chain check:", "the folder is as the last chat left it" if left else "no earlier fingerprint to compare with")
            # The project lives in one folder on the box and every milestone is a session in it (the kit's
            # TERM_SAME_FOLDER mode): nothing is cloned and nothing goes to GitHub.
            same = "last" if n >= int(cfg.get("total") or len(cfg["trajectories"])) else "1"
            source = "--folder %s --env TERM_SAME_FOLDER=%s" % (shlex.quote(cfg["folder"]), same)
        else:
            source = shlex.quote(cfg["repo"])
        code, _, start, err = drive(cfg, "start %s %s --env INK_UPLOAD_KEY_FILE=/opt/term/none.key%s --timeout 1200"
                                    % (name, source, model), timeout=1500)
        (out / "start.json").write_text(json.dumps(start, indent=1))
    if code != 0 or not start.get("ok"):
        log("start failed (%s): %s %s" % (code, start, err[-300:]))
        if start.get("state") not in (None, "refused"):
            drive(cfg, "end %s --force --timeout 600" % name, timeout=900)
        return False
    if cfg.get("folder") and not resume and start.get("project") != cfg["folder"]:
        log("the chat started in %s, not in the project's folder %s; closing it" % (start.get("project"), cfg["folder"]))
        drive(cfg, "end %s --force --timeout 600" % name, timeout=900)
        return False
    # The chat must start from the project as it was last pushed. The kit can hand a new chat a folder an earlier,
    # failed chat left behind (miniterm 6 started from the code before milestone 5 and its push dropped that work).
    want = subprocess.run(["git", "-C", os.path.expanduser(cfg["local"]), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    proj = shlex.quote(start.get("project") or "")
    _c, got, _e = ssh(cfg["server"], "git -C %s -c safe.directory='*' rev-parse HEAD; "
                      "git -C %s -c safe.directory='*' status --porcelain | wc -l" % (proj, proj))
    got = got.split()
    if len(got) == 2 and re.fullmatch(r"[0-9a-f]{40}", got[0]):
        if not start.get("base"):
            start["base"] = got[0]
            (out / "start.json").write_text(json.dumps(start, indent=1))
    cfg["_base"] = start.get("base") or ""
    # A copy of the folder as the chat found it, kept where the chat user cannot read it: the checker measures the
    # session against it. Against the starting commit alone, a project that is never committed on the box counts
    # every earlier session's work again (minilog 2: 31 files measured, 17 its own).
    if not start.get("base_dir") and not resume and start.get("project") and start.get("job"):
        bd = "/root/.pipeline-base/" + os.path.basename(start["job"])
        code, so, _e = ssh(cfg["server"], "test -e %s && echo there || { mkdir -p %s && cd %s && %s | rsync -a --from0 --files-from=- . %s/ && echo made; }"
                           % (shlex.quote(bd), shlex.quote(bd), proj, checker.LIST_FILES, shlex.quote(bd)), timeout=600)
        if code == 0 and so.strip() in ("made", "there"):   # there: made by a start of this same chat that died right after
            start["base_dir"] = bd
            (out / "start.json").write_text(json.dumps(start, indent=1))
        else:
            log("no copy of the starting folder was made (%s); the size is measured from the starting commit" % (so.strip() or code))
    cfg["_base_dir"] = start.get("base_dir") or ""
    if not cfg.get("folder") and not resume and want and start.get("project") and (len(got) != 2 or got[0] != want or got[1] != "0"):
        log("the chat's folder %s is not the pushed project (%s, want %s): closing it and moving the folder aside"
            % (start["project"], " ".join(got)[:60], want[:7]))
        drive(cfg, "end %s --force --timeout 600" % name, timeout=900)
        u = shlex.quote(cfg["chat_user"])
        ssh(cfg["server"], "mkdir -p /home/%s/stale-work && chown %s: /home/%s/stale-work && mv %s /home/%s/stale-work/%s-%d"
            % (u, u, u, proj, u, shlex.quote(os.path.basename(start["project"])), int(time.time())))
        cfg["_stale"] = cfg.get("_stale", 0) + 1
        return run_trajectory(cfg, n, state, run_dir) if cfg["_stale"] <= 3 else False
    if start.get("start_flags"):
        log("start flags:", start["start_flags"])
    transcript, advice, sent, held = [], "continue", set(state["sent"]), False
    lines, verdict, sized = [], None, bool(cfg.get("floor"))
    blanks, first = 0, 1
    if resume:
        # The turns already taken, from their files; the last one's reply may still be on the server only.
        while (out / ("turn-%02d.prompt.txt" % first)).exists():
            pf, rf, jf = (out / ("turn-%02d.%s" % (first, e)) for e in ("prompt.txt", "reply.txt", "json"))
            if not rf.exists():
                while True:
                    _c, so, _l, se = drive(cfg, "status %s" % name, timeout=300)
                    text = so if "{" in so else se
                    try:
                        st = json.loads(text[text.find("{"):text.rfind("}") + 1])
                    except ValueError:   # the box did not answer this time (2026-12-11: a resume died here)
                        time.sleep(30)
                        continue
                    if st.get("state") != "turn":
                        break
                    time.sleep(30)
                reply = ssh(cfg["server"], "cat %s/replies/turn-%d.txt" % (shlex.quote(start["job"]), first))[1]
                rf.write_text(reply)
                jf.write_text(json.dumps({"seconds": round(time.time() - pf.stat().st_mtime, 1), "files": st.get("files"),
                                          "next": st.get("next"), "hold": (st.get("hints") or {}).get("hold") or [],
                                          "resumed": True}, indent=1))
            line = json.loads(jf.read_text())
            lines.append(line)
            transcript.append({"prompt": pf.read_text(), "reply": rf.read_text()})
            sent.add(pf.read_text())
            advice = line.get("next") or "continue"
            first += 1
        log("carried on after %d turns" % (first - 1))
        if sized or cfg.get("check"):
            verdict = checker.check(cfg, ssh, ask_model, start["project"], lines, transcript, first - 1)
    try:
        # Up to two turns past max_turns, used only when the checker rejects a wrap-up (2026-12-09: a chat ended on a
        # wrap-up reply the checker had marked not done).
        for t in range(first, cfg["max_turns"] + 3):
            if sized:
                # The checker decides: wrap up once the session is big enough, or at once when it has run too long.
                last = t >= cfg["max_turns"] or bool(verdict and (verdict["must_end"] or (t > cfg["min_turns"] and verdict["may_end"])))
            else:
                last = t >= cfg["max_turns"] or (t > cfg["min_turns"] and advice in ("wrap_up", "done"))
            prompt = write_prompt(cfg, traj, n, state["notes"], transcript, advice, last, sent, verdict)
            (out / ("turn-%02d.prompt.txt" % t)).write_text(prompt)
            log("turn %d prompt: %s" % (t, prompt.replace("\n", " ")[:160]))
            sent_at = time.time()
            code, reply, line, err = drive(cfg, "turn %s --timeout 2400" % name, stdin=prompt, timeout=2700)
            waits = 0
            while code in (75, 10, 124, 255) and waits < 8:
                waits += 1
                if code == 255:  # the connection to the box dropped; the turn is still running there
                    log("turn %d: the connection dropped; waiting for the turn on the box" % t)
                    time.sleep(30)
                if code == 75:
                    time.sleep(min(int(line.get("retry_after") or 60), 600))
                    code, reply, line, err = drive(cfg, "turn %s --timeout 2400" % name, stdin=prompt, timeout=2700)
                elif code == 10:
                    q = json.dumps(line.get("question"))
                    answer = ask_model(user_system(cfg),
                                       "Your assistant stopped to ask you this:\n%s\n\nAnswer it in one or two short sentences. "
                                       "If you have no strong view, tell it to use its own judgment." % q)
                    log("agent asked a question; answering:", answer[:120])
                    drive(cfg, "answer %s" % name, stdin=answer, timeout=300)
                    code, reply, line, err = drive(cfg, "wait %s --timeout 2400" % name, timeout=2700)
                else:
                    code, reply, line, err = drive(cfg, "wait %s --timeout 2400" % name, timeout=2700)
            # The driver's own count misses the time before a background job woke the agent: use the clock.
            line["driver_seconds"] = line.get("seconds")
            line["seconds"] = round(max(float(line.get("seconds") or 0), time.time() - sent_at), 1)
            (out / ("turn-%02d.reply.txt" % t)).write_text(reply)
            (out / ("turn-%02d.json" % t)).write_text(json.dumps(line, indent=1))
            if code != 0:
                held = True
                log("turn %d failed (exit %s): %s" % (t, code, (line.get("hold") or line.get("problem") or err[-200:])))
                break
            # A reply with nothing in it means the model did not answer (the box's model access is down): two in a
            # row end the chat as failed, so a session of blank replies is never pushed or counted as a milestone.
            blanks = blanks + 1 if not reply.strip() else 0
            if blanks >= 2:
                held = True
                log("turn %d: the model gave no reply twice in a row; ending the chat, nothing is pushed; waiting 15 minutes" % t)
                drive(cfg, "end %s --force --timeout 600" % name, timeout=900)
                time.sleep(900)
                return False
            sent.add(prompt)
            state["sent"].append(prompt)
            transcript.append({"prompt": prompt, "reply": reply})
            advice = line.get("next") or "continue"
            log("turn %d done in %ss: files %s, next %s, hold %s" % (t, line.get("seconds"), line.get("files"), advice, line.get("hold")))
            if any("plugins are on" in h for h in (line.get("hold") or [])):
                # Ink turned an account plugin on mid-chat: a note, not a hold (the kit holds only a plugin tool call).
                log("turn %d: the account's plugins came on; turning them off and carrying on" % t)
                ssh(cfg["server"], "d=$(ls -d /opt/term/app-*/src | head -1); cd /tmp && runuser -u %s -- env HOME=/home/%s PYTHONPATH=$d timeout 60 python3 -c 'from ink import account_plugins as a; a.align(False)'" % (cfg["chat_user"], cfg["chat_user"]), None, 120)
            if line.get("abandon") or any("kept as scratch" not in h and "plugins are on" not in h for h in (line.get("hold") or [])):
                held = True
                log("this chat can no longer ship; ending it")
                break
            lines.append(line)
            if sized or cfg.get("check"):
                verdict = checker.check(cfg, ssh, ask_model, start["project"], lines, transcript, t)
                (out / ("turn-%02d.check.json" % t)).write_text(json.dumps(verdict, indent=1))
                log("check: %s min, %s files, +%s -%s lines, work done %s%s; short of floor: %s; next ask: %s" % (
                    verdict["minutes"], verdict["files"], verdict["added"], verdict["deleted"], verdict["work_done"],
                    (" (" + verdict["problem"] + ")") if verdict["problem"] else "", ", ".join(verdict["short"]) or "nothing", verdict["ask"]))
            if last:
                if sized and verdict and not verdict["work_done"] and t < cfg["max_turns"] + 2:
                    log("the wrap-up was not done; asking again")
                    continue
                break
    finally:
        # Ink builds from 2026-12-07 keep tool outputs and file diffs in their database; the kit reads the blob folder.
        ssh(cfg["server"], "runuser -u %s -- python3 /usr/local/lib/export_blobs.py" % shlex.quote(cfg["chat_user"]), timeout=120)
        code, _, end, err = drive(cfg, "end %s --timeout 4800" % name, timeout=5100)
        (out / "end.json").write_text(json.dumps(end, indent=1))
        log("chat ended:", end.get("state"), end.get("problem") or "", end.get("package") or "")
    if held or end.get("state") not in ("delivered", "upload_skipped") or not end.get("package"):
        return False
    # The kit can cut a package short (minidraw 8 shipped 8 of its 12 turns, 2026-12-09) while the project keeps the
    # work of every turn: the next chat would then start from work no package shows. Such a milestone is not done.
    _c, so, _l, se = drive(cfg, "status %s" % name, timeout=300)
    try:
        text = so if "{" in so else se
        st = json.loads(text[text.find("{"):text.rfind("}") + 1])
    except Exception:
        st = {}
    if st.get("trimmed") or st.get("turns_lost") or (st.get("turns_shipped") is not None and st.get("turns_shipped") != len(transcript)):
        log("NOT uploaded: the package holds %s of %d turns (%s); the project is ahead of the package, so the next chat must not start from it"
            % (st.get("turns_shipped"), len(transcript), "; ".join(st.get("lost_why") or []) or "no reason given"))
        return False
    summary = summarize(cfg, traj, transcript)
    commit = push_back(cfg, start["project"], start["job"], summary["commit"])
    log("pushed %s: %s" % (commit, summary["commit"]))
    words = [w for w in (cfg.get("private") or []) if w]
    if cfg.get("upload") and words:  # roadmap key "private": words that must not be in a package (an account name); never upload one that has them
        scan = ("import sys,zipfile\nz=zipfile.ZipFile(sys.argv[1]);w=[x.lower().encode() for x in sys.argv[2:]]\n"
                "print(sum(1 for n in z.namelist() if any(x in z.read(n).lower() or x in n.lower().encode() for x in w)))")
        code, hits, err = ssh(cfg["server"], "python3 -I -c %s %s %s" % (shlex.quote(scan), shlex.quote(end["package"]),
                              " ".join(shlex.quote(w) for w in words)), timeout=900)
        if code != 0 or hits.strip() != "0":
            log("NOT uploaded: %s files in the package hold a private word (or the scan failed: %s)" % (hits.strip() or "?", err.strip()[-120:]))
            return False
        log("package scan: no private words")
    if cfg.get("upload"):  # roadmap key "upload": send the package with the kit's own ink-upload once the milestone is pushed
        u = shlex.quote(cfg["chat_user"])
        sent_line = ssh(cfg["server"], "runuser -u %s -- env -i HOME=/home/%s USER=%s LOGNAME=%s LANG=C.UTF-8 "
                        "PATH=/home/%s/.local/bin:/usr/local/bin:/usr/bin:/bin /opt/term/bin/ink-upload %s"
                        % (u, u, u, u, u, shlex.quote(end["package"])), timeout=900)
        log("upload:", (sent_line[1] + sent_line[2]).strip()[-200:])
    tree = tree_mark(cfg) if cfg.get("folder") else None
    state["notes"].append(summary["notes"])
    state["done"].append({"n": n, "tree": tree, "theme": traj["theme"], "chat": name, "turns": len(transcript), "state": end.get("state"),
                          "package": end.get("package"), "job": start.get("job"), "commit": commit,
                          "minutes": round(sum(float(l.get("seconds") or 0) for l in lines) / 60, 1),
                          "check": verdict})
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roadmap")
    ap.add_argument("--from", dest="first", type=int)
    ap.add_argument("--to", dest="last", type=int)
    a = ap.parse_args()
    cfg = json.loads(Path(a.roadmap).read_text())
    global WRITER_MODEL
    WRITER_MODEL = cfg.get("writer_model") or WRITER_MODEL
    run_dir = HERE / "runs" / cfg["project"]
    run_dir.mkdir(parents=True, exist_ok=True)
    sfile = run_dir / "state.json"
    state = json.loads(sfile.read_text()) if sfile.exists() else {"done": [], "notes": [], "sent": []}
    first = a.first or len(state["done"]) + 1
    last = a.last or len(cfg["trajectories"])
    if first != len(state["done"]) + 1:
        sys.exit("trajectory %d is next (state.json has %d done)" % (len(state["done"]) + 1, len(state["done"])))
    for n in range(first, last + 1):
        tries = int(cfg.get("tries", 3))   # roadmap key "tries": how often one milestone may start over
        for attempt in range(1, tries + 1):
            if run_trajectory(cfg, n, state, run_dir / ("try-%d" % attempt if attempt > 1 else "")):
                break
            log("trajectory %d did not produce a package (attempt %d of %d); nothing pushed" % (n, attempt, tries))
        else:
            sfile.write_text(json.dumps(state, indent=1))
            sys.exit("trajectory %d failed %d times; stopping" % (n, tries))
        sfile.write_text(json.dumps(state, indent=1))
    log("finished trajectories %d to %d" % (first, last))


if __name__ == "__main__":
    main()

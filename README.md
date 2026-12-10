# ink-pipeline

Runs a green-field project through Ink as ten recorded chats, one per milestone, with no person in the loop.

## Parts

| File | What it does |
|---|---|
| `overlord.py` | Places projects on machines (`fleet.json`), writes one config per project and starts a watcher for each. |
| `watch.sh` | Keeps one project going: restarts its pipeline after a crash (up to six times) and runs `recover.py` first. |
| `pipeline.py` | The orchestrator. For each milestone: starts a chat, writes each prompt with one model call in the user's voice, sends it through the driver on the box, waits, checks the reply, ends the chat, pushes the code and uploads the package. |
| `checker.py` | After every turn: measures time, files and lines against the session's floor and ceiling, and has a model judge whether the reply did what was asked. Its verdict picks the next prompt: carry on, fix, or wrap up. |
| `recover.py` | Pushes a milestone whose chat was packaged but never pushed. Refuses an incomplete package. |
| `release_stuck.sh` | Every 2 minutes: asks the recorder to save a turn that has waited over 8 minutes on a background job. |
| `reload_once.sh` | Restarts one project's pipeline right after its current milestone is saved, to pick up new code. |
| `watch_all.sh` | Returns on a new failure line in any run log, or after five more milestones. |
| `upload_done.sh` | Uploads packages of milestones that finished with uploads off. |
| `roadmap.example.json` | The shape of one project's plan: repository, model, session floor and ceiling, and its ten milestones with their goals. Copy it to `roadmap-<project>.json` per project; those files are not kept here. |
| `fleet.example.json` | Machines, personas and projects for the overlord. Copy to `fleet.json`. |
| `page/` | Builds the session viewer page from finished packages. |

## Needs

- The `claude` command line tool on the machine that runs the pipeline (prompts and checks are written with `claude -p`).
- SSH as root to each Ink box, with the passive recording kit and its driver at `/root/drive.py`. The kit and the driver are not in this repository.
- `gh`/`git` access to the project repositories.

## Run

    cp fleet.example.json fleet.json     # put the real addresses in
    python3 overlord.py run

Server addresses in this repository are placeholders (`*.example`).

## Roadmap keys worth knowing

- `floor` / `ceiling`: minutes, files and lines a session must reach, and the minutes it must not pass.
- `min_turns` / `max_turns`: working turns before a wrap-up is allowed, and the hard cap.
- `ask`: `"small"` for one small ask per prompt; leave out for whole-feature prompts.
- `upload`: upload the package after the push.
- `folder`: an absolute path on the box. Every milestone is then a session in that one folder (the kit's `TERM_SAME_FOLDER` mode): nothing is cloned, `repo` is not needed and nothing goes to GitHub. `total` is the number of milestones in the whole project, so the last one is marked as the last session.
- `push`: `true` to push each milestone's commit to `repo`. Off by default: the commit stays in the local copy.
- `private`: a list of words that must not appear in a package (an account name, say). A package that holds one is not uploaded.
- `tries`: attempts per milestone inside one pipeline start.

Two checks run on their own. Every drafted user message is read against the assistant's last replies and redrafted if the user claims to have seen or tried something themselves, or reports a fault the assistant never showed. In folder mode the project's folder is fingerprinted when a chat ends and again before the next one starts; if anything changed in between, the next chat is not started.

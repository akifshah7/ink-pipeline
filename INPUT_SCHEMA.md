# Pipeline inputs (what you give the ink pipeline)

Paths are relative to `ink-pipeline/`. Per project you need **one project file**, **a starting folder on the box** and
**a local copy** of it. Everything else is shared setup or produced by the pipeline.

## 1. Project file: `roadmap-<project>.json` (one JSON file per product)

The whole brief: what the product is, who the user is, where it runs, how big a session must be, and the milestones.
One milestone is one chat. The simulated user reads it; the model under test never sees it.

**The product and the user**

| Key | Needed | What it holds |
|---|---|---|
| `project` | yes | Short name. Names the run folder `runs/<project>/`. |
| `about` | yes | Who the user is and what they are building, written as the user ("I am building…"). Read before every message. Do not name setup files here. |
| `persona` | no | How the user comes across (tone, habits). |
| `empty` | no | What the folder holds before milestone 1, in a few words. Default: "an empty Cargo project that prints its name". |
| `trajectories` | yes | The milestones, in order (table below). |

**One milestone** (an item of `trajectories`)

| Key | Needed | What it holds |
|---|---|---|
| `theme` | yes | Its title, a few words. |
| `goals` | yes | What should exist and work when the session ends. The user covers these over several prompts. |
| `style` | no | How this session goes (for example "a bug round: only fixes, no new features"). |
| `wrap` | no | What the last prompt of this milestone asks for, in place of `default_wrap`. |

**Where it runs**

| Key | Needed | What it holds |
|---|---|---|
| `server` | yes | The box, as `root@host`. The pipeline logs in as root. |
| `chat_user` | yes | The user on the box that owns the chats. |
| `folder` | `folder` or `repo` | Absolute path of the project's folder on the box (section 2). Every milestone is a session in this one folder; nothing is cloned and nothing goes to GitHub. |
| `total` | with `folder` | Number of milestones in the whole project, so the last one is marked as the last session. Default: the length of `trajectories`. |
| `start_tree` | no | Fingerprint of the folder before milestone 1. If set, milestone 1 does not start unless the folder still matches. |
| `repo` | `folder` or `repo` | Git address each chat is cloned from. Only for the older clone-per-chat flow. |
| `local` | yes | Folder on this machine that gets a copy of the project after each milestone (section 3). |
| `marker` | no | A file that proves a folder is the project (for example `CMakeLists.txt`). Default `Cargo.toml`. |
| `chat_prefix` | no | First letters of each chat's name, unique per project. Default `grep`. |
| `model` | no | The model the coding agent uses, for example `anthropic/fable-5-2`. Default: the box's own setting. |
| `writer_model` | no | The model that plays the user and reviews replies. |

**Session size and length**

| Key | Needed | What it holds |
|---|---|---|
| `min_turns` | yes | A session never wraps up before this many prompts. |
| `max_turns` | yes | Most prompts in one session. Up to two more are used only when a wrap-up was rejected. |
| `floor` | no | A session may not wrap up below all of these: `{"minutes": 60, "files": 15, "lines": 800}`. Minutes are agent time. |
| `ceiling` | no | Past this the session wraps up now: `{"minutes": 180}`. |
| `ask` | no | `"small"`: one small ask per prompt. Anything else with a `floor`: one whole feature per prompt. |
| `check` | no | `true` to review each reply even when there is no `floor`. |
| `default_wrap` | yes | What the last prompt of a session asks for. |
| `tries` | no | How often one milestone may start over inside one pipeline start. Default 3. |

**What leaves the box**

| Key | Needed | What it holds |
|---|---|---|
| `upload` | no | `true` to send each finished package with the kit's own uploader. Default off. |
| `private` | no | List of words that must not appear in a package (an account name, say). A package that holds one is not uploaded. |
| `push` | no | `true` to push each milestone's commit from `local` to `repo`. Default off: the commit stays local. |

`roadmap.example.json` is a filled-in example. Started with `python3 pipeline.py roadmap-<project>.json` (add `--to 1`
for a one-milestone trial), or kept alive with `./watch.sh roadmap-<project>.json run-<project>.log`.

## 2. Starting folder: `<folder>` on the box (what the first chat opens in)

The skeleton the project grows from. It is the only thing the model under test is given besides the prompts.

| Item | What it is |
|---|---|
| A build file and one source file | An empty project that builds and prints its name (`CMakeLists.txt` + `src/main.cpp`, or `Cargo.toml` + `src/main.rs`). The build file is the `marker`. |
| `AGENTS.md` | Standing rules for the agent: stay inside the folder, where to build, the box is offline, there is no real screen, clean up before each reply ends. |
| `LIBRARIES.md` | What is installed on the box, since nothing can be downloaded. |
| Assets | Any files the product needs from day one (for example `fonts/` with their licence). Own-work or clearly licensed material only. |
| `README.md`, `.gitignore` | One line on what the project is; ignore rules for build and scratch folders. |
| Git | `git init` and one commit by the chat user, with a placeholder name and email. **No remote.** |

Rules: the folder sits under the chat user's home and is owned by that user; no path part starts with a dot; nothing
in it names a real person or account. Standing rules go in now, because nothing is edited between chats.

## 3. Local copy: `<local>` on this machine

| Item | What it is |
|---|---|
| The same skeleton | A git repository holding the files of section 2. |
| No remote needed | After each milestone the pipeline copies the project back here and commits it, so the code can be read. It is not pushed unless `push` is on. |

## 4. Fleet file: `fleet.json` (only for running several projects at once)

`overlord.py run` gives each project a free box and writes `fleet/<project>.json`: the project file with `server`,
`chat_user` and `persona` filled in. That written file is what `pipeline.py` is started with.

| Key | What it holds |
|---|---|
| `machines[]` | Each box: `name` (a label), `server`, `chat_user`, `slots` (projects it may run at once; 0 keeps it unused). |
| `personas` | Named personas (name → text). |
| `projects[]` | Each project: `roadmap` (its project file), `persona` (a name from `personas`, or the text itself), `to` (run only the first N milestones). |

`fleet.example.json` is a filled-in example.

## 5. Shared setup (set once)

| Thing | What it holds |
|---|---|
| The box | The passive kit and `/root/drive.py` installed, the chat user signed in to Ink, the toolchain the project needs, no internet for the agent. |
| The `claude` command on this machine | Runs the simulated user, the reply review and the check on each drafted prompt. |
| ssh access | This machine can log in to each box as root without a password prompt. |
| `RESUME_CHAT=<chat name>` (environment) | Carry on a chat whose pipeline was stopped, in place of starting a new one. |
| `WRITER_MODEL` (environment) | Same as `writer_model`; the project file wins. |

## Produced by the pipeline (not inputs)

`runs/<project>/`: `state.json` (milestones done, notes carried to the next session, the folder's fingerprint after
each chat), and per milestone `traj-NN/` with `start.json`, `end.json` and per prompt `turn-NN.prompt.txt`,
`turn-NN.reply.txt`, `turn-NN.json` (time, files, the kit's hints) and `turn-NN.check.json` (the checker's verdict).
`run-<project>.log` (the run's log), `fleet/<project>.json` and `report.md` (from the overlord), and on the box the
session packages (`*.zip`), which are uploaded when `upload` is on.

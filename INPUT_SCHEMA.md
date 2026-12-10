# Pipeline input

The pipeline takes **one JSON file per project** (a "roadmap"). It says what the project is, who the user is, where
it runs, how big a session must be, and the list of milestones. One milestone is one chat.

```
python3 pipeline.py roadmap-myproject.json            # run every milestone that is left
python3 pipeline.py roadmap-myproject.json --to 1     # stop after milestone 1
./watch.sh roadmap-myproject.json run-myproject.log   # the same, restarted if it stops
```

Everything else the pipeline uses (prompts, replies, state) it writes itself under `runs/<project>/`.

## The project file

### The project

| Key | Type | Needed | What it is |
|---|---|---|---|
| `project` | text | yes | Short name. Names the run folder `runs/<project>/`. |
| `about` | text | yes | Who the user is and what they are building, written as the user ("I am building…"). The simulated user reads this before every message. Do not name setup files here. |
| `persona` | text | no | How the user comes across (tone, habits). |
| `empty` | text | no | What the repo holds before milestone 1, in a few words. Default: "an empty Cargo project that prints its name". |
| `trajectories` | list | yes | The milestones, in order. See below. |

### Where it runs

| Key | Type | Needed | What it is |
|---|---|---|---|
| `server` | text | yes | The box, as `root@host`. The pipeline logs in as root. |
| `chat_user` | text | yes | The user on the box that owns the chats. |
| `folder` | text | one of `folder` / `repo` | Absolute path of the project's folder on the box, under the chat user's home. Every milestone is a session in this one folder. Nothing is cloned and nothing goes to GitHub. |
| `total` | number | with `folder` | Number of milestones in the whole project, so the last one is marked as the last session. Default: the length of `trajectories`. |
| `start_tree` | text | no | Fingerprint of the folder before milestone 1. If set, milestone 1 does not start unless the folder still matches it. |
| `repo` | text | one of `folder` / `repo` | Git address each chat is cloned from. Only for the older clone-per-chat flow. |
| `local` | text | yes | Folder on this machine that gets a copy of the project after each milestone, as a git commit. |
| `marker` | text | no | A file that proves a folder is the project (for example `CMakeLists.txt`). Default `Cargo.toml`. |
| `chat_prefix` | text | no | First letters of each chat's name. Default `grep`. |
| `model` | text | no | The model the coding agent uses, for example `anthropic/fable-5-2`. Default: the box's own setting. |
| `writer_model` | text | no | The model that plays the user and reviews replies. |

### Session size and length

| Key | Type | Needed | What it is |
|---|---|---|---|
| `min_turns` | number | yes | A session never wraps up before this many prompts. |
| `max_turns` | number | yes | Most prompts in one session. Up to two more are used only when a wrap-up was rejected. |
| `floor` | object | no | A session may not wrap up below all of these: `{"minutes": 60, "files": 15, "lines": 800}`. Minutes are agent time. |
| `ceiling` | object | no | Past this the session wraps up now: `{"minutes": 180}`. |
| `ask` | text | no | `"small"`: one small ask per prompt. Anything else with a `floor`: one whole feature per prompt. |
| `check` | true/false | no | Review each reply even when there is no `floor`. |
| `default_wrap` | text | yes | What the last prompt of a session asks for, when the milestone has no `wrap` of its own. |
| `tries` | number | no | How often one milestone may start over inside one pipeline start. Default 3. |

### What leaves the box

| Key | Type | Needed | What it is |
|---|---|---|---|
| `upload` | true/false | no | Send each finished package with the kit's own uploader. Default off. |
| `private` | list of text | no | Words that must not appear in a package (an account name, say). A package that holds one is not uploaded. |
| `push` | true/false | no | Push each milestone's commit from `local` to `repo`. Default off: the commit stays local. |

### One milestone (an item of `trajectories`)

| Key | Type | Needed | What it is |
|---|---|---|---|
| `theme` | text | yes | Its title, a few words. |
| `goals` | text | yes | What should exist and work when the session ends. The user covers these over several prompts. |
| `style` | text | no | How this session goes (for example "this is a bug round: only fixes, no new features"). |
| `wrap` | text | no | What the last prompt asks for in this milestone, in place of `default_wrap`. |

## Example

```json
{
 "project": "myeditor",
 "about": "myeditor is a native text editor in C++ which I am building for the notes I write every day. I work offline, so nothing can be installed or downloaded.",
 "persona": "an experienced engineer who writes short direct messages in lower case",
 "empty": "an empty CMake project that prints its name",

 "server": "root@box.example",
 "chat_user": "mae",
 "folder": "/home/mae/code/myeditor",
 "total": 10,
 "local": "~/Desktop/myeditor",
 "marker": "CMakeLists.txt",
 "chat_prefix": "edi",
 "model": "anthropic/fable-5-2",
 "writer_model": "claude-opus-5-5",

 "min_turns": 4,
 "max_turns": 12,
 "floor": {"minutes": 60, "files": 15, "lines": 800},
 "ceiling": {"minutes": 180},
 "ask": "small",
 "default_wrap": "run all the tests and fix anything failing, tick off what is done in FEATURES.md, add an entry to CHANGELOG.md, and give you a short summary",
 "tries": 1,

 "upload": true,
 "private": ["my-account-name"],
 "push": false,

 "trajectories": [
  {"theme": "A window you can type in",
   "goals": "A real window that works as an editor: typing, a caret, selection, word wrap, scrolling. Also a short DESIGN.md and a FEATURES.md checklist.",
   "style": "Say in two or three sentences what you want the product to be, then go straight to building."},
  {"theme": "Files",
   "goals": "Open and save, a recent files list, a warning before closing unsaved work."}
 ]
}
```

## What must exist before the first run

The file is not the only input. The pipeline expects these to be in place:

- **The folder on the box** (`folder`): the starting skeleton, owned by the chat user, with `git init` and one
  commit, no remote. Standing rules for the agent go in its `AGENTS.md` now; nothing is edited between chats.
- **The local copy** (`local`): a git repository on this machine holding the same skeleton.
- **The box itself**: the passive kit and `/root/drive.py` installed, and the chat user signed in.
- **The `claude` command** on this machine, which runs the simulated user and the reviews.

## Running several projects (`fleet.json`)

`overlord.py run` reads `fleet.json`, gives each project a free box, and writes `fleet/<project>.json`: the roadmap
with `server`, `chat_user` and `persona` filled in. That written file is what `pipeline.py` is started with.

```json
{
 "machines": [{"name": "quartz", "server": "root@box.example", "chat_user": "mae", "slots": 1}],
 "personas": {"asha": "careful, asks to see things working"},
 "projects": [{"roadmap": "roadmap-myeditor.json", "persona": "asha", "to": 1}]
}
```

| Key | What it is |
|---|---|
| `machines[].name` | A label for the box. |
| `machines[].server`, `chat_user` | Copied into the project file. |
| `machines[].slots` | How many projects may run on the box at once. 0 keeps it unused. |
| `personas` | Named personas; a project picks one by name. |
| `projects[].roadmap` | The project file. |
| `projects[].persona` | A name from `personas`, or the persona text itself. |
| `projects[].to` | Run only the first N milestones (a trial). |

## Environment variables

| Name | What it does |
|---|---|
| `RESUME_CHAT=<chat name>` | Carry on a chat whose pipeline was stopped, in place of starting a new one. |
| `WRITER_MODEL` | Same as `writer_model`; the file wins. |

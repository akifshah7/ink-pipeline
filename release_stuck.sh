#!/bin/bash
# Every 2 minutes: a chat whose turn has waited over 8 minutes on a background job the agent left running
# (gate state "task") is asked to save the turn without it (drive.py release). Logs to release.log.
cd "$(dirname "$0")"
BOXES=("delta.example eve minidraw" "violet.example kit minicad" "tangle.example leo minipdf"
       "bluff.example liv minicode" "quartz.example mae miniterm")
while pgrep -f "overlord.py run" >/dev/null; do
  for b in "${BOXES[@]}"; do
    set -- $b
    chat=$(grep -o "starting chat [a-z]*" run-$3.log | tail -1 | cut -d" " -f3)
    [ -n "$chat" ] || continue
    out=$(ssh -o ConnectTimeout=15 -o BatchMode=yes root@$1 "python3 - $2 $chat" 2>&1 <<'EOF'
import glob, json, os, subprocess, sys, time, calendar
user, chat = sys.argv[1:3]
uid = subprocess.run(["id", "-u", user], capture_output=True, text=True).stdout.strip()
jobs = sorted(glob.glob("/var/tmp/.term-%s/jobs/job.*" % uid), key=os.path.getmtime)
if not jobs:
    sys.exit()
job = jobs[-1]
try:
    state = json.load(open(job + "/status.json")).get("state")
except Exception:
    sys.exit()
if state != "task":
    sys.exit()
since = None
for line in open(job + "/gate.log", errors="replace"):
    if " title: ink task " in line:
        since = line.split()[0]
    elif " title: ink turn " in line:
        since = None
if not since:
    sys.exit()
age = time.time() - calendar.timegm(time.strptime(since, "%Y-%m-%dT%H:%M:%SZ"))
if age > 480:
    subprocess.run(["setsid", "-w", "setpriv", "--clear-groups", "python3", "/root/drive.py", "--as", user,
                    "release", chat], capture_output=True)
    print("released %s after %d min in task" % (chat, age // 60))
EOF
)
    [ -n "$out" ] && echo "$(date +%H:%M:%S) $3: $out" >> release.log
  done
  sleep 120
done

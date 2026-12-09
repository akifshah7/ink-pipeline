#!/bin/bash
# reload_once.sh PROJECT SERVER USER: once, right after the project's current milestone is saved, stop its pipeline so
# watch.sh starts it again with the current checker.py. The watcher is paused meanwhile, and the chat the old pipeline
# was just starting is closed first, so two chats never run together.
cd "$(dirname "$0")"
p=$1; server=$2; user=$3
n() { python3 -c "import json;print(len(json.load(open('runs/$p/state.json'))['done']))"; }
was=$(n)
while [ "$(n)" = "$was" ]; do sleep 1; done
w=$(pgrep -f "watch.sh fleet/$p.json")
kill -STOP $w
pkill -f "pipeline.py fleet/$p.json"
sleep 120
chat=$(grep -o "starting chat [a-z]*" run-$p.log | tail -1 | cut -d" " -f3)
out=$(ssh -o ConnectTimeout=15 root@$server "setsid -w setpriv --clear-groups python3 /root/drive.py --as $user end $chat --force --timeout 500" 2>&1 | tail -c 160)
echo "$(date +%H:%M:%S) $p: pipeline stopped after milestone $(n) to reload the checker; closed $chat: $out" >> release.log
kill -CONT $w

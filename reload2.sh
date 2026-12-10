#!/bin/bash
# reload2.sh PROJECT SERVER USER: like reload_once.sh, but starts a fresh watch.sh afterwards, so the restart count
# begins again (for a project whose watcher is at its limit of 6 starts).
cd "$(dirname "$0")"
p=$1; server=$2; user=$3
n() { python3 -c "import json;print(len(json.load(open('runs/$p/state.json'))['done']))"; }
was=$(n)
while [ "$(n)" = "$was" ]; do sleep 1; done
pkill -f "watch.sh fleet/$p.json"
pkill -f "pipeline.py fleet/$p.json"
sleep 120
chat=$(grep -o "starting chat [a-z]*" run-$p.log | tail -1 | cut -d" " -f3)
out=$(ssh -o ConnectTimeout=15 root@$server "setsid -w setpriv --clear-groups python3 /root/drive.py --as $user end $chat --force --timeout 500" 2>&1 | tail -c 160)
echo "$(date +%H:%M:%S) $p: pipeline and watcher restarted after milestone $(n); closed $chat: $out" >> release.log
nohup ./watch.sh fleet/$p.json run-$p.log >/dev/null 2>&1 &

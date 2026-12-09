#!/bin/bash
# watch.sh ROADMAP LOG: keep one project's run going. When its pipeline is not running, push any packaged but
# unpushed milestone (recover.py), then start the pipeline again, until all milestones are done or 6 restarts.
cd ~/Desktop/ink-pipeline
ROADMAP="$1"; LOG="$2"; restarts=0
project=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['project'])" "$ROADMAP")
count() { python3 -c "import json,sys; print(len(json.load(open(sys.argv[1]))['done']))" "runs/$project/state.json" 2>/dev/null || echo 0; }
total=$(python3 -c "import json,sys; print(len(json.load(open(sys.argv[1]))['trajectories']))" "$ROADMAP")
while true; do
  if pgrep -f "pipeline.py $ROADMAP" >/dev/null; then sleep 20; continue; fi
  [ "$(count)" -ge "$total" ] && { echo "$(date +%H:%M:%S) all $total milestones done" >> "$LOG"; exit 0; }
  restarts=$((restarts + 1)); [ $restarts -gt 6 ] && { echo "$(date +%H:%M:%S) watch: too many restarts; stopping" >> "$LOG"; exit 1; }
  python3 recover.py "$ROADMAP" >> "$LOG" 2>&1
  [ "$(count)" -ge "$total" ] && continue
  echo "$(date +%H:%M:%S) watch: starting the pipeline (start $restarts)" >> "$LOG"
  nohup python3 pipeline.py "$ROADMAP" >> "$LOG" 2>&1 < /dev/null &
  sleep 30
done

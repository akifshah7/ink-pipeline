#!/bin/bash
# watch_all.sh: return when any project's log shows a new failure line, a milestone count changes by 5 in total, or the overlord ends.
cd ~/Desktop/ink-pipeline
P="minidraw minicad minipdf minicode miniterm folio"
bad() { cat $(for p in $P; do echo run-$p.log; done) 2>/dev/null | grep -cE "did not produce|chat ended: held|Traceback|RuntimeError|start failed|turn [0-9]+ failed|too many restarts|upload: .*(failed|skipped)"; }
done_n() { for p in $P; do python3 -c "import json;print(len(json.load(open('runs/$p/state.json'))['done']))" 2>/dev/null || echo 0; done | paste -sd+ - | bc; }
b0=$(bad); d0=$(done_n); n=0
while [ $n -lt 1000 ]; do
  [ "$(bad)" != "$b0" ] && { echo "NEW FAILURE LINE"; break; }
  [ $(( $(done_n) - d0 )) -ge 1 ] && { echo "a milestone finished"; break; }
  pgrep -f "overlord.py run" >/dev/null || { echo "overlord ended"; break; }
  sleep 30; n=$((n+1))
done
date +%H:%M
for p in $P; do echo "== $p: $(python3 -c "import json;d=json.load(open('runs/$p/state.json'))['done'];print(len(d),'done;',' '.join('%s:%smin'%(x['n'],x['minutes']) for x in d))" 2>/dev/null)"; grep -E "did not produce|held|Traceback|RuntimeError|failed|too many|upload:" run-$p.log | tail -3 | cut -c1-220; done
tail -6 upload.log

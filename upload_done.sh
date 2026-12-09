#!/bin/bash
# upload_done.sh "project:ip:user" ...: when a project's run log shows its milestone pushed, send that chat's package with the
# kit's own ink-upload (the pipeline starts chats with uploads off, so nothing goes out before the push).
cd ~/Desktop/ink-pipeline
left="$*"; n=0
while [ -n "$left" ] && [ $n -lt 400 ]; do
  next=""
  for e in $left; do
    IFS=: read p ip u <<< "$e"
    z=$(grep -E "^[0-9:]+ chat ended: upload_skipped +/" run-$p.log | tail -1 | grep -oE "/var/tmp/[^ ]+\.zip")
    if grep -qE "^[0-9:]+ pushed " run-$p.log && [ -n "$z" ]; then
      r=$(ssh root@$ip "runuser -u $u -- env -i HOME=/home/$u USER=$u LOGNAME=$u LANG=C.UTF-8 PATH=/home/$u/.local/bin:/usr/local/bin:/usr/bin:/bin /opt/term/bin/ink-upload $z" 2>&1 | tail -1)
      echo "$(date +%H:%M:%S) $p: $r" >> upload.log
    elif grep -qE "chat ended: held|watch: too many" run-$p.log; then
      echo "$(date +%H:%M:%S) $p: not uploaded (held or stopped)" >> upload.log
    else next="$next $e"; fi
  done
  left="${next# }"; [ -n "$left" ] && sleep 30; n=$((n+1))
done
cat upload.log

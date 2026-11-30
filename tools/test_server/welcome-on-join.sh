#!/usr/bin/env bash
# Waits (up to 30 minutes) for the first player on the test server, whatever the name, then makes them
# admin and gives them two full fuel cans over RCON. A connected player is not in the world until the
# character is made and loaded ("No such user" until then), so the cans are retried until they land.
#   PZ_SERVER_ROOT=/c/PZServerTest bash tools/test_server/welcome-on-join.sh
ROOT="${PZ_SERVER_ROOT:-/c/PZServerTest}"
ADMIN=""
for i in $(seq 1 600); do
    WHO=$(python "$ROOT/rcon.py" "players" 2>/dev/null | tr -d '\r' | sed -n 's/^-//p' | head -1)
    if [ -n "$WHO" ]; then
        [ -z "$ADMIN" ] && python "$ROOT/rcon.py" "setaccesslevel \"$WHO\" admin" && ADMIN=1
        R=$(python "$ROOT/rcon.py" "additem \"$WHO\" Base.PetrolCan 1" 2>&1 | head -1)
        case "$R" in *"No such user"*) ;; *) echo "welcomed $WHO: $R"; exit 0 ;; esac
    fi
    sleep 3
done
echo "nobody in the world after 30 minutes"

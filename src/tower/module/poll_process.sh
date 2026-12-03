



# this doesn't actually work since its not in the right working directory
loop_time=5

while true; do python -m src.tower.airport answer-requests; sleep loop_time; done



while true; do
  # your command here
  sleep loop_time
done

# ### Fixed cadence (compensates for command runtime):
# that's actually preety useful / notable

interval=5
while true; do
  start=$SECONDS
  python -m src.tower.airport answer-requests
  elapsed=$((SECONDS - start))
  sleep $((interval > elapsed ? interval - elapsed : 0))
done

# ###

interval="${1:-5}"   # use $1 if given, otherwise default to 5s
cmd="${2:-echo ping}" # use $2 if given, otherwise default to "echo ping"

while true; do
  bash -lc "$cmd"
  sleep "$interval"
done

# runs with: ./loop.sh -i 10 -c "curl -sf https://example.com/health"

# ###
#!/usr/bin/env bash

interval=5
cmd="echo ping"

while [[ $# -gt 0 ]]; do
  case "$1" in
    -i|--interval) interval="$2"; shift 2 ;;
    -c|--command)  cmd="$2"; shift 2 ;;
    *) echo "Unknown flag: $1" >&2; exit 1 ;;
  esac
done

while true; do
  bash -lc "$cmd"
  sleep "$interval"
done

# runs with: ./loop.sh --interval 10 --command "echo still alive"
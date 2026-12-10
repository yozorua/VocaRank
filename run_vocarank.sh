#!/bin/bash
# VocaRank manual commands. The scheduled jobs run in the worker (vocarank-worker service,
# schedule in vocarank/jobs/schedule.py); these commands are for running something by hand.
#
#   ./run_vocarank.sh views all|popular        run the job now (worker runner: same lock, recorded in job_runs)
#   ./run_vocarank.sh rankings                 rankings cache, now (worker runner)
#   ./run_vocarank.sh vocaloid-stats           statistics cache, now (worker runner)
#   ./run_vocarank.sh artist-stats             per-artist totals, now (worker runner)
#   ./run_vocarank.sh views-song <id>          fetch the view counts of one song
#   ./run_vocarank.sh import-dump [args]       VocaDB dump import (e.g. --download --only-if-new, --dry-run)
#   ./run_vocarank.sh export-users [args]      list users
#
# Output goes to the terminal. The old VocaDB jobs (fetch-new, update-existing) were removed:
# they caused the VocaDB block. VocaDB is synced by vocarank.sources.vocadb.sync only.

cd "$(dirname "$0")" || exit 1
PY=/usr/bin/python3

case "$1" in
    views)
        case "${2:-all}" in
            all)     exec $PY -u -m vocarank.worker --run views-all ;;
            popular) exec $PY -u -m vocarank.worker --run views-popular ;;
            *)       echo "Usage: $0 views all|popular"; exit 1 ;;
        esac ;;
    rankings)       exec $PY -u -m vocarank.worker --run rankings ;;
    vocaloid-stats) exec $PY -u -m vocarank.worker --run vocaloid-stats ;;
    artist-stats)   exec $PY -u -m vocarank.worker --run artist-stats ;;
    views-song)
        [ -n "$2" ] || { echo "Usage: $0 views-song <song id>"; exit 1; }
        exec $PY -u -m scripts.fetch_views --id "$2" ;;
    import-dump)    shift; exec $PY -u -m scripts.import_dump "$@" ;;
    export-users)   shift; exec $PY -u -m scripts.export_users "$@" ;;
    *)
        echo "Usage: $0 {views all|popular|rankings|vocaloid-stats|artist-stats|views-song <id>|import-dump|export-users}"
        exit 1 ;;
esac

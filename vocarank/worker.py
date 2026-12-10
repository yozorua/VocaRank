"""VocaRank worker: runs the scheduled jobs (replaces the crontab).

    python3 -m vocarank.worker              # run forever (the vocarank-worker systemd service)
    python3 -m vocarank.worker --list       # show the schedule and each job's last run
    python3 -m vocarank.worker --run NAME   # run one job now, in the foreground (same lock and job_runs)

Every minute, each enabled job whose cron expression matches starts in its own thread, so a
long job (views-all, ~2 h) never delays the others. Missed runs (worker stopped) are not
caught up. On SIGTERM the worker stops scheduling, terminates running jobs and exits.
"""
import argparse
import signal
import sys
import threading
import time
from datetime import datetime, timedelta

import psycopg2

from vocarank import config
from vocarank.jobs.runner import log, run_job, stop_all
from vocarank.jobs.schedule import JOBS, JOBS_BY_NAME

_stop = threading.Event()


def _on_signal(signum, frame):
    log('worker', f"signal {signum}: stopping")
    _stop.set()


def serve():
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    enabled = [j for j in JOBS if j.enabled]
    log('worker', "started; jobs: " + ", ".join(f"{j.name} [{j.cron}]" for j in enabled))
    threads = []
    next_minute = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=1)
    while not _stop.is_set():
        wait = (next_minute - datetime.now()).total_seconds()
        if wait > 0 and _stop.wait(wait):
            break
        tick, next_minute = next_minute, next_minute + timedelta(minutes=1)
        if (datetime.now() - tick).total_seconds() > 50:
            log('worker', f"clock jumped past {tick:%H:%M}; resyncing")
            next_minute = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=1)
            continue
        for job in enabled:
            if job.schedule.matches(tick):
                t = threading.Thread(target=_safe_run, args=(job,), name=job.name, daemon=True)
                t.start()
                threads.append(t)
        threads = [t for t in threads if t.is_alive()]
    stop_all('worker stopping')
    for t in threads:
        t.join(timeout=40)
    log('worker', "stopped")


def _safe_run(job):
    try:
        run_job(job)
    except Exception as e:   # the worker must survive any job failure (DB down, bad command, ...)
        log(job.name, f"runner error: {e!r}")


def list_jobs():
    conn = psycopg2.connect(config.DATABASE_URL)
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()
    print(f"{'job':<16}{'enabled':<9}{'schedule':<20}{'timeout':<9}last run")
    for job in JOBS:
        cur.execute("""SELECT status, started_at, finished_at, counts->>'duration_s'
                       FROM job_runs WHERE job = %s ORDER BY started_at DESC LIMIT 1""", (job.name,))
        row = cur.fetchone()
        last = f"{row[0]} at {row[1]:%Y-%m-%d %H:%M} ({row[3] or '-'} s)" if row else "never"
        print(f"{job.name:<16}{'yes' if job.enabled else 'no':<9}{job.cron:<20}{job.timeout_s // 60:>4} min  {last}")
        if job.note:
            print(f"{'':<16}{job.note}")
    conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--list', action='store_true', help='show the schedule and last runs')
    parser.add_argument('--run', metavar='NAME', help='run one job now, in the foreground')
    args = parser.parse_args()
    if args.list:
        list_jobs()
    elif args.run:
        job = JOBS_BY_NAME.get(args.run)
        if job is None:
            sys.exit(f"unknown job {args.run!r}; jobs: {', '.join(JOBS_BY_NAME)}")
        signal.signal(signal.SIGTERM, lambda s, f: stop_all('interrupted'))
        signal.signal(signal.SIGINT, lambda s, f: stop_all('interrupted'))
        status = run_job(job, trigger='manual')
        sys.exit(0 if status in ('succeeded', 'skipped') else 1)
    else:
        serve()


if __name__ == '__main__':
    main()

"""Run one job: never twice at once, never forever, always recorded.

  * A PostgreSQL advisory lock per job name: if the job is already running (in this worker,
    a second worker, or a manual `--run`), the new run is recorded as 'skipped'.
  * The lock lives on its own autocommit connection, so no transaction stays open while the
    job runs (a long transaction would block vacuum).
  * A timeout per job: the subprocess is terminated (then killed) and the run marked 'failed'.
  * job_runs gets one row per run: status, exit code, duration, and the output tail on failure.
"""
import collections
import json
import os
import signal
import subprocess
import threading
import time
from datetime import datetime, timezone

import psycopg2

from vocarank import config
from vocarank.jobs.schedule import Job

REPO_ROOT = str(config.REPO_ROOT)
_running = {}                     # job name -> Popen, for shutdown
_running_lock = threading.Lock()


def log(job: str, message: str):
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"[{now}] [{job}] {message}", flush=True)


def _connect():
    conn = psycopg2.connect(config.DATABASE_URL)
    conn.autocommit = True
    return conn


def run_job(job: Job, trigger: str = 'schedule') -> str:
    """Run `job` to completion. Returns the final status."""
    conn = _connect()
    cur = conn.cursor()
    try:
        cur.execute("SELECT pg_try_advisory_lock(hashtext(%s))", (f"vocarank.job.{job.name}",))
        if not cur.fetchone()[0]:
            cur.execute("""INSERT INTO job_runs (job, status, finished_at, counts)
                           VALUES (%s, 'skipped', now(), %s)""",
                        (job.name, json.dumps({'reason': 'already running', 'trigger': trigger})))
            log(job.name, "already running: skipped")
            return 'skipped'
        cur.execute("INSERT INTO job_runs (job, status, counts) VALUES (%s, 'running', %s) RETURNING id",
                    (job.name, json.dumps({'trigger': trigger})))
        run_id = cur.fetchone()[0]
        log(job.name, f"start (run {run_id}): {' '.join(job.command)}")

        started = time.monotonic()
        tail = collections.deque(maxlen=60)
        proc = subprocess.Popen(job.command, cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1, start_new_session=True,
                                env={**os.environ, 'PYTHONUNBUFFERED': '1'})
        with _running_lock:
            _running[job.name] = proc
        timer = threading.Timer(job.timeout_s, _stop, args=(job.name, proc, 'timeout'))
        timer.daemon = True
        timer.start()
        try:
            for line in proc.stdout:
                line = line.rstrip('\n')
                tail.append(line)
                print(f"[{job.name}] {line}", flush=True)
            proc.wait()
        finally:
            timer.cancel()
            with _running_lock:
                _running.pop(job.name, None)

        duration = round(time.monotonic() - started, 1)
        stopped = getattr(proc, 'stopped_reason', None)
        status = 'succeeded' if proc.returncode == 0 and not stopped else 'failed'
        error = None
        if status == 'failed':
            reason = f"stopped: {stopped}" if stopped else f"exit code {proc.returncode}"
            error = reason + "\n" + "\n".join(tail)
        cur.execute("""UPDATE job_runs SET status = %s, finished_at = now(), error = %s,
                       counts = counts || %s WHERE id = %s""",
                    (status, error, json.dumps({'exit_code': proc.returncode, 'duration_s': duration}), run_id))
        log(job.name, f"{status} in {duration} s (exit code {proc.returncode}"
                      f"{', ' + stopped if stopped else ''})")
        return status
    finally:
        try:
            cur.execute("SELECT pg_advisory_unlock_all()")
        except Exception:
            pass
        conn.close()


def _stop(name: str, proc: subprocess.Popen, reason: str):
    if proc.poll() is not None:
        return
    proc.stopped_reason = reason
    log(name, f"{reason}: terminating")
    try:
        os.killpg(proc.pid, signal.SIGTERM)       # the whole process group (the backup script's pg_dump too)
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def stop_all(reason: str):
    with _running_lock:
        running = list(_running.items())
    for name, proc in running:
        _stop(name, proc, reason)

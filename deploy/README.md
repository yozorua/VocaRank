# Deployment — service autostart

Three systemd units keep VocaRank running and bring it back after a reboot:

| Unit | What it runs | Port |
| --- | --- | --- |
| `vocarank-api.service` | `uvicorn api.main:app` (single worker) | 8000 (localhost only) |
| `vocarank-web.service` | `next start` against the existing `.next` build | 3000 |
| `vocarank-worker.service` | `python3 -m vocarank.worker`: the scheduled jobs (replaces the crontab) | — |

PostgreSQL (`postgresql@16-main`) is a stock system service and already starts at boot.
The data jobs used to be crontab lines; they now run in the worker (schedule in
`vocarank/jobs/schedule.py`: view fetching, rankings cache, statistics cache, daily backup).
Each run is recorded in the `job_runs` table and logged to the journal.

## Install

```bash
sudo cp deploy/vocarank-api.service deploy/vocarank-web.service deploy/vocarank-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vocarank-api vocarank-web vocarank-worker
```

## Operate

```bash
sudo systemctl restart vocarank-api      # after changing api/ code
sudo systemctl restart vocarank-web      # after `cd website && npm run build`
systemctl status vocarank-api vocarank-web
journalctl -u vocarank-api -f
```

The web unit does **not** rebuild the frontend on boot; `npm run build` stays a deliberate
deploy step. Its node path is pinned to the nvm install (`v24.13.1`) — update `ExecStart`
and `PATH` in the unit after an nvm node upgrade.

## Worker (scheduled jobs)

```bash
sudo cp deploy/vocarank-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vocarank-worker

python3 -m vocarank.worker --list          # schedule and each job's last run
python3 -m vocarank.worker --run rankings  # run a job now (same lock: never overlaps a scheduled run)
journalctl -u vocarank-worker -f           # live log of all jobs
sudo systemctl restart vocarank-worker     # after changing vocarank/jobs/schedule.py
```

A job that is already running is skipped (PostgreSQL advisory lock), and a job that runs past
its timeout is terminated; both are visible in `job_runs`. Restarting the worker terminates jobs
that are running at that moment, so restart it between runs (e.g. at :30).

import time
import json
import re
import urllib.request
import urllib.parse
import urllib.error
import argparse
import datetime
from typing import Dict, Any, List, Set, Tuple, Optional
from psycopg2.extras import execute_values
from vocarank.db import get_db_connection, utc_now_iso
from vocarank.log import log_message

from vocarank import config
from vocarank.pvs import select_primary, write_song_pvs
from vocarank.view_history import append_samples, prune_single_point_days

YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3/videos"
NICONICO_API_URL = "https://snapshot.search.nicovideo.jp/api/v2/snapshot/video/contents/search"
USER_AGENT = config.USER_AGENT

class YouTubeQuotaExceeded(Exception):
    pass

class KeyManager:
    def __init__(self, keys: List[str]):
        self.keys = [k.strip() for k in keys if k.strip()]
        self.current_index = 0
        self.exhausted_indices: Set[int] = set()

    def get_current_key(self) -> Optional[str]:
        if not self.keys:
            return None
        for i in range(len(self.keys)):
            idx = (self.current_index + i) % len(self.keys)
            if idx not in self.exhausted_indices:
                self.current_index = idx 
                return self.keys[idx]
        return None

    def mark_current_exhausted(self):
        if self.keys:
            log_message("WARNING", f"Key ending in ...{self.keys[self.current_index][-4:]} exhausted.")
            self.exhausted_indices.add(self.current_index)
            self.current_index = (self.current_index + 1) % len(self.keys)

def _redact(url: str) -> str:
    """Hide API keys before a URL is written to the log."""
    return re.sub(r'([?&]key=)[^&]+', r'\1[REDACTED]', url)

RETRY_DELAYS_S = (2, 5)   # transient errors (timeouts, connection resets, SSL EOF, HTTP 5xx/429) are retried


def make_request(url: str, headers: Optional[Dict[str, str]] = None, data: bytes = None) -> Dict[str, Any]:
    """GET/POST and parse JSON. Returns None on failure; raises YouTubeQuotaExceeded on 403.
    A transient failure is retried (RETRY_DELAYS_S) so it no longer drops a whole batch of 50."""
    for attempt in range(len(RETRY_DELAYS_S) + 1):
        req = urllib.request.Request(url, headers=headers or {}, data=data)
        transient = False
        try:
            # Timeout matters: a hung request once kept a run (and its DB transaction) alive for 2 months.
            with urllib.request.urlopen(req, timeout=30) as response:
                if response.status == 200:
                    content = response.read().decode('utf-8')
                    return json.loads(content)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                log_message("ERROR", f"HTTP Error {e.code} for {_redact(url)}: {e.reason}")
                raise YouTubeQuotaExceeded(f"HTTP 403: {e.reason}")
            transient = e.code >= 500 or e.code == 429
            log_message("WARNING" if transient else "ERROR", f"HTTP Error {e.code} for {_redact(url)}: {e.reason}")
        except Exception as e:   # URLError, timeout, ConnectionResetError, ssl.SSLError (EOF), ...
            transient = True
            log_message("WARNING", f"Error fetching {_redact(url)}: {e}")
        if not transient or attempt == len(RETRY_DELAYS_S):
            break
        time.sleep(RETRY_DELAYS_S[attempt])
        log_message("INFO", f"Retrying ({attempt + 1}/{len(RETRY_DELAYS_S)}): {_redact(url)}")
    return None

def fetch_youtube_views(video_ids: List[str], api_key: str) -> Tuple[Dict[str, int], bool, Set[str]]:
    """(views by id, quota hit, ids whose batch got a valid answer). An id that was answered but
    is missing from the views map is offline (deleted, private or blocked)."""
    if not video_ids: return {}, False, set()
    if not api_key: return {}, False, set()
        
    views_map = {}
    answered: Set[str] = set()
    quota_exceeded = False
    
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i+50]
        ids_str = ",".join(batch)
        params = {'part': 'statistics', 'id': ids_str, 'key': api_key}
        query_string = urllib.parse.urlencode(params, safe=',')
        url = f"{YOUTUBE_API_URL}?{query_string}"
        
        try:
            data = make_request(url)
        except YouTubeQuotaExceeded as e:
            log_message("WARNING", f"YouTube quota exceeded: {e}. Stopping batch.")
            quota_exceeded = True
            break
        
        if data and data.get('kind') == 'youtube#videoListResponse':
            answered.update(batch)
            for item in data.get('items', []):
                vid = item['id']
                view_count = item.get('statistics', {}).get('viewCount')
                if view_count is not None:
                    views_map[vid] = int(view_count)
                    
    return views_map, quota_exceeded, answered

def fetch_niconico_views(video_ids: List[str]) -> Tuple[Dict[str, int], Set[str]]:
    """(views by id, ids whose batch got a valid answer)."""
    if not video_ids: return {}, set()
        
    views_map = {}
    answered: Set[str] = set()
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i+50]
        params = {
            'q': '', 'targets': 'title', 'fields': 'contentId,viewCounter',
            '_context': 'vocarank_etl', '_sort': '-viewCounter', '_limit': 100
        }
        for idx, vid in enumerate(batch):
            params[f'filters[contentId][{idx}]'] = vid
            
        data_encoded = urllib.parse.urlencode(params).encode('utf-8')
        headers = {'User-Agent': USER_AGENT, 'Content-Type': 'application/x-www-form-urlencoded'}
        
        data_resp = make_request(NICONICO_API_URL, headers, data_encoded)
        if data_resp and 'data' in data_resp and (data_resp.get('meta') or {}).get('status') == 200:
            answered.update(batch)
            for item in data_resp['data']:
                vid = item['contentId']
                views = item.get('viewCounter')
                if views is not None:
                    views_map[vid] = int(views)
    return views_map, answered

def update_history(current_history_json: str, new_views: int, ts: Optional[str] = None) -> str:
    try:
        history = json.loads(current_history_json) if current_history_json else []
        if not isinstance(history, list): history = []
    except:
        history = []
        
    history.append({'date': ts or utc_now_iso(), 'views': new_views})
    return json.dumps(history)

def main():
    parser = argparse.ArgumentParser(description="Fetch view counts.")
    parser.add_argument("--mode", choices=['all', 'popular'], default='all', help="Mode: 'all' to update everything, 'popular' (>= 100,000 views).")
    parser.add_argument("--id", type=int, help="Fetch view counts for a specific song ID.")
    args = parser.parse_args()
    
    # Two connections: read_conn streams rows via a named cursor (must never be
    # committed mid-loop or PostgreSQL will destroy the server-side cursor);
    # write_conn handles all UPDATEs and is committed after each batch.
    read_conn = get_db_connection()
    write_conn = get_db_connection()
    conn = write_conn          # alias so existing code below keeps working
    cursor = write_conn.cursor()

    where = ""
    if args.id:
        log_message("INFO", f"Mode: SPECIFIC ID ({args.id})")
        where = f" AND id = {int(args.id)}"
        keys = config.YOUTUBE_KEYS_GENERAL
    elif args.mode == 'popular':
        log_message("INFO", "Mode: POPULAR (>=100K YouTube Views or released in last 30 days)")
        where = " AND (youtube_views >= 100000 OR publish_date::date >= CURRENT_DATE - INTERVAL '30 days')"
        keys = config.YOUTUBE_KEYS_POPULAR or config.YOUTUBE_KEYS_GENERAL
    else:
        log_message("INFO", "Mode: ALL")
        keys = config.YOUTUBE_KEYS_GENERAL

    key_manager = KeyManager(keys)
    query = ("SELECT id, pv_data, niconico_history, youtube_history, niconico_views, youtube_views, "
             "views_pv_youtube, views_pv_niconico FROM songs WHERE 1=1" + where + " ORDER BY last_update_time ASC")
    cursor.execute("SELECT COUNT(*) FROM songs WHERE 1=1" + where)
    total_songs = cursor.fetchone()[0]
    log_message("INFO", f"Found {total_songs} songs to process.")

    # A primary-PV switch takes effect in the first snapshot taken after it: today's if today's
    # snapshot has not been taken yet (the daily 'all' run takes it at its end), else tomorrow's.
    cursor.execute("SELECT max(day) FROM view_snapshots")
    last_snapshot_day = cursor.fetchone()[0]
    today_utc = datetime.datetime.now(datetime.timezone.utc).date()
    adjustment_day = (today_utc if last_snapshot_day is None or last_snapshot_day < today_utc
                      else today_utc + datetime.timedelta(days=1))
    conn.commit()

    CHUNK_SIZE = 100
    count_processed = 0
    total_yt_updates = 0
    total_nico_updates = 0
    total_adjustments = 0
    yt_quota_active = False

    # Use a server-side (named) cursor to stream rows in chunks rather than
    # fetching all ~900K rows into Python memory at once (which causes OOM).
    # Must use a dedicated read_conn that is never committed mid-loop, because
    # committing kills the PostgreSQL server-side cursor.
    stream_cursor = read_conn.cursor('fetch_views_stream')
    stream_cursor.itersize = CHUNK_SIZE
    stream_cursor.execute(query)

    while True:
        chunk = stream_cursor.fetchmany(CHUNK_SIZE)
        if not chunk:
            break
        yt_ids_to_song: Dict[str, List[int]] = {}
        nico_ids_to_song: Dict[str, List[int]] = {}
        song_updates = {}
        batch_yt_updates = 0
        batch_nico_updates = 0

        for row in chunk:
            (song_id, pv_data_json, nico_hist, yt_hist, current_nico_views, current_yt_views,
             views_pv_yt, views_pv_nico) = row
            try:
                pvs = json.loads(pv_data_json) if pv_data_json else []
            except ValueError:
                pvs = []
            pvs = [pv for pv in pvs if isinstance(pv, dict)] if isinstance(pvs, list) else []
            song_updates[song_id] = {
                'pvs': pvs, 'nico_views': current_nico_views, 'yt_views': current_yt_views,
                'nico_hist': nico_hist, 'yt_hist': yt_hist,
                'views_pv_yt': views_pv_yt, 'views_pv_nico': views_pv_nico,
                'temp_yt_views': {}, 'temp_nico_views': {},
            }
            for pv in pvs:
                pvid = pv.get('pvId')
                if not pvid:
                    continue
                if pv.get('service') == 'Youtube':
                    yt_ids_to_song.setdefault(pvid, []).append(song_id)
                elif pv.get('service') == 'NicoNicoDouga':
                    nico_ids_to_song.setdefault(pvid, []).append(song_id)

        yt_answered: Set[str] = set()     # asked in a batch that got a valid answer
        nico_answered: Set[str] = set()
        if yt_ids_to_song:
            yt_keys = list(yt_ids_to_song.keys())
            for j in range(0, len(yt_keys), 50):
                yt_batch = yt_keys[j:j+50]

                if yt_quota_active:
                    continue # Skip fetching this batch, but let niconico run later

                while True:
                    api_key = key_manager.get_current_key()
                    if not api_key:
                        log_message("ERROR", "All YouTube keys exhausted.")
                        yt_quota_active = True
                        break # Break the while loop

                    yt_views_map, quota_hit, answered = fetch_youtube_views(yt_batch, api_key)
                    if quota_hit:
                        key_manager.mark_current_exhausted()
                        continue # Try next key

                    yt_answered.update(answered)
                    for ytid, views in yt_views_map.items():
                        for sid in yt_ids_to_song.get(ytid, []):
                            song_updates[sid]['temp_yt_views'][ytid] = views
                    break # Success, escape while loop for this batch

        if nico_ids_to_song:
            nico_keys = list(nico_ids_to_song.keys())
            for j in range(0, len(nico_keys), 50):
                nico_batch = nico_keys[j:j+50]
                nico_views_map, answered = fetch_niconico_views(nico_batch)
                nico_answered.update(answered)
                for nicoid, views in nico_views_map.items():
                    for sid in nico_ids_to_song.get(nicoid, []):
                        song_updates[sid]['temp_nico_views'][nicoid] = views

        # Phase 2 dual-write: mirror what this chunk writes into song_pvs / view_samples.
        mirror_pvs = []      # (song_id, pvs) whose pv_data is rewritten
        mirror_points = []   # (song_id, service, ts, views): the same points appended to *_history
        adjustments = []     # view_adjustments rows: primary-PV switches

        for sid, up in song_updates.items():
            updates_sql = []
            params = []
            pvs = up['pvs']
            pv_changed = False
            ts = utc_now_iso()   # one timestamp for this song's history points (JSON and view_samples)

            # 1. Availability and per-PV counts. A PV is marked offline ("disabled") only when the
            #    API answered for it without it AND another PV of the same service of this song
            #    was returned (so a failed or partial API response never disables anything).
            #    The mark is cleared as soon as the PV is returned again. PVs are never reordered.
            fetched = {'Youtube': up['temp_yt_views'], 'NicoNicoDouga': up['temp_nico_views']}
            answered = {'Youtube': yt_answered, 'NicoNicoDouga': nico_answered}
            for pv in pvs:
                service, pvid = pv.get('service'), pv.get('pvId')
                if service not in fetched or not pvid:
                    continue
                views = fetched[service].get(pvid)
                if views is not None:
                    if pv.get('disabled'):
                        del pv['disabled']
                        pv_changed = True
                        log_message("INFO", f"Song {sid}: {service} PV {pvid!r} is back online")
                    if pv.get('views') != views:
                        pv['views'] = views
                        pv_changed = True
                elif pvid in answered[service] and fetched[service] and not pv.get('disabled'):
                    pv['disabled'] = True
                    pv_changed = True
                    log_message("INFO", f"Song {sid}: {service} PV {pvid!r} is offline; marked disabled")

            # 2. Primary PVs (offline ones skipped) and their counts. When the primary differs from
            #    the PV the stored count came from, record the switch in view_adjustments: gain
            #    rankings subtract it, and the snapshots keep the counts as recorded.
            new_yt, new_nico = select_primary(pvs)
            for service, new_pv, old_pv, old_count, label in (
                    ('Youtube', new_yt, up['views_pv_yt'], up['yt_views'], 'yt'),
                    ('NicoNicoDouga', new_nico, up['views_pv_nico'], up['nico_views'], 'nico')):
                if not new_pv or new_pv not in fetched[service]:
                    continue   # primary not fetched this run (offline, quota, not indexed): keep the old count
                new_val = fetched[service][new_pv]
                old_count = old_count or 0
                if old_pv and old_pv != new_pv:
                    old_val = fetched[service].get(old_pv, old_count)
                    adjustments.append((sid, service, adjustment_day, new_val - old_val,
                                        old_pv, new_pv, old_val, new_val, 'primary_changed'))
                    log_message("INFO", f"Song {sid}: {service} primary {old_pv!r} -> {new_pv!r} "
                                        f"({old_val} -> {new_val}); recorded as a view adjustment")
                elif not old_pv and old_count == 0 and new_val > 0:
                    # A song's first counted PV of this service (the old zero-snapshot backfill).
                    adjustments.append((sid, service, adjustment_day, new_val,
                                        None, new_pv, 0, new_val, 'first_pv'))
                if new_val != old_count:
                    if label == 'yt':
                        total_yt_updates += 1
                        batch_yt_updates += 1
                    else:
                        total_nico_updates += 1
                        batch_nico_updates += 1
                history_key = 'yt_hist' if label == 'yt' else 'nico_hist'
                column = 'youtube' if label == 'yt' else 'niconico'
                new_hist = update_history(up[history_key], new_val, ts)
                mirror_points.append((sid, service, ts, new_val))
                updates_sql += [f"{column}_views=%s", f"{column}_history=%s", f"views_pv_{column}=%s"]
                params += [new_val, new_hist, new_pv]

            if pv_changed:
                updates_sql.append("pv_data=%s")
                params.append(json.dumps(pvs))
                mirror_pvs.append((sid, pvs))

            if updates_sql:
                updates_sql += ["primary_youtube_id=%s", "primary_niconico_id=%s",
                                "views_fetched_at=%s", "last_update_time=%s"]
                params += [new_yt, new_nico, ts, ts, sid]
                sql = f"UPDATE songs SET {', '.join(updates_sql)} WHERE id=%s"
                try: cursor.execute(sql, tuple(params))
                except Exception as e: log_message("ERROR", f"Error updating song {sid}: {e}")

        if adjustments:
            execute_values(cursor, """
                INSERT INTO view_adjustments (song_id, service, day, delta, old_pv_id, new_pv_id,
                                              old_views, new_views, reason) VALUES %s
            """, adjustments)
            total_adjustments += len(adjustments)

        # The mirror must never cost the legacy update: on any error, undo only the mirror.
        if mirror_pvs or mirror_points:
            try:
                cursor.execute("SAVEPOINT phase2_mirror")
                write_song_pvs(cursor, mirror_pvs)
                append_samples(cursor, mirror_points)
                cursor.execute("RELEASE SAVEPOINT phase2_mirror")
            except Exception as e:
                log_message("WARNING", f"Phase 2 mirror (song_pvs/view_samples) failed for this chunk: {e}")
                try:
                    cursor.execute("ROLLBACK TO SAVEPOINT phase2_mirror")
                except Exception:
                    pass

        conn.commit()
        count_processed += len(chunk)
        log_message("INFO", f"Fetching views: {count_processed}/{total_songs} songs... ( Niconico: {batch_nico_updates} | YouTube: {batch_yt_updates})")
        time.sleep(0.5)

    stream_cursor.close()
    log_message("SUCCESS", f"Finished checking {total_songs} songs. Total Updates Found -> Niconico: {total_nico_updates} | YouTube: {total_yt_updates} | primary-PV switches recorded: {total_adjustments}.")
    log_message("INFO", "Note: The Niconico Snapshot Search API only updates data once per day (5:00 AM JST). Niconico updates will correctly be 0 if running multiple times per day.")

    # The daily snapshot belongs to the full run only (a single-song run must not snapshot every song).
    if args.mode == 'all' and not args.id:
        today_date = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        log_message("INFO", f"Saving daily snapshots for {today_date}...")
        try:
            cursor.execute(f"""
                INSERT INTO daily_snapshots (date, song_id, niconico_views, youtube_views)
                SELECT '{today_date}', id, niconico_views, youtube_views FROM songs
                ON CONFLICT (date, song_id) DO UPDATE SET
                    niconico_views = EXCLUDED.niconico_views,
                    youtube_views = EXCLUDED.youtube_views
            """)
            # Phase 2: the same snapshot in view_snapshots, in the same transaction (savepoint:
            # a failure here never costs the legacy snapshot).
            try:
                cursor.execute("SAVEPOINT phase2_snapshots")
                cursor.execute("""
                    INSERT INTO view_snapshots (day, song_id, niconico_views, youtube_views)
                    SELECT %s::date, id, niconico_views, youtube_views FROM songs
                    ON CONFLICT (day, song_id) DO UPDATE SET
                        niconico_views = EXCLUDED.niconico_views,
                        youtube_views = EXCLUDED.youtube_views
                """, (today_date,))
                cursor.execute("RELEASE SAVEPOINT phase2_snapshots")
            except Exception as e:
                log_message("WARNING", f"Phase 2 mirror (view_snapshots) failed: {e}")
                cursor.execute("ROLLBACK TO SAVEPOINT phase2_snapshots")
            conn.commit()
            log_message("SUCCESS", f"Daily snapshots saved for {today_date}.")
            cursor.execute("ANALYZE daily_snapshots")
            cursor.execute("ANALYZE view_snapshots")
            conn.commit()
        except Exception as e:
             log_message("ERROR", f"Failed to save snapshots: {e}")

        # Phase 2: yesterday is complete and has its snapshot, so drop its view_samples rows
        # that only repeat the snapshot (see vocarank/view_history.py).
        try:
            yesterday = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
            pruned = prune_single_point_days(cursor, yesterday)
            conn.commit()
            log_message("INFO", f"view_samples: {pruned} single-point rows for {yesterday} left to view_snapshots")
        except Exception as e:
            conn.rollback()
            log_message("WARNING", f"view_samples prune failed: {e}")

    read_conn.close()
    write_conn.close()

if __name__ == "__main__":
    main()

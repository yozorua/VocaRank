"""
Import the official VocaDB data dump (https://vocaloid.eu/vocadb/dump.zip).

This replaces the old bulk API refresh (update_existing --songs/--newest-songs/--artists),
which caused VocaDB to block us. The dump is downloaded only when it has changed.

Design rules (see the comparison analysis done 2026-12-09):
  * Write only rows whose metadata actually changed. Rewriting every row would
    bloat the songs TOAST table (see the July 2026 disk-full incident).
  * pv_data is merged additively. The dump contains only "Original" PVs, no reprints,
    so a PV missing from the dump does NOT mean it was removed. Existing PVs keep their
    order and the view data fetch_views stored in them; new dump PVs are appended.
  * Name fields are only overwritten with non-empty dump values.
  * Artist pictures are only set for new artists; the dump's mime field is often blank.
  * Songs missing from the dump are never deleted. They get removed_from_vocadb_at set
    and are excluded from rankings; they are restored automatically if they reappear.
    (The dump has no DramaPV songs: VocaDB appears to have retired that type.)

Usage (from repo root):
  python3 -m scripts.import_dump --dry-run            # report what would change, write nothing
  python3 -m scripts.import_dump                      # import the local dump
  python3 -m scripts.import_dump --download           # download if changed, then import
  python3 -m scripts.import_dump --download --only-if-new   # scheduled use: skip the import if the dump is unchanged
"""
import argparse
import json
import os
import sys
import zipfile
from typing import Any, Dict

import requests

from vocarank.db import get_db_connection, utc_now_iso
from vocarank.log import log_message
from vocarank.sources.vocadb.importer import Importer
from vocarank import config
from vocarank.catalog import refresh_synth_vocalist_flags

DUMP_URL = "https://vocaloid.eu/vocadb/dump.zip"
DUMP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '../database/vocadb_dump'))
DUMP_PATH = os.path.join(DUMP_DIR, 'dump.zip')
META_PATH = os.path.join(DUMP_DIR, 'dump.meta.json')
USER_AGENT = config.USER_AGENT


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------

def load_meta() -> Dict[str, Any]:
    try:
        with open(META_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_meta(meta: Dict[str, Any]):
    tmp = META_PATH + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(meta, f, indent=2)
    os.replace(tmp, META_PATH)


def download_dump() -> bool:
    """Download the dump if it changed since last time. Returns True if a new file was saved."""
    os.makedirs(DUMP_DIR, exist_ok=True)
    meta = load_meta()
    headers = {'User-Agent': USER_AGENT}
    if os.path.exists(DUMP_PATH):
        if meta.get('etag'):
            headers['If-None-Match'] = meta['etag']
        if meta.get('last_modified'):
            headers['If-Modified-Since'] = meta['last_modified']

    log_message("INFO", f"Checking {DUMP_URL} for a new dump...")
    with requests.get(DUMP_URL, headers=headers, stream=True, timeout=60) as r:
        if r.status_code == 304:
            log_message("INFO", "Dump unchanged since last download.")
            return False
        if r.status_code in (404, 410):
            # The dump is not always published (it returned 404 on 2026-12-10): not an error.
            log_message("WARNING", f"Dump not available right now (HTTP {r.status_code}); nothing downloaded.")
            return False
        r.raise_for_status()
        part = DUMP_PATH + '.part'
        size = 0
        with open(part, 'wb') as f:
            for block in r.iter_content(chunk_size=1 << 20):
                f.write(block)
                size += len(block)
        expected = r.headers.get('Content-Length')
        if expected and int(expected) != size:
            os.remove(part)
            raise RuntimeError(f"Incomplete download: got {size} of {expected} bytes")
        with zipfile.ZipFile(part) as z:  # make sure it is a readable zip before replacing
            if z.testzip() is not None:
                os.remove(part)
                raise RuntimeError("Downloaded dump failed the zip integrity check")
        os.replace(part, DUMP_PATH)
        meta.update({
            'etag': r.headers.get('ETag'),
            'last_modified': r.headers.get('Last-Modified'),
            'downloaded_at': utc_now_iso(),
            'size': size,
        })
        save_meta(meta)
    log_message("SUCCESS", f"Downloaded new dump ({size / 1e6:.0f} MB, Last-Modified: {meta.get('last_modified')}).")
    return True


def main():
    parser = argparse.ArgumentParser(description="Import the VocaDB data dump")
    parser.add_argument('--dry-run', action='store_true', help="Report what would change, write nothing")
    parser.add_argument('--download', action='store_true', help="Download the dump first if it changed")
    parser.add_argument('--only-if-new', action='store_true', help="With --download: skip the import if the dump is unchanged")
    parser.add_argument('--no-flag', action='store_true', help="Do not flag songs missing from the dump")
    parser.add_argument('--force', action='store_true', help="Flag missing songs even above the safety threshold")
    parser.add_argument('--zip', default=DUMP_PATH, help="Path to dump.zip")
    args = parser.parse_args()

    if args.download:
        is_new = download_dump()
        if args.only_if_new and not is_new:
            return
    if not os.path.exists(args.zip):
        log_message("ERROR", f"No dump at {args.zip}. Run with --download.")
        sys.exit(1)

    conn = get_db_connection()
    if args.dry_run:
        conn.set_session(readonly=True)
    imp = Importer(conn, args.dry_run)
    try:
        imp.ensure_schema()
        with zipfile.ZipFile(args.zip) as z:
            dump_artists = imp.import_artists(z)
            imp.cur.execute("SELECT id FROM artists")
            known_artists = {row[0] for row in imp.cur.fetchall()} | dump_artists
            dump_songs, max_song_id = imp.import_songs(z, known_artists)
            if not args.no_flag:
                imp.flag_missing_songs(dump_songs, max_song_id, args.force)
        if not args.dry_run:
            # Song credits and artist types may have changed: refresh the derived ranking filter.
            conn.commit()
            refresh_synth_vocalist_flags(conn, log=lambda m: log_message("INFO", m))
            meta = load_meta()
            meta['last_imported_at'] = imp.now
            save_meta(meta)
        imp.report()
    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()

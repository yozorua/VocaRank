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
  python3 -m scripts.import_dump --download --only-if-new   # cron mode: skip import if dump unchanged
"""
import argparse
import collections
import hashlib
import json
import os
import sys
import zipfile
from typing import Any, Dict, List, Optional, Tuple

import requests
from psycopg2.extras import execute_values

from .core import get_db_connection, log_message, get_utc_now_iso
from vocarank.catalog import refresh_synth_vocalist_flags
from vocarank.pvs import select_primary, write_song_pvs

DUMP_URL = "https://vocaloid.eu/vocadb/dump.zip"
DUMP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '../database/vocadb_dump'))
DUMP_PATH = os.path.join(DUMP_DIR, 'dump.zip')
META_PATH = os.path.join(DUMP_DIR, 'dump.meta.json')
USER_AGENT = "VocaRank/2.0 (+https://vocarank.live)"

# Abort flagging if more than this share of DB songs is missing from the dump:
# that would point to a truncated or broken dump, not real deletions.
MAX_MISSING_RATIO = 0.03
PV_META_FIELDS = ('name', 'author', 'publishDate', 'pvId', 'service', 'thumbUrl', 'pvType')
MIME_EXT = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/gif': 'gif', 'image/webp': 'webp',
            'image/bmp': 'bmp', 'image/x-ms-bmp': 'bmp'}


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
            'downloaded_at': get_utc_now_iso(),
            'size': size,
        })
        save_meta(meta)
    log_message("SUCCESS", f"Downloaded new dump ({size / 1e6:.0f} MB, Last-Modified: {meta.get('last_modified')}).")
    return True


# ---------------------------------------------------------------------------
# Dump parsing helpers
# ---------------------------------------------------------------------------

def iter_chunks(z: zipfile.ZipFile, folder: str):
    names = [i.filename for i in z.infolist() if i.filename.startswith(folder + '/') and i.filename.endswith('.json')]
    names.sort(key=lambda n: int(os.path.basename(n)[:-5]) if os.path.basename(n)[:-5].isdigit() else 0)
    for name in names:
        yield name, json.loads(z.read(name).decode('utf-8-sig'))


def parse_names(names_list) -> Dict[str, str]:
    result = {'english': '', 'japanese': '', 'romaji': ''}
    for entry in names_list or []:
        lang = entry.get('language')
        if lang == 'English':
            result['english'] = entry.get('value') or ''
        elif lang == 'Japanese':
            result['japanese'] = entry.get('value') or ''
        elif lang == 'Romaji':
            result['romaji'] = entry.get('value') or ''
    return result


def song_from_dump(s: Dict[str, Any]) -> Dict[str, Any]:
    names = parse_names(s.get('names'))
    if not (names['english'] or names['japanese'] or names['romaji']):
        names['english'] = (s.get('translatedName') or {}).get('english') or ''
    return {
        'id': s['id'],
        'name_english': names['english'],
        'name_japanese': names['japanese'],
        'name_romaji': names['romaji'],
        'song_type': s.get('songType'),
        'length_seconds': s.get('lengthSeconds'),
        'artist_ids': [a['id'] for a in s.get('artists') or [] if a.get('id')],
        'publish_date': s.get('publishDate'),
        'original_song_id': (s.get('originalVersion') or {}).get('id'),
        'pvs': [{**{k: pv.get(k) for k in PV_META_FIELDS}, **({'disabled': True} if pv.get('disabled') else {})}
                for pv in s.get('pvs') or [] if pv.get('service') and pv.get('pvId')],
        'tag_ids': [t['tag']['id'] for t in s.get('tags') or [] if (t.get('tag') or {}).get('id')],
    }


def artist_from_dump(a: Dict[str, Any]) -> Dict[str, Any]:
    names = parse_names(a.get('names'))
    translated = a.get('translatedName') or {}
    links = [{'category': 'Official', 'description': w.get('description'), 'url': w.get('url')}
             for w in a.get('webLinks') or [] if w.get('category') == 'Official']
    return {
        'id': a['id'],
        'artist_type': a.get('artistType'),
        'name_default': translated.get('default') or '',
        'name_default_lang': translated.get('defaultLanguage') or '',
        'name_english': names['english'],
        'name_japanese': names['japanese'],
        'name_romaji': names['romaji'],
        'external_links': links,
        'picture_mime': a.get('mainPictureMime') or '',
    }


def picture_urls(artist_id: int, mime: str) -> Tuple[str, str]:
    ext = MIME_EXT.get(mime)
    if not ext:
        return '', ''
    base = "https://static.vocadb.net/img/Artist"
    return f"{base}/mainOrig/{artist_id}.{ext}", f"{base}/mainThumb/{artist_id}.{ext}"


def json_list(text: Optional[str]) -> list:
    try:
        value = json.loads(text) if text else []
        return value if isinstance(value, list) else []
    except ValueError:
        return []


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------

class Importer:
    def __init__(self, conn, dry_run: bool, samples: int = 3):
        self.conn = conn
        self.dry_run = dry_run
        self.cur = conn.cursor()
        self.stats = collections.Counter()
        self.examples: Dict[str, list] = collections.defaultdict(list)
        self.samples = samples
        self.now = get_utc_now_iso()

    def note(self, key: str, example=None):
        self.stats[key] += 1
        if example is not None and len(self.examples[key]) < self.samples:
            self.examples[key].append(example)

    def ensure_schema(self):
        self.cur.execute("""
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'songs' AND column_name = 'removed_from_vocadb_at'
        """)
        self.has_removed_col = self.cur.fetchone() is not None
        if not self.has_removed_col and not self.dry_run:
            # ALTER TABLE needs an exclusive lock. While it waits, every website query on songs
            # queues behind it, and fetch_views holds long transactions. So never wait long:
            # give up after a few seconds and retry later.
            import time
            for attempt in range(1, 61):
                try:
                    self.cur.execute("SET lock_timeout = '3s'")
                    self.cur.execute("ALTER TABLE songs ADD COLUMN IF NOT EXISTS removed_from_vocadb_at TEXT")
                    self.cur.execute("RESET lock_timeout")
                    self.conn.commit()
                    break
                except Exception as e:
                    self.conn.rollback()
                    if 'lock timeout' not in str(e):
                        raise
                    log_message("WARNING", f"songs table busy, retrying ALTER TABLE in 30s (attempt {attempt}/60)")
                    time.sleep(30)
            else:
                raise RuntimeError("Could not get a lock on songs to add removed_from_vocadb_at; try again later")
            self.has_removed_col = True
            log_message("INFO", "Added column songs.removed_from_vocadb_at")

    # ---- artists ----------------------------------------------------------

    def import_artists(self, z: zipfile.ZipFile) -> set:
        dump_ids = set()
        for name, chunk in iter_chunks(z, 'Artists'):
            records = [artist_from_dump(a) for a in chunk]
            ids = [r['id'] for r in records]
            dump_ids.update(ids)
            self.import_artist_records(records)
        log_message("SUCCESS", f"Artists: {self.stats['artists_new']} new, {self.stats['artists_updated']} updated, "
                               f"{len(dump_ids)} in dump.")
        return dump_ids

    def import_artist_records(self, records: list):
        """Insert or update artists given as artist_from_dump() records (from the dump or the API)."""
        ids = [r['id'] for r in records]
        self.cur.execute("""
            SELECT id, artist_type, name_default, name_default_lang, name_english,
                   name_japanese, name_romaji, external_links
            FROM artists WHERE id = ANY(%s)
        """, (ids,))
        existing = {row[0]: row for row in self.cur.fetchall()}

        inserts, updates = [], []
        for r in records:
            row = existing.get(r['id'])
            if row is None:
                orig, thumb = picture_urls(r['id'], r['picture_mime'])
                inserts.append((r['id'], r['artist_type'], r['name_default'], r['name_default_lang'],
                                r['name_english'], r['name_japanese'], r['name_romaji'],
                                r['picture_mime'], orig, thumb, json.dumps(r['external_links']), self.now))
                self.note('artists_new', (r['id'], r['name_default']))
                continue

            _, a_type, n_def, n_lang, n_en, n_ja, n_ro, links = row
            changes = {}
            if r['artist_type'] and r['artist_type'] != a_type:
                changes['artist_type'] = r['artist_type']
            for col, old in (('name_default', n_def), ('name_default_lang', n_lang), ('name_english', n_en),
                             ('name_japanese', n_ja), ('name_romaji', n_ro)):
                if r[col] and r[col] != (old or ''):
                    changes[col] = r[col]
            if r['external_links'] != json_list(links):
                changes['external_links'] = json.dumps(r['external_links'])
            if changes:
                for col in changes:
                    self.note(f'artists_changed:{col}', (r['id'], r['name_default']))
                self.stats['artists_updated'] += 1
                updates.append((r['id'], changes))

        if not self.dry_run:
            if inserts:
                execute_values(self.cur, """
                    INSERT INTO artists (id, artist_type, name_default, name_default_lang, name_english,
                        name_japanese, name_romaji, picture_mime, picture_url_original, picture_url_thumb,
                        external_links, last_update_time)
                    VALUES %s ON CONFLICT (id) DO NOTHING
                """, inserts)
            for artist_id, changes in updates:
                cols = ', '.join(f"{c} = %s" for c in changes) + ", last_update_time = %s"
                self.cur.execute(f"UPDATE artists SET {cols} WHERE id = %s",
                                 (*changes.values(), self.now, artist_id))
            self.conn.commit()

    # ---- songs ------------------------------------------------------------

    def merge_pvs(self, old_pvs: list, new_pvs: list, mode: str = 'append') -> Optional[list]:
        """Merge VocaDB's PVs into the stored list. Returns the merged list, or None if unchanged.

        append  (dump): add PVs not stored yet; never remove (the dump lacks reprints).
        replace (API):  VocaDB's list is complete: its PVs, in its order, with their metadata;
                        PVs VocaDB no longer lists are dropped. Our own data on a PV is kept:
                        its view count and our offline mark ("disabled"), which VocaDB can set
                        but never clear."""
        if mode == 'append':
            known = {(p.get('service'), p.get('pvId')) for p in old_pvs}
            added = [p for p in new_pvs if (p['service'], p['pvId']) not in known]
            return old_pvs + added if added else None
        old_by_key = {(p.get('service'), p.get('pvId')): p for p in old_pvs}
        merged = []
        for pv in new_pvs:
            old = old_by_key.get((pv['service'], pv['pvId']), {})
            item = {**old, **{k: v for k, v in pv.items() if k != 'disabled'}}
            if pv.get('disabled') or old.get('disabled'):
                item['disabled'] = True
            merged.append(item)
        return merged if merged != old_pvs else None

    def import_songs(self, z: zipfile.ZipFile, known_artists: set) -> Tuple[set, int]:
        dump_ids = set()
        max_id = 0
        for name, chunk in iter_chunks(z, 'Songs'):
            records = [song_from_dump(s) for s in chunk]
            ids = [r['id'] for r in records]
            dump_ids.update(ids)
            max_id = max(max_id, max(ids, default=0))
            self.import_song_records(records, known_artists)
        log_message("SUCCESS", f"Songs: {self.stats['songs_new']} new, {self.stats['songs_updated']} updated, "
                               f"{len(dump_ids)} in dump.")
        return dump_ids, max_id

    def import_song_records(self, records: list, known_artists: set, pv_mode: str = 'append'):
        """Insert or update songs given as song_from_dump() records (from the dump or the API).
        pv_mode 'append': add PVs not stored yet (the dump has Original PVs only);
        'replace': VocaDB's PV list is complete (API), see merge_pvs."""
        removed_col = "removed_from_vocadb_at" if self.has_removed_col else "NULL"
        ids = [r['id'] for r in records]
        self.cur.execute(f"""
            SELECT id, name_english, name_japanese, name_romaji, song_type, length_seconds, artist_ids,
                   publish_date, original_song_id, pv_data, tag_ids, {removed_col}, excluded_manually
            FROM songs WHERE id = ANY(%s)
        """, (ids,))
        existing = {row[0]: row for row in self.cur.fetchall()}

        new_rows, link_rows, tag_rows = [], [], []
        updates = []  # (song_id, changes, old_pv_md5 or None, relink_artists, retag)
        for r in records:
            sid = r['id']
            row = existing.get(sid)
            if row is None:
                new_rows.append((sid, r['name_english'], r['name_japanese'], r['name_romaji'], r['song_type'],
                                 r['length_seconds'], json.dumps(r['artist_ids']), r['publish_date'],
                                 r['original_song_id'], json.dumps(r['pvs']), json.dumps(r['tag_ids']),
                                 0, 0, '[]', '[]', self.now, *select_primary(r['pvs']), self.now))
                link_rows += [(sid, a) for a in dict.fromkeys(r['artist_ids']) if a in known_artists]
                tag_rows += [(sid, t) for t in dict.fromkeys(r['tag_ids'])]
                self.note('songs_new', (sid, r['name_english'] or r['name_japanese']))
                continue

            (_, n_en, n_ja, n_ro, s_type, length, artist_ids, pub, orig, pv_data, tag_ids, removed_at,
             excluded_manually) = row
            label = (sid, r['name_english'] or r['name_japanese'] or n_en or n_ja)
            changes: Dict[str, Any] = {}
            for col, old in (('name_english', n_en), ('name_japanese', n_ja), ('name_romaji', n_ro)):
                if r[col] and r[col] != (old or ''):
                    changes[col] = r[col]
            if r['song_type'] and r['song_type'] != s_type:
                changes['song_type'] = r['song_type']
            if r['length_seconds'] is not None and r['length_seconds'] != length:
                changes['length_seconds'] = r['length_seconds']
            if r['publish_date'] and r['publish_date'] != pub:
                changes['publish_date'] = r['publish_date']
            if r['original_song_id'] != orig:
                changes['original_song_id'] = r['original_song_id']

            relink = r['artist_ids'] != json_list(artist_ids)
            if relink:
                changes['artist_ids'] = json.dumps(r['artist_ids'])
            retag = sorted(r['tag_ids']) != sorted(json_list(tag_ids))
            if retag:
                changes['tag_ids'] = json.dumps(r['tag_ids'])

            pv_md5 = None
            merged = self.merge_pvs(json_list(pv_data), r['pvs'], pv_mode)
            if merged is not None:
                changes['pv_data'] = json.dumps(merged)
                changes['primary_youtube_id'], changes['primary_niconico_id'] = select_primary(merged)
                pv_md5 = hashlib.md5((pv_data or '').encode('utf-8')).hexdigest()

            if removed_at:
                changes['removed_from_vocadb_at'] = None
                # Back in VocaDB: ranked again, unless the owner excluded it by hand.
                changes['excluded_from_ranking'] = bool(excluded_manually)
                self.note('songs_restored', label)

            if changes:
                for col in changes:
                    if col not in ('removed_from_vocadb_at', 'excluded_from_ranking',
                                   'primary_youtube_id', 'primary_niconico_id'):
                        self.note(f'songs_changed:{col}', label)
                self.stats['songs_updated'] += 1
                updates.append((sid, changes, pv_md5, relink, retag, r))

        if not self.dry_run:
            self.write_song_chunk(new_rows, link_rows, tag_rows, updates, known_artists)

    def write_song_chunk(self, new_rows, link_rows, tag_rows, updates, known_artists):
        if new_rows:
            execute_values(self.cur, """
                INSERT INTO songs (id, name_english, name_japanese, name_romaji, song_type, length_seconds,
                    artist_ids, publish_date, original_song_id, pv_data, tag_ids,
                    niconico_views, youtube_views, niconico_history, youtube_history, last_update_time,
                    primary_youtube_id, primary_niconico_id, metadata_synced_at)
                VALUES %s ON CONFLICT (id) DO NOTHING
            """, new_rows)
        # Phase 2 dual-write: mirror the pv_data written here into song_pvs.
        mirror_pvs = [(row[0], json.loads(row[9])) for row in new_rows]
        for sid, changes, pv_md5, relink, retag, r in updates:
            cols = ', '.join(f"{c} = %s" for c in changes) + ", last_update_time = %s, metadata_synced_at = %s"
            params = [*changes.values(), self.now, self.now, sid]
            sql = f"UPDATE songs SET {cols} WHERE id = %s"
            if pv_md5 is not None:
                # fetch_views may have rewritten pv_data since we read it; never clobber its view data.
                sql += " AND md5(coalesce(pv_data, '')) = %s"
                params.append(pv_md5)
            self.cur.execute(sql, params)
            if self.cur.rowcount == 0 and pv_md5 is not None:
                self.note('songs_skipped_concurrent_pv_change', (sid,))
                continue  # next dump import will pick it up
            if 'pv_data' in changes:
                mirror_pvs.append((sid, json.loads(changes['pv_data'])))
            if relink:
                self.cur.execute("DELETE FROM song_artists WHERE song_id = %s", (sid,))
                link_rows += [(sid, a) for a in dict.fromkeys(r['artist_ids']) if a in known_artists]
            if retag:
                self.cur.execute("DELETE FROM song_tags WHERE song_id = %s", (sid,))
                tag_rows += [(sid, t) for t in dict.fromkeys(r['tag_ids'])]
        if link_rows:
            execute_values(self.cur, "INSERT INTO song_artists (song_id, artist_id) VALUES %s ON CONFLICT DO NOTHING", link_rows)
        if tag_rows:
            execute_values(self.cur, "INSERT INTO song_tags (song_id, tag_id) VALUES %s ON CONFLICT DO NOTHING", tag_rows)
        if mirror_pvs:
            # The mirror must never cost the legacy write: on any error, undo only the mirror.
            try:
                self.cur.execute("SAVEPOINT phase2_mirror")
                write_song_pvs(self.cur, mirror_pvs)
                self.cur.execute("RELEASE SAVEPOINT phase2_mirror")
            except Exception as e:
                log_message("WARNING", f"Phase 2 mirror (song_pvs) failed for this chunk: {e}")
                self.cur.execute("ROLLBACK TO SAVEPOINT phase2_mirror")
        self.conn.commit()

    # ---- songs that disappeared from VocaDB --------------------------------

    def flag_missing_songs(self, dump_ids: set, max_dump_id: int, force: bool):
        # Songs added after the dump was made have ids above max_dump_id: leave them alone.
        self.cur.execute("SELECT id, song_type FROM songs WHERE id <= %s", (max_dump_id,))
        db_rows = self.cur.fetchall()
        missing = [(sid, st) for sid, st in db_rows if sid not in dump_ids]
        by_type = collections.Counter(st for _, st in missing)
        ratio = len(missing) / max(len(db_rows), 1)
        log_message("INFO", f"{len(missing)} songs ({ratio:.2%}) are in the DB but not in the dump. By type: {dict(by_type.most_common())}")
        self.stats['songs_missing_from_dump'] = len(missing)
        for sid, st in missing[:self.samples]:
            self.examples['songs_missing_from_dump'].append((sid, st))

        if ratio > MAX_MISSING_RATIO and not force:
            log_message("ERROR", f"More than {MAX_MISSING_RATIO:.0%} of songs missing: the dump may be broken. "
                                 f"Not flagging anything (use --force to override).")
            return
        if self.dry_run:
            return
        ids = [sid for sid, _ in missing]
        for i in range(0, len(ids), 5000):
            self.cur.execute("""
                UPDATE songs SET removed_from_vocadb_at = %s, excluded_from_ranking = TRUE
                WHERE id = ANY(%s) AND removed_from_vocadb_at IS NULL
            """, (self.now, ids[i:i + 5000]))
            self.stats['songs_newly_flagged'] += self.cur.rowcount
        self.conn.commit()
        log_message("SUCCESS", f"Flagged {self.stats['songs_newly_flagged']} songs as removed from VocaDB "
                               f"(excluded from rankings, not deleted).")

    def report(self):
        log_message("INFO", ("DRY RUN: nothing was written. " if self.dry_run else "") + "Summary:")
        for key in sorted(self.stats):
            print(f"  {key:45} {self.stats[key]:>9}")
            for ex in self.examples.get(key, []):
                print(f"      e.g. {ex}")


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

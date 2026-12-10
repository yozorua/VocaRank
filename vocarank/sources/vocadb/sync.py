"""Incremental VocaDB sync through the polite API client (the dump covers the bulk).

    python3 -m vocarank.sources.vocadb.sync          # one run (the worker's vocadb-sync job)

Each run, within the client's per-run and daily budgets:
  1. new songs:   /songs sorted by addition date, newest first, until a song we already have;
  2. new artists: the same for /artists;
  3. edits:       /activityEntries since the saved checkpoint, oldest first; a song or artist
                  whose edit touches a field VocaRank stores is fetched again (once per run).
                  The checkpoint advances only past entries that were fully handled, so a run
                  that runs out of budget resumes where it stopped;
  4. removed songs: a few songs flagged as removed from VocaDB (not DramaPV) are checked:
                  404 confirms it, an answer restores the song.
Writes go through vocarank.sources.vocadb.importer.Importer (the same code as the dump import), with the PV
list in 'replace' mode: the API lists all of a song's PVs, reprints included.
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from vocarank.db import get_db_connection
from vocarank.log import log_message
from vocarank.sources.vocadb.importer import Importer, artist_from_dump, song_from_dump
from vocarank.catalog import refresh_synth_vocalist_flags_for
from vocarank.sources.vocadb.client import (NOT_FOUND, BudgetExhausted, VocaDBBlocked, VocaDBClient,
                                            VocaDBUnavailable)

SONG_FIELDS = 'Names,Artists,Tags,PVs'
ARTIST_FIELDS = 'Names,MainPicture,WebLinks'
PAGE = 50
# Edits to these fields change what VocaRank stores (names, credits, PVs, type, original, length, date).
SONG_FIELDS_WE_STORE = {'Names', 'Artists', 'PVs', 'SongType', 'OriginalVersion', 'Length', 'PublishDate',
                        'OriginalName'}
ARTIST_FIELDS_WE_STORE = {'Names', 'ArtistType', 'Picture', 'MainPicture', 'WebLinks', 'OriginalName'}
REMOVED_CHECKS_PER_RUN = 20


def api_song_to_dump(s: dict) -> dict:
    """VocaDB API song -> the dump's song shape (what song_from_dump reads)."""
    return {
        'id': s['id'],
        'names': s.get('names') or [],
        'translatedName': {'english': s.get('defaultName') or s.get('name') or ''},
        'songType': s.get('songType'),
        'lengthSeconds': s.get('lengthSeconds'),
        'artists': [{'id': (a.get('artist') or {}).get('id')} for a in s.get('artists') or []
                    if (a.get('artist') or {}).get('id')],
        'publishDate': s.get('publishDate'),
        'originalVersion': {'id': s['originalVersionId']} if s.get('originalVersionId') else None,
        'pvs': s.get('pvs') or [],
        'tags': s.get('tags') or [],
    }


def api_artist_to_dump(a: dict) -> dict:
    """VocaDB API artist -> the dump's artist shape (what artist_from_dump reads)."""
    return {
        'id': a['id'],
        'artistType': a.get('artistType'),
        'names': a.get('names') or [],
        'translatedName': {'default': a.get('defaultName') or a.get('name') or '',
                           'defaultLanguage': a.get('defaultNameLanguage') or ''},
        'webLinks': a.get('webLinks') or [],
        'mainPictureMime': (a.get('mainPicture') or {}).get('mime') or '',
    }


class SyncRun:
    def __init__(self, conn, client: VocaDBClient):
        self.conn, self.client = conn, client
        self.imp = Importer(conn, dry_run=False)
        self.imp.ensure_schema()
        self.touched_songs: set = set()
        self.stats = {'new_songs': 0, 'new_artists': 0, 'edits_seen': 0, 'songs_refetched': 0,
                      'artists_refetched': 0, 'removed_confirmed': 0, 'removed_restored': 0}

    # ---- helpers ----------------------------------------------------------------------------

    def _ids_in(self, table: str, ids: List[int]) -> set:
        with self.conn.cursor() as cur:
            cur.execute(f"SELECT id FROM {table} WHERE id = ANY(%s)", (ids,))
            found = {r[0] for r in cur.fetchall()}
        self.conn.commit()
        return found

    def _state(self, key: str) -> Optional[dict]:
        return self.client._state(key)

    def save_songs(self, api_songs: List[dict]):
        if not api_songs:
            return
        records = [song_from_dump(api_song_to_dump(s)) for s in api_songs]
        artist_ids = sorted({a for r in records for a in r['artist_ids']})
        known = self._ids_in('artists', artist_ids)
        for artist_id in artist_ids:                       # credited artists we don't have yet
            if artist_id not in known:
                data = self.client.get(f'artists/{artist_id}', {'fields': ARTIST_FIELDS})
                if data is not NOT_FOUND:
                    self.imp.import_artist_records([artist_from_dump(api_artist_to_dump(data))])
                    known.add(artist_id)
        self.imp.import_song_records(records, known, pv_mode='replace')
        self.touched_songs.update(r['id'] for r in records)

    def save_artists(self, api_artists: List[dict]):
        if not api_artists:
            return
        self.imp.import_artist_records([artist_from_dump(api_artist_to_dump(a)) for a in api_artists])
        with self.conn.cursor() as cur:                   # an artist type change affects its songs' flag
            cur.execute("SELECT DISTINCT song_id FROM song_artists WHERE artist_id = ANY(%s)",
                        ([a['id'] for a in api_artists],))
            self.touched_songs.update(r[0] for r in cur.fetchall())
        self.conn.commit()

    # ---- steps ------------------------------------------------------------------------------

    def new_entries(self, kind: str, fields: str, max_pages: int = 10):
        """New songs or artists, newest first, until one we already have."""
        for page in range(max_pages):
            data = self.client.get(f'{kind}', {'sort': 'AdditionDate', 'maxResults': PAGE, 'start': page * PAGE,
                                               'fields': fields, 'getTotalCount': 'false'})
            items = data.get('items', []) if data is not NOT_FOUND else []
            if not items:
                return
            known = self._ids_in(kind, [i['id'] for i in items])
            new = [i for i in items if i['id'] not in known]
            if kind == 'songs':
                self.save_songs(new)
                self.stats['new_songs'] += len(new)
            else:
                self.save_artists(new)
                self.stats['new_artists'] += len(new)
            if known:            # reached entries we already have
                return

    def edits(self, max_pages: int = 10):
        state = self._state('vocadb_activity') or {}
        since = state.get('since') or (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        for _ in range(max_pages):
            data = self.client.get('activityEntries', {'since': since, 'maxResults': 100, 'sortRule': 'CreateDate',
                                                       'fields': 'Entry,ArchivedVersion', 'getTotalCount': 'false'})
            items = data.get('items', []) if data is not NOT_FOUND else []
            if not items:
                return
            for entry in items:
                self.handle_activity(entry)       # may raise BudgetExhausted: checkpoint stays at `since`
                since = entry['createDate']
                self.client._set_state('vocadb_activity', {'since': since})
                self.stats['edits_seen'] += 1
            if len(items) < 100:
                return

    def handle_activity(self, entry: dict):
        target = entry.get('entry') or {}
        kind, entity_id = target.get('entryType'), target.get('id')
        changed = set((entry.get('archivedVersion') or {}).get('changedFields') or [])
        if not entity_id or kind not in ('Song', 'Artist'):
            return
        stored = SONG_FIELDS_WE_STORE if kind == 'Song' else ARTIST_FIELDS_WE_STORE
        if entry.get('editEvent') == 'Updated' and changed and not (changed & stored):
            return                                  # e.g. lyrics or notes only
        if kind == 'Song':
            data = self.client.get(f'songs/{entity_id}', {'fields': SONG_FIELDS})
            if data is not NOT_FOUND:
                self.save_songs([data])
                self.stats['songs_refetched'] += 1
        else:
            data = self.client.get(f'artists/{entity_id}', {'fields': ARTIST_FIELDS})
            if data is not NOT_FOUND:
                self.save_artists([data])
                self.stats['artists_refetched'] += 1

    def check_removed(self, limit: int = REMOVED_CHECKS_PER_RUN):
        with self.conn.cursor() as cur:
            cur.execute("""SELECT id FROM songs WHERE removed_from_vocadb_at IS NOT NULL
                             AND song_type IS DISTINCT FROM 'DramaPV'
                             AND NOT EXISTS (SELECT 1 FROM sync_state WHERE key = 'vocadb_removed_confirmed'
                                             AND value ? songs.id::text)
                           ORDER BY id LIMIT %s""", (limit,))
            ids = [r[0] for r in cur.fetchall()]
        self.conn.commit()
        confirmed = (self._state('vocadb_removed_confirmed') or {})
        for song_id in ids:
            data = self.client.get(f'songs/{song_id}', {'fields': SONG_FIELDS})
            if data is NOT_FOUND:
                confirmed[str(song_id)] = datetime.now(timezone.utc).date().isoformat()
                self.client._set_state('vocadb_removed_confirmed', confirmed)
                self.stats['removed_confirmed'] += 1
            else:
                self.save_songs([data])            # still on VocaDB: the import restores it
                self.stats['removed_restored'] += 1

    def run(self) -> dict:
        try:
            self.new_entries('songs', SONG_FIELDS)
            self.new_entries('artists', ARTIST_FIELDS)
            self.edits()
            self.check_removed()
        except BudgetExhausted as e:
            log_message("INFO", f"VocaDB sync paused: {e}")
        finally:
            changed = refresh_synth_vocalist_flags_for(self.conn, self.touched_songs)
            self.stats.update(requests=self.client.requests_sent, flag_changes=changed)
        return self.stats


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    conn = get_db_connection()
    client = VocaDBClient(conn, log=lambda m: log_message("WARNING", m))
    try:
        client.check_available()
    except VocaDBUnavailable as e:
        log_message("INFO", f"VocaDB sync skipped: {e}")
        return
    try:
        stats = SyncRun(conn, client).run()
        log_message("SUCCESS", f"VocaDB sync: {json.dumps(stats)}")
    except VocaDBBlocked as e:
        log_message("ERROR", f"VocaDB sync stopped: {e}")
        raise SystemExit(2)
    finally:
        conn.close()


if __name__ == '__main__':
    main()

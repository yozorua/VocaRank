"""The polite VocaDB client and the incremental sync, against a fake VocaDB (no network) and the
disposable vocarank_test database. Skipped when vocarank_test is not reachable."""
import json
import time

import psycopg2
import pytest

from vocarank import config
from vocarank.sources.vocadb.client import (NOT_FOUND, BudgetExhausted, VocaDBBlocked, VocaDBClient,
                                            VocaDBUnavailable)

SONG = 990000001
NEW_ARTIST = 990000101


class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        return self._body


class FakeVocaDB:
    """Answers by URL substring; records every request."""
    def __init__(self, routes):
        self.routes, self.calls, self.headers = routes, [], {}

    def get(self, url, timeout=None):
        self.calls.append((time.monotonic(), url))
        for key, resp in self.routes:
            if key in url:
                return resp() if callable(resp) else resp
        return FakeResponse(404)


@pytest.fixture
def conn():
    try:
        c = psycopg2.connect(config.TEST_DATABASE_URL, connect_timeout=3)
    except psycopg2.OperationalError:
        pytest.skip("vocarank_test is not reachable")
    with c.cursor() as cur:
        cur.execute("SELECT to_regclass('view_adjustments') IS NOT NULL")
        if not cur.fetchone()[0]:
            pytest.skip("vocarank_test is not migrated to head")
        cur.execute("DELETE FROM sync_state WHERE key LIKE 'vocadb_%'")
        cur.execute("DELETE FROM songs WHERE id >= 990000000")
        cur.execute("DELETE FROM artists WHERE id >= 990000000")
    c.commit()
    yield c
    c.rollback()
    with c.cursor() as cur:
        cur.execute("DELETE FROM sync_state WHERE key LIKE 'vocadb_%'")
        cur.execute("DELETE FROM songs WHERE id >= 990000000")
        cur.execute("DELETE FROM artists WHERE id >= 990000000")
    c.commit()
    c.close()


def client(conn, fake, **kw):
    kw.setdefault('enabled', True)
    kw.setdefault('min_interval_s', 0)
    return VocaDBClient(conn, fake, log=lambda m: None, **kw)


def test_disabled_client_sends_nothing(conn):
    fake = FakeVocaDB([])
    with pytest.raises(VocaDBUnavailable):
        client(conn, fake, enabled=False).get('songs/1')
    assert fake.calls == []


def test_403_stops_this_and_every_later_client(conn):
    fake = FakeVocaDB([('songs/1', FakeResponse(403))])
    with pytest.raises(VocaDBBlocked):
        client(conn, fake).get('songs/1')
    assert len(fake.calls) == 1                      # no retry after a 403
    with pytest.raises(VocaDBBlocked):               # a new run (new client) refuses too
        client(conn, fake).get('songs/2')
    assert len(fake.calls) == 1


def test_429_respects_retry_after(conn):
    fake = FakeVocaDB([('songs/1', FakeResponse(429, headers={'Retry-After': '120'}))])
    c = client(conn, fake)
    with pytest.raises(VocaDBBlocked):
        c.get('songs/1')
    remaining = (c.blocked_until() - __import__('datetime').datetime.now(__import__('datetime').timezone.utc)).total_seconds()
    assert 100 < remaining <= 120


def test_budgets_cache_and_spacing(conn):
    fake = FakeVocaDB([('songs/', FakeResponse(200, {'id': 1}))])
    c = client(conn, fake, run_budget=3, min_interval_s=0.2)
    c.get('songs/1'); c.get('songs/1'); c.get('songs/2'); c.get('songs/3')
    assert len(fake.calls) == 3                      # the repeated URL came from the cache
    gaps = [b[0] - a[0] for a, b in zip(fake.calls, fake.calls[1:])]
    assert all(g >= 0.19 for g in gaps)
    with pytest.raises(BudgetExhausted):
        c.get('songs/4')
    c2 = client(conn, fake, daily_budget=4)          # the daily count is shared: 3 used, 1 left
    c2.get('songs/5')
    with pytest.raises(BudgetExhausted):
        c2.get('songs/6')
    c3 = client(conn, fake, daily_budget=0)          # 0 = no daily cap (the default); still counted
    c3.get('songs/7'); c3.get('songs/8')
    with conn.cursor() as cur:
        cur.execute("SELECT (value->>'count')::int FROM sync_state WHERE key = 'vocadb_budget'")
        assert cur.fetchone()[0] == 7                # 3 + 2 (the refused one is counted, not sent) + 2
    conn.commit()


def test_404_is_an_answer(conn):
    fake = FakeVocaDB([])
    assert client(conn, fake).get('songs/123') is NOT_FOUND


def api_song(song_id, pvs, artists=(1,), name='Test song'):
    return {'id': song_id, 'defaultName': name, 'names': [{'language': 'English', 'value': name}],
            'songType': 'Original', 'lengthSeconds': 200, 'publishDate': '2026-12-01T00:00:00Z',
            'artists': [{'artist': {'id': a}} for a in artists], 'pvs': pvs, 'tags': []}


def pv(pv_id, author='Someone', service='Youtube', **kw):
    return {'service': service, 'pvId': pv_id, 'author': author, 'name': pv_id, 'pvType': 'Original', **kw}


def test_sync_new_songs_and_pv_replace(conn):
    from vocarank.sources.vocadb.sync import SyncRun
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM songs ORDER BY id DESC LIMIT 1")
        known_song = cur.fetchone()[0]
    conn.commit()
    listing = {'items': [api_song(SONG, [pv('AAAAAAAAAAA')], artists=(1, NEW_ARTIST)), api_song(known_song, [pv('x')])]}
    fake = FakeVocaDB([
        ('/songs?', FakeResponse(200, listing)),
        (f'/artists/{NEW_ARTIST}', FakeResponse(200, {'id': NEW_ARTIST, 'artistType': 'Producer', 'defaultName': 'New P',
                                                      'names': [], 'webLinks': [], 'mainPicture': {}})),
        ('/artists?', FakeResponse(200, {'items': []})),
        ('activityEntries', FakeResponse(200, {'items': []})),
    ])
    stats = SyncRun(conn, client(conn, fake)).run()
    assert stats['new_songs'] == 1
    with conn.cursor() as cur:
        cur.execute("SELECT primary_youtube_id, has_synth_vocalist FROM songs WHERE id = %s", (SONG,))
        assert cur.fetchone() == ('AAAAAAAAAAA', True)       # artist 1 is 初音ミク (Vocaloid)
        cur.execute("SELECT pv_id FROM song_pvs WHERE song_id = %s", (SONG,))
        assert [r[0] for r in cur.fetchall()] == ['AAAAAAAAAAA']
        cur.execute("SELECT name_default FROM artists WHERE id = %s", (NEW_ARTIST,))
        assert cur.fetchone() == ('New P',)
        # Our own data on a PV: a view count and an offline mark.
        cur.execute("""UPDATE songs SET pv_data = %s WHERE id = %s""",
                    (json.dumps([{**pv('AAAAAAAAAAA'), 'views': 500, 'disabled': True}, pv('GONEGONEGON')]), SONG))
    conn.commit()

    # An edit adds a reprint and removes a PV; a lyrics-only edit is ignored.
    edited = api_song(SONG, [pv('AAAAAAAAAAA'), pv('BBBBBBBBBBB', pvType='Reprint')], artists=(1, NEW_ARTIST))
    activity = {'items': [
        {'createDate': '2026-12-10T01:00:00Z', 'editEvent': 'Updated', 'entry': {'entryType': 'Song', 'id': known_song},
         'archivedVersion': {'changedFields': ['Lyrics']}},
        {'createDate': '2026-12-10T02:00:00Z', 'editEvent': 'Updated', 'entry': {'entryType': 'Song', 'id': SONG},
         'archivedVersion': {'changedFields': ['PVs']}},
    ]}
    fake = FakeVocaDB([
        ('/songs?', FakeResponse(200, {'items': [api_song(known_song, [pv('x')])]})),
        ('/artists?', FakeResponse(200, {'items': []})),
        ('activityEntries', FakeResponse(200, activity)),
        (f'/songs/{SONG}', FakeResponse(200, edited)),
    ])
    stats = SyncRun(conn, client(conn, fake)).run()
    assert stats['songs_refetched'] == 1 and not any(f'/songs/{known_song}' in u for _, u in fake.calls)
    with conn.cursor() as cur:
        cur.execute("SELECT pv_data FROM songs WHERE id = %s", (SONG,))
        pvs = json.loads(cur.fetchone()[0])
        cur.execute("SELECT value FROM sync_state WHERE key = 'vocadb_activity'")
        checkpoint = cur.fetchone()[0]
    conn.commit()
    assert [p['pvId'] for p in pvs] == ['AAAAAAAAAAA', 'BBBBBBBBBBB']     # GONE dropped, reprint added
    assert pvs[0]['views'] == 500 and pvs[0]['disabled'] is True          # our data kept
    assert pvs[1]['pvType'] == 'Reprint'
    assert checkpoint == {'since': '2026-12-10T02:00:00Z'}


def test_removed_songs_are_confirmed_or_restored(conn):
    from vocarank.sources.vocadb.sync import SyncRun
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO songs (id, name_english, song_type, youtube_views, niconico_views, pv_data,
                                          youtube_history, niconico_history, removed_from_vocadb_at, excluded_from_ranking)
                       VALUES (990000002, 'gone', 'Original', 0, 0, '[]', '[]', '[]', now()::text, true),
                              (990000003, 'back', 'Original', 0, 0, '[]', '[]', '[]', now()::text, true)""")
    conn.commit()
    fake = FakeVocaDB([
        ('/songs/990000003', FakeResponse(200, api_song(990000003, [pv('CCCCCCCCCCC')], name='back'))),
        ('/songs?', FakeResponse(200, {'items': []})), ('/artists?', FakeResponse(200, {'items': []})),
        ('activityEntries', FakeResponse(200, {'items': []})),
    ])
    run = SyncRun(conn, client(conn, fake))
    run.check_removed(limit=100000)
    with conn.cursor() as cur:
        cur.execute("SELECT id, removed_from_vocadb_at IS NULL, excluded_from_ranking FROM songs WHERE id IN (990000002, 990000003) ORDER BY id")
        assert cur.fetchall() == [(990000002, False, True), (990000003, True, False)]
        cur.execute("SELECT value ? '990000002' FROM sync_state WHERE key = 'vocadb_removed_confirmed'")
        assert cur.fetchone()[0] is True
    conn.commit()

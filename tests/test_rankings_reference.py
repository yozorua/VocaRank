"""
Ranking safety net: the live ranking code must return exactly what the frozen 2026-12-10
reference returns (tests/reference/rankings_2026_12_10.py), on the same data, at the same time.

Compared per ranked song: which songs, their order, view counts and increments, and the primary
YouTube/NicoNico video chosen. Songs tied on the sort value at the very end of the list (the LIMIT
boundary) may legitimately differ, because PostgreSQL does not order ties deterministically.
"""
import datetime
import json
from functools import lru_cache

import pytest
from sqlalchemy import text

from tests.reference import rankings_2026_12_10 as ref

FIELDS = ['id', 'increment_total', 'increment_youtube', 'increment_niconico', 'views_youtube',
          'views_niconico', 'total_views', 'youtube_id', 'niconico_id', 'niconico_thumb_url',
          'song_type', 'publish_date']
GAIN_SORT_FIELD = {'increment_total': 'increment_total', 'increment_youtube': 'increment_youtube',
                   'increment_niconico': 'increment_niconico'}
TOTAL_SORT_FIELD = {'total': 'total_views', 'youtube': 'views_youtube', 'niconico': 'views_niconico'}
DEFAULT = dict(limit=100, song_type='Original,Remaster,Remix', vocaloid_only=True)
PV_FIELDS = {'youtube_id': 'youtube_id', 'niconico_id': 'niconico_id', 'niconico_thumb_url': 'niconico_id'}
OFFLINE_PVS: set = set()   # (song_id, pv_id) of offline PVs, loaded by the autouse fixture below


@pytest.fixture(autouse=True, scope="module")
def _load_offline_pvs(db):
    OFFLINE_PVS.clear()
    OFFLINE_PVS.update((r[0], r[1]) for r in db.execute(
        text("SELECT song_id, pv_id FROM song_pvs WHERE is_disabled")).fetchall())


def get(row, field):
    return row[field] if isinstance(row, dict) else getattr(row, field)


def assert_same_ranking(expected, actual, sort_field):
    assert len(actual) == len(expected), f"length {len(actual)} != reference {len(expected)}"
    exp_keys = [r[sort_field] for r in expected]
    act_keys = [get(r, sort_field) for r in actual]
    for i, (e, a) in enumerate(zip(exp_keys, act_keys)):
        assert e == a, f"position {i + 1}: {sort_field} {a} != reference {e}"
    # Same set of songs for every sort value except the last one (LIMIT boundary ties).
    boundary = exp_keys[-1] if exp_keys else None
    exp_ids = {r['id'] for r in expected if r[sort_field] != boundary}
    act_ids = {get(r, 'id') for r in actual if get(r, sort_field) != boundary}
    assert act_ids == exp_ids, f"different songs: missing {sorted(exp_ids - act_ids)[:5]}, extra {sorted(act_ids - exp_ids)[:5]}"
    by_id = {get(r, 'id'): r for r in actual}
    for e in expected:
        a = by_id.get(e['id'])
        if a is None:
            continue
        for f in FIELDS:
            # The live rule skips offline ("disabled") PVs; the frozen reference does not. When the
            # reference picked an offline PV, the live primary legitimately differs.
            if f in PV_FIELDS and (e['id'], e[PV_FIELDS[f]]) in OFFLINE_PVS:
                continue
            assert get(a, f) == e[f], f"song {e['id']}: {f} = {get(a, f)!r}, reference {e[f]!r}"


@lru_cache(maxsize=None)
def ref_gain(db, days, sort_by, limit, song_type, vocaloid_only):
    return ref.gain_ranking(db, days, limit, song_type, vocaloid_only, sort_by)


@lru_cache(maxsize=None)
def ref_total(db, sort_by, limit, song_type, vocaloid_only):
    return ref.total_ranking(db, limit, song_type, vocaloid_only, sort_by)


# --- daily / weekly / monthly gain rankings ----------------------------------------------

GAIN_CASES = [(d, s, DEFAULT) for d in (1, 7, 30) for s in GAIN_SORT_FIELD] + [
    (1, 'increment_total', dict(limit=100, song_type='Cover', vocaloid_only=True)),
    (7, 'increment_total', dict(limit=50, song_type='Original,Remaster,Remix', vocaloid_only=False)),
]


@pytest.mark.parametrize("days,sort_by,params", GAIN_CASES,
                         ids=[f"{d}d-{s}-{p['song_type']}-voc{p['vocaloid_only']}" for d, s, p in GAIN_CASES])
@pytest.mark.parametrize("impl", ["api", "cache_job"])
def test_gain_ranking_matches_reference(db, impl, days, sort_by, params):
    if impl == "api":
        from api.routers.rankings import get_gain_ranking
    else:
        from vocarank.rankings import gain_ranking as get_gain_ranking   # what the cache job stores
    adjusted = adjusted_songs(db, days)
    actual = get_gain_ranking(db, days, sort_by=sort_by, **params)
    if impl == "cache_job":
        json.dumps(actual)   # the cache job stores its result as JSON (a Decimal broke it once)
    # Songs with a primary-PV switch in the window (view_adjustments, migration 0011) rank by the
    # adjusted gain, which the frozen reference doesn't know; compare every other song. Removing
    # them keeps the others' order, so the live list is a prefix of the filtered reference list.
    expected = [r for r in ref_gain(db, days, sort_by, params['limit'] + len(adjusted),
                                    params['song_type'], params['vocaloid_only'])
                if r['id'] not in adjusted]
    actual = [r for r in actual if get(r, 'id') not in adjusted]
    assert_same_ranking(expected[:len(actual)], actual, GAIN_SORT_FIELD[sort_by])


def snapshot_days(db, days):
    current = db.execute(text("SELECT MAX(day) FROM view_snapshots")).scalar()
    return current, current - datetime.timedelta(days=days)


@lru_cache(maxsize=None)
def adjusted_songs(db, days):
    current, target = snapshot_days(db, days)
    rows = db.execute(text("SELECT DISTINCT song_id FROM view_adjustments WHERE day > :t AND day <= :c"),
                      {"t": target, "c": current}).fetchall()
    return frozenset(r[0] for r in rows)


@pytest.mark.parametrize("days", [1, 7, 30])
def test_gain_ranking_subtracts_view_adjustments(db, days):
    """Ranked songs with a primary-PV switch in the window: gain = today - past - sum(deltas)."""
    from api.routers.rankings import get_gain_ranking
    adjusted = adjusted_songs(db, days)
    current, target = snapshot_days(db, days)
    ranked = [r for r in get_gain_ranking(db, days, limit=1000, song_type='Original,Remaster,Remix,Cover',
                                          vocaloid_only=False, sort_by='increment_total')
              if r.id in adjusted]
    for r in ranked:
        want = db.execute(text("""
            SELECT t.youtube_views - p.youtube_views
                   - COALESCE((SELECT SUM(delta) FROM view_adjustments a WHERE a.song_id = t.song_id
                               AND a.service = 'Youtube' AND a.day > :t AND a.day <= :c), 0)
            FROM view_snapshots t JOIN view_snapshots p ON p.song_id = t.song_id AND p.day = :t
            WHERE t.song_id = :id AND t.day = :c"""), {"id": r.id, "t": target, "c": current}).scalar()
        if want is not None:
            assert r.increment_youtube == want, f"song {r.id}: {r.increment_youtube} != {want}"


# --- all-time total ranking ----------------------------------------------------------------

@pytest.mark.parametrize("sort_by", list(TOTAL_SORT_FIELD))
def test_total_ranking_matches_reference(db, sort_by):
    from vocarank.rankings import total_ranking
    expected = ref_total(db, sort_by, **DEFAULT)
    actual = total_ranking(db, sort_by=sort_by, **DEFAULT)
    assert_same_ranking(expected, actual, TOTAL_SORT_FIELD[sort_by])


# --- custom ranking (trending page, artist pages, filters) ---------------------------------

def _two_weeks():
    today = datetime.date.today()
    return (today - datetime.timedelta(days=14)).isoformat(), today.isoformat()


CUSTOM_CASES = {
    'trending': lambda: dict(limit=50, song_type='Original,Remaster,Remix', vocaloid_only=True,
                             publish_date_start=_two_weeks()[0], publish_date_end=_two_weeks()[1], sort_by='total'),
    'trending_youtube': lambda: dict(limit=50, song_type='Original,Remaster,Remix', vocaloid_only=True,
                                     publish_date_start=_two_weeks()[0], publish_date_end=_two_weeks()[1], sort_by='youtube'),
    'producer': lambda: dict(limit=100, song_type='Original', vocaloid_only=True, artist_ids='121888', sort_by='total'),
    'miku_exclusive': lambda: dict(limit=100, song_type='Original,Remaster,Remix', vocaloid_only=True,
                                   artist_ids='1', artist_exclusive=True, sort_by='niconico'),
    'views_range_covers': lambda: dict(limit=100, song_type='Cover', vocaloid_only=False,
                                       views_min=100000, views_max=1000000, sort_by='total'),
    'year_2015': lambda: dict(limit=100, song_type='Original', vocaloid_only=True,
                              publish_date_start='2015-01-01', publish_date_end='2015-12-31', sort_by='total'),
}


@pytest.mark.parametrize("case", list(CUSTOM_CASES))
def test_custom_ranking_matches_reference(db, case):
    from api.cache import cache_lock, custom_ranking_cache
    from api.routers.rankings import get_custom_ranking
    p = CUSTOM_CASES[case]()
    full = dict(limit=100, song_type='Original,Remaster,Remix,Cover', vocaloid_only=True, publish_date_start=None,
                publish_date_end=None, views_min=None, views_max=None, artist_ids=None, artist_exclusive=False,
                sort_by='total')
    full.update(p)
    with cache_lock:
        custom_ranking_cache.clear()
    expected = ref.custom_ranking(db, **full)
    actual = get_custom_ranking(db=db, **full)
    assert_same_ranking(expected, actual, TOTAL_SORT_FIELD.get(full['sort_by'], 'total_views'))

"""Unit tests for the Phase 2 mirror code (vocarank.pvs, vocarank.view_history). No database needed."""
import json
from datetime import date, datetime, timezone

import pytest

from tests.reference.rankings_2026_12_10 import extract_pvs
from vocarank.pvs import select_primary, song_pv_rows
from vocarank.view_history import history_rows, split_ts

PV_CASES = [
    [],
    [{'service': 'Youtube', 'pvId': 'A', 'author': 'Artist - Topic'}, {'service': 'Youtube', 'pvId': 'B', 'author': 'Artist'}],
    [{'service': 'Youtube', 'pvId': 'A', 'author': 'Artist - Topic'}, {'service': 'Youtube', 'pvId': 'B', 'author': 'Other - Topic'}],
    [{'service': 'NicoNicoDouga', 'pvId': 'sm1', 'thumbUrl': 't'}, {'service': 'NicoNicoDouga', 'pvId': 'sm2'}],
    [{'service': 'Bilibili', 'pvId': '1'}, {'service': 'Youtube', 'pvId': 'Y', 'url': 'u', 'views': 5}],
    [{'service': 'Youtube', 'pvId': 'A', 'author': None}, {'service': 'Youtube'}],
]


@pytest.mark.parametrize('pvs', PV_CASES)
def test_select_primary_matches_frozen_reference(pvs):
    assert select_primary(pvs) == extract_pvs(json.dumps(pvs))[:2]


def test_select_primary_skips_offline_pvs():
    # Offline ("disabled") PVs are skipped while another PV of the service is available...
    pvs = [{'service': 'Youtube', 'pvId': 'A', 'disabled': True}, {'service': 'Youtube', 'pvId': 'B'},
           {'service': 'NicoNicoDouga', 'pvId': 'sm1', 'disabled': True}, {'service': 'NicoNicoDouga', 'pvId': 'sm2'}]
    assert select_primary(pvs) == ('B', 'sm2')
    # ... and used when every PV of the service is offline (the count then just stops changing).
    pvs = [{'service': 'Youtube', 'pvId': 'A', 'disabled': True}, {'service': 'NicoNicoDouga', 'pvId': 'sm1', 'disabled': True}]
    assert select_primary(pvs) == ('A', 'sm1')
    # A non-Topic upload that is offline falls back to an available Topic upload.
    pvs = [{'service': 'Youtube', 'pvId': 'A', 'author': 'X', 'disabled': True},
           {'service': 'Youtube', 'pvId': 'T', 'author': 'X - Topic'}]
    assert select_primary(pvs) == ('T', None)


def test_song_pv_rows_keep_order_and_skip_bad_entries():
    pvs = [{'service': 'Youtube', 'pvId': 'A', 'views': 3, 'publishDate': '2020-01-02T00:00:00'},
           {'service': 'Youtube'},                       # no pvId: skipped
           {'service': 'Youtube', 'pvId': 'A'},           # repeat: first position kept
           {'service': 'NicoNicoDouga', 'pvId': 'sm9', 'disabled': True, 'views': True}]
    rows = song_pv_rows(7, pvs)
    assert [(r[1], r[2], r[3]) for r in rows] == [('Youtube', 'A', 0), ('NicoNicoDouga', 'sm9', 1)]
    assert rows[0][7] == datetime(2020, 1, 2, tzinfo=timezone.utc) and rows[0][10] == 3
    assert rows[1][11] is True and rows[1][10] is None      # boolean "views" is not a count


def test_split_ts():
    assert split_ts('2026-02-17T01:02:03.5+00:00') == (date(2026, 2, 17), 3723)
    assert split_ts('2026-02-17T09:00:00+08:00') == (date(2026, 2, 17), 3600)
    assert split_ts('not a date') is None


def test_history_rows_leave_single_point_days_matching_snapshots():
    hist = json.dumps([
        {'date': '2026-02-28T00:01:00+00:00', 'views': 9},    # first day: always kept
        {'date': '2026-03-01T00:01:00+00:00', 'views': 10},   # single point, equals snapshot: left out
        {'date': '2026-03-02T00:01:00+00:00', 'views': 11},   # single point, snapshot differs: kept
        {'date': '2026-03-03T00:01:00+00:00', 'views': 12},   # two points: kept
        {'date': '2026-03-03T05:00:00+00:00', 'views': 13},
        {'date': 'bad', 'views': 1},
    ])
    snaps = {date(2026, 2, 28): 9, date(2026, 3, 1): 10, date(2026, 3, 2): 99, date(2026, 3, 3): 12}
    rows, skipped, redundant = history_rows(1, 'Youtube', hist, snaps)
    assert [(r[2], r[3], r[4]) for r in rows] == [(date(2026, 2, 28), [60], [9]),
                                                 (date(2026, 3, 2), [60], [11]),
                                                 (date(2026, 3, 3), [60, 18000], [12, 13])]
    assert (skipped, redundant) == (1, 1)
    assert history_rows(1, 'Youtube', None) == ([], 0, 0)

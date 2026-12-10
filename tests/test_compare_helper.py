"""Self-test: the ranking comparison must actually detect differences (no database needed)."""
import copy

import pytest

from tests.test_rankings_reference import assert_same_ranking

BASE = [
    {'id': 1, 'increment_total': 300, 'increment_youtube': 200, 'increment_niconico': 100, 'views_youtube': 9,
     'views_niconico': 9, 'total_views': 18, 'youtube_id': 'a', 'niconico_id': 'sm1', 'niconico_thumb_url': None,
     'song_type': 'Original', 'publish_date': '2020-01-01'},
    {'id': 2, 'increment_total': 200, 'increment_youtube': 150, 'increment_niconico': 50, 'views_youtube': 8,
     'views_niconico': 8, 'total_views': 16, 'youtube_id': 'b', 'niconico_id': None, 'niconico_thumb_url': None,
     'song_type': 'Original', 'publish_date': '2020-01-02'},
    {'id': 3, 'increment_total': 100, 'increment_youtube': 100, 'increment_niconico': 0, 'views_youtube': 7,
     'views_niconico': 7, 'total_views': 14, 'youtube_id': 'c', 'niconico_id': None, 'niconico_thumb_url': None,
     'song_type': 'Cover', 'publish_date': '2020-01-03'},
]


def test_identical_passes():
    assert_same_ranking(BASE, copy.deepcopy(BASE), 'increment_total')


@pytest.mark.parametrize("mutate", [
    lambda r: r.reverse(),                                   # wrong order
    lambda r: r[0].update(increment_total=301),             # wrong number
    lambda r: r[1].update(youtube_id='zzz'),                # different primary video
    lambda r: r[1].update(id=99),                           # different song
    lambda r: r.pop(),                                       # missing song
])
def test_differences_are_detected(mutate):
    actual = copy.deepcopy(BASE)
    mutate(actual)
    with pytest.raises(AssertionError):
        assert_same_ranking(BASE, actual, 'increment_total')


def test_boundary_ties_allowed():
    expected = copy.deepcopy(BASE)
    actual = copy.deepcopy(BASE)
    actual[2]['id'] = 4  # different song, but tied on the sort value at the LIMIT boundary
    assert_same_ranking(expected, actual, 'increment_total')

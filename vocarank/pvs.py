"""PVs (videos) of a song: primary-PV selection and the song_pvs rows.

During Phase 2 the jobs still write songs.pv_data (JSON list) as the source of truth
and mirror it into song_pvs with `write_song_pvs`, in the same transaction.
"""
from datetime import datetime, timezone
from typing import Any, Iterable, List, Optional, Tuple

from psycopg2.extras import execute_values

YOUTUBE = 'Youtube'
NICONICO = 'NicoNicoDouga'


def _pick_primary(pvs, skip_disabled: bool) -> Tuple[Optional[str], Optional[str]]:
    yt_id = yt_fallback = nico_id = None
    for pv in pvs or []:
        if not isinstance(pv, dict) or (skip_disabled and pv.get('disabled')):
            continue
        service = pv.get('service')
        if service == YOUTUBE:
            if (pv.get('author') or '').endswith('- Topic'):
                yt_fallback = yt_fallback or pv.get('pvId')
            elif not yt_id:
                yt_id = pv.get('pvId')
        elif service == NICONICO and not nico_id:
            nico_id = pv.get('pvId')
    return (yt_id or yt_fallback), nico_id


def select_primary(pvs: Iterable[dict]) -> Tuple[Optional[str], Optional[str]]:
    """(youtube_id, niconico_id) used for rankings and view counts.

    YouTube: the first PV not uploaded by an auto-generated "- Topic" channel, else the
    first Topic PV. NicoNico: the first PV. PVs marked "disabled" (offline: fetch_views marks
    a PV that the API stopped returning, and clears the mark when it comes back) are skipped,
    unless every PV of that service is disabled. Without disabled PVs this is the 2026-12-10
    extract_pvs rule (frozen in tests/reference/rankings_2026_12_10.py).
    """
    pvs = list(pvs or [])
    yt, nico = _pick_primary(pvs, skip_disabled=True)
    yt_all, nico_all = _pick_primary(pvs, skip_disabled=False)
    return (yt or yt_all), (nico or nico_all)


def _parse_ts(value: Any) -> Optional[datetime]:
    if not value or not isinstance(value, str):
        return None
    try:
        ts = datetime.fromisoformat(value)
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _views(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def song_pv_rows(song_id: int, pvs: Iterable[dict], source: str = 'legacy') -> List[tuple]:
    """Rows for song_pvs, in pv_data order. Entries without a service or pvId are skipped;
    a repeated (service, pvId) keeps its first position, which doesn't change primary selection."""
    rows, seen = [], set()
    for pv in pvs or []:
        if not isinstance(pv, dict):
            continue
        service, pv_id = pv.get('service'), pv.get('pvId')
        if not service or not pv_id or (service, str(pv_id)) in seen:
            continue
        seen.add((service, str(pv_id)))
        rows.append((
            song_id, service, str(pv_id), len(rows),
            pv.get('pvType') if pv.get('pvType') in ('Original', 'Reprint', 'Other') else None,
            pv.get('name'), pv.get('author'), _parse_ts(pv.get('publishDate')),
            pv.get('thumbUrl'), pv.get('url'), _views(pv.get('views')),
            bool(pv.get('disabled')), source,
        ))
    return rows


SONG_PV_COLUMNS = ("song_id, service, pv_id, position, pv_type, name, author, published_at, "
                   "thumb_url, url, views, is_disabled, source")


def write_song_pvs(cur, songs: Iterable[Tuple[int, list]]) -> int:
    """Replace the song_pvs rows of each (song_id, pvs) pair. Returns the number of rows written."""
    songs = list(songs)
    if not songs:
        return 0
    cur.execute("DELETE FROM song_pvs WHERE song_id = ANY(%s)", ([sid for sid, _ in songs],))
    rows = [row for sid, pvs in songs for row in song_pv_rows(sid, pvs)]
    if rows:
        execute_values(cur, f"INSERT INTO song_pvs ({SONG_PV_COLUMNS}) VALUES %s", rows, page_size=1000)
    return len(rows)

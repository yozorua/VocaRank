from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Dict, Optional


from vocarank.synth import SYNTH_TYPES, RANKING_SYNTH_TYPES  # noqa: F401 (re-exported to the routers)

def niconico_thumbs(db: Session, songs) -> Dict[int, Optional[str]]:
    """{song_id: thumb_url} of each song's primary NicoNico PV, from song_pvs.
    songs: iterable of (song_id, primary_niconico_id). The primary NicoNico PV is the
    first one in the song's PV list, so this is the thumbUrl the API used to read from pv_data."""
    wanted = {sid: nico for sid, nico in songs if nico}
    if not wanted:
        return {}
    rows = db.execute(text("""
        SELECT song_id, pv_id, thumb_url FROM song_pvs
        WHERE song_id = ANY(:ids) AND service = 'NicoNicoDouga'
    """), {"ids": list(wanted)}).fetchall()
    return {sid: thumb for sid, pv_id, thumb in rows if wanted.get(sid) == pv_id}


def get_artists_for_songs(db: Session, song_ids: List[int]) -> Dict[int, Dict[str, List[Dict]]]:
    """
    Fetches artist details grouped by role (Producer vs Vocalist) for songs.
    Returns: {song_id: {'producers': [ArtistTiny], 'vocalists': [ArtistTiny], 'other_vocalists': [ArtistTiny]}}
    """
    if not song_ids:
        return {}
        
    from sqlalchemy import bindparam
    
    # We fetch id, name, artist_type, and picture_url_thumb
    sql = text("""
        SELECT sa.song_id, a.id, a.name_default, a.artist_type, a.picture_url_thumb
        FROM song_artists sa 
        JOIN artists a ON sa.artist_id = a.id 
        WHERE sa.song_id IN :song_ids
    """).bindparams(bindparam('song_ids', expanding=True))
    
    results = db.execute(sql, {'song_ids': song_ids}).fetchall()
    
    artist_map = {}
    
    # helper to check known vocaltypes
    def is_vocalist(atype):
        return atype in SYNTH_TYPES
        
    for sid, aid, name, atype, thumb in results:
        if sid not in artist_map:
            artist_map[sid] = {'producers': [], 'vocalists': [], 'other_vocalists': [], 'others': []}

        artist_obj = {'id': aid, 'name': name, 'artist_type': atype, 'picture_url_thumb': thumb}

        if atype in ('Producer', 'Circle', 'OtherGroup'):
            artist_map[sid]['producers'].append(artist_obj)
        elif is_vocalist(atype):
            artist_map[sid]['vocalists'].append(artist_obj)
        elif atype == 'OtherVocalist':
            artist_map[sid]['other_vocalists'].append(artist_obj)
        else:
            artist_map[sid]['others'].append(artist_obj)

    # Post-process: If no producers, try to use 'others' (e.g. Animator, Illustrator, etc.)
    # This prevents "Unknown" when we have some artist info but strict type matching failed
    final_map = {}
    for sid, data in artist_map.items():
        producers = data['producers']
        vocalists = data['vocalists']
        other_vocalists = data['other_vocalists']

        if not producers and data['others']:
             # Use others as fallback for producers
             producers = data['others']

        final_map[sid] = {'producers': producers, 'vocalists': vocalists, 'other_vocalists': other_vocalists}
             
    return final_map

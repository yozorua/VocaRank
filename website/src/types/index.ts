
export interface ArtistTiny {
    id: number;
    name: string;
    artist_type: string | null;
    picture_url_thumb: string | null;
}

export interface Artist {
    id: number;
    artist_type: string;
    name_default: string;
    name_english: string | null;
    name_japanese: string | null;
    name_romaji: string | null;
    picture_mime: string | null;
    picture_url_original: string | null;
    picture_url_thumb: string | null;
    first_song_date: string | null;
    last_song_date: string | null;
    external_links: { description: string; url: string }[] | null;
    is_favorite?: boolean;
    introduction?: string | null;
    introduction_en?: string | null;
    introduction_ja?: string | null;
    introduction_editor?: { id: number; name: string | null; picture_url: string | null } | null;
    introduction_updated_at?: string | null;
}

export interface SongRanking {
    id: number;
    name_english: string | null;
    name_japanese: string | null;
    name_romaji: string | null;
    total_views: number;
    increment_total?: number | null;
    increment_youtube?: number | null;
    increment_niconico?: number | null;
    views_youtube: number;
    views_niconico: number;
    youtube_id: string | null;
    niconico_id: string | null;
    niconico_thumb_url?: string | null;
    external_links: { description: string; url: string }[] | null;
    song_type: string | null;
    publish_date: string | null;
    artist_string: string;
    vocaloid_string: string;
    artists: ArtistTiny[];
    vocalists: ArtistTiny[];
    other_vocalists: ArtistTiny[];
}

export interface SongDetail extends SongRanking {
    length_seconds: number | null;
    original_song_id: number | null;
    original_song?: SongRanking | null;
    youtube_views?: number;
    niconico_views?: number;
    youtube_history?: { date: string; views: number }[] | null;
    niconico_history?: { date: string; views: number }[] | null;
    is_favorite?: boolean;
    mood_votes?: Record<string, number>;
    introduction?: string | null;
    introduction_en?: string | null;
    introduction_ja?: string | null;
    introduction_editor?: { id: number; name: string | null; picture_url: string | null } | null;
    introduction_updated_at?: string | null;
}

export type RankingMode = 'daily' | 'weekly' | 'monthly' | 'total' | 'custom';

export interface OfficialLive {
    id: number;
    name: string;
    slug: string;
    description: string | null;
    cover_url: string | null;
    display_order: number;
    created_at: string | null;
    playlist_count: number;
}

/** A ranking row as the home page and its podium show it. */
export interface SongRow {
    id: number;
    name_japanese: string | null;
    name_english: string | null;
    name_romaji: string | null;
    artist_string: string;
    increment_total: number;
    increment_niconico?: number;
    niconico_thumb_url?: string | null;
    youtube_id?: string | null;
    artists?: { name: string; artist_type?: string }[] | null;
}

/** A song search result in the playlist editors (from /songs/search). */
export type SongSearchResult = Pick<SongRanking,
    'id' | 'name_english' | 'name_japanese' | 'name_romaji' | 'artist_string' | 'song_type' | 'youtube_id' | 'niconico_thumb_url'>;

/** The songs a playlist card or mosaic cover shows. */
export interface PlaylistSongTile {
    song_id: number;
    youtube_id?: string | null;
    niconico_thumb_url?: string | null;
    name_english?: string | null;
    name_japanese?: string | null;
}

/** A playlist as the playlist lists and cards show it. */
export interface PlaylistSummary {
    id: number;
    title: string;
    description?: string | null;
    cover_url?: string | null;
    is_public: number;
    song_count: number;
    total_duration_seconds?: number | null;
    favorite_count: number;
    songs: PlaylistSongTile[];
    owner?: { id: number; name?: string | null };
    live_id?: number | null;
}

/** A song in a playlist's own page. */
export interface PlaylistSong {
    song_id: number;
    position: number;
    name_english?: string | null;
    name_japanese?: string | null;
    name_romaji?: string | null;
    youtube_id?: string | null;
    niconico_id?: string | null;
    niconico_thumb_url?: string | null;
    artist_string?: string | null;
    songwriter_string?: string | null;
    vocalist_string?: string | null;
    song_type?: string | null;
}

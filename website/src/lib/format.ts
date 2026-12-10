// Display formatting shared by the pages and components.

type Titled = {
    name_japanese?: string | null;
    name_romaji?: string | null;
    name_english?: string | null;
};

// Locales that show a song's Japanese title first; the others show the English title first.
const JAPANESE_FIRST = new Set(['ja', 'zh-TW']);

/** A song's title for the locale: Japanese → romaji → English (ja, zh-TW) or English → romaji → Japanese; '' if it has none. */
export function getSongTitle(song: Titled, locale: string): string {
    const order = JAPANESE_FIRST.has(locale)
        ? [song.name_japanese, song.name_romaji, song.name_english]
        : [song.name_english, song.name_romaji, song.name_japanese];
    return order.find(Boolean) || '';
}

/** YYYY/MM/DD, or '-' without a date. */
export function formatDate(dateString: string | null | undefined): string {
    if (!dateString) return '-';
    const date = new Date(dateString);
    const y = date.getFullYear();
    const m = String(date.getMonth() + 1).padStart(2, '0');
    const d = String(date.getDate()).padStart(2, '0');
    return `${y}/${m}/${d}`;
}

/** m:ss (0:00 for no time). */
export function formatDuration(seconds: number | null | undefined): string {
    if (!seconds) return '0:00';
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${String(s).padStart(2, '0')}`;
}

const SONG_TYPE_COLORS: Record<string, string> = {
    Original: 'var(--cyan-subtle)',
    Cover: '#E8954A',
    Remix: 'var(--gold)',
    Remaster: '#B284BE',
};

/** The colour a song type (Original, Cover, ...) is shown in. */
export function songTypeColor(type: string | null | undefined, fallback = 'var(--text-secondary)'): string {
    return (type && SONG_TYPE_COLORS[type]) || fallback;
}

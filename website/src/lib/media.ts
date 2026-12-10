// URLs of YouTube and NicoNico videos, embeds and thumbnails.

export type YouTubeThumbSize = 'maxresdefault' | 'hqdefault' | 'mqdefault';

export const youtubeThumb = (id: string, size: YouTubeThumbSize = 'hqdefault') => `https://i.ytimg.com/vi/${id}/${size}.jpg`;
export const youtubeWatchUrl = (id: string) => `https://www.youtube.com/watch?v=${id}`;
export const youtubeEmbedUrl = (id: string) => `https://www.youtube.com/embed/${id}`;

export const NICONICO_EMBED_ORIGIN = 'https://embed.nicovideo.jp';
export const niconicoWatchUrl = (id: string) => `https://www.nicovideo.jp/watch/${id}`;
export const niconicoEmbedUrl = (id: string) => `${NICONICO_EMBED_ORIGIN}/watch/${id}`;

/** The thumbnail NicoNico serves for a video id (sm123 → .../thumbnails/123/123), when the API gave none. */
export function niconicoThumbFromId(id: string): string | null {
    const match = id.match(/\d+/);
    return match ? `https://nicovideo.cdn.nimg.jp/thumbnails/${match[0]}/${match[0]}` : null;
}

export type ThumbnailSource = {
    youtubeId?: string | null;
    niconicoThumb?: string | null;
    niconicoId?: string | null;
};

/** Thumbnail URLs to try in order: the YouTube sizes, then the NicoNico thumbnail, then one guessed from the NicoNico id. */
export function thumbnailCandidates(source: ThumbnailSource, sizes: YouTubeThumbSize[] = ['hqdefault', 'mqdefault']): string[] {
    const urls = [
        ...(source.youtubeId ? sizes.map(size => youtubeThumb(source.youtubeId!, size)) : []),
        source.niconicoThumb,
        source.niconicoId ? niconicoThumbFromId(source.niconicoId) : null,
    ];
    return urls.filter((url, i): url is string => !!url && urls.indexOf(url) === i);
}

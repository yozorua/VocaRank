'use client';

import { useState, type ReactNode } from 'react';
import { thumbnailCandidates, type ThumbnailSource, type YouTubeThumbSize } from '@/lib/media';

type Props = ThumbnailSource & {
    alt: string;
    className?: string;
    /** YouTube sizes to try, in order (then the NicoNico thumbnails). */
    sizes?: YouTubeThumbSize[];
    /** Shown when there is no thumbnail or every URL failed. */
    fallback?: ReactNode;
    /** Zoom past the black bars YouTube bakes into hqdefault.jpg. */
    zoomHqBars?: boolean;
    loading?: 'lazy' | 'eager';
};

/** A video thumbnail that moves to the next candidate URL when one fails to load. */
export default function ThumbnailImage({ youtubeId, niconicoThumb, niconicoId, alt, className, sizes, fallback = null, zoomHqBars = true, loading }: Props) {
    const candidates = thumbnailCandidates({ youtubeId, niconicoThumb, niconicoId }, sizes);
    const key = candidates.join(' ');
    const [failed, setFailed] = useState({ key, count: 0 });
    const index = failed.key === key ? failed.count : 0;    // start over when the song changes
    const src = candidates[index];

    if (!src) return <>{fallback}</>;

    const zoom = zoomHqBars && src.includes('hqdefault.jpg') ? 'scale-[1.35]' : '';
    return (
        // eslint-disable-next-line @next/next/no-img-element
        <img
            src={src}
            alt={alt}
            className={`${className || ''} ${zoom}`.trim()}
            style={{ objectFit: 'cover' }}
            loading={loading}
            onError={() => setFailed({ key, count: index + 1 })}
        />
    );
}

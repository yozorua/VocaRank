import { songTypeColor } from '@/lib/format';

/** ORIGINAL / COVER / REMIX / ... in the song type's colour; nothing without a type. */
export default function SongTypeBadge({ type, className = 'text-[10px]' }: { type: string | null | undefined; className?: string }) {
    if (!type) return null;
    return (
        <span className={`font-bold uppercase tracking-widest ${className}`} style={{ color: songTypeColor(type) }}>
            {type.toUpperCase()}
        </span>
    );
}

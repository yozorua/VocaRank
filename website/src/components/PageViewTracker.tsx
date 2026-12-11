'use client';

import { useEffect } from 'react';
import { apiFetch } from '@/lib/api';

export default function PageViewTracker({ page }: { page: string }) {
    useEffect(() => {
        // Increment page views once on mount
        apiFetch(`/statistics/page-views/${page}`, { method: 'POST' }).catch(() => { });
    }, [page]);

    return null;
}

"""Vocal-synth statistics (the /statistic pages): computed by the vocaloid-stats job
(scripts/calculate_vocaloid_stats_cache.py) into statistic_cache, and by the API if a key is missing."""
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from vocarank.synth import STATS_ENGINE_TYPES

# Engine names in the output: VocaDB's NEUTRINO is shown as Neutrino.
ENGINES = tuple('Neutrino' if t == 'NEUTRINO' else t for t in STATS_ENGINE_TYPES)

_SQL_OVER_TIME = """
    SELECT
        CASE
            WHEN LENGTH(s.publish_date) >= 7
            THEN SUBSTR(s.publish_date, 1, 7)
            ELSE SUBSTR(s.publish_date, 1, 4) || '-01'
        END AS month,
        COUNT(DISTINCT s.id) AS count
    FROM songs s
    JOIN song_artists sa ON s.id = sa.song_id
    JOIN artists a ON sa.artist_id = a.id
    WHERE s.publish_date IS NOT NULL
      AND LENGTH(s.publish_date) >= 4
      AND s.song_type IN ('Original', 'Remaster', 'Remix', 'Cover')
      AND a.artist_type IN :engines
    GROUP BY month
    ORDER BY month ASC
"""

_SQL_ENGINE_OVER_TIME = """
    SELECT
        CASE
            WHEN LENGTH(s.publish_date) >= 7
            THEN SUBSTR(s.publish_date, 1, 7)
            ELSE SUBSTR(s.publish_date, 1, 4) || '-01'
        END AS month,
        CASE a.artist_type WHEN 'NEUTRINO' THEN 'Neutrino' ELSE a.artist_type END AS engine,
        COUNT(DISTINCT s.id) AS count
    FROM songs s
    JOIN song_artists sa ON s.id = sa.song_id
    JOIN artists a ON sa.artist_id = a.id
    WHERE s.publish_date IS NOT NULL
      AND LENGTH(s.publish_date) >= 4
      AND s.song_type IN ('Original', 'Remaster', 'Remix', 'Cover')
      AND a.artist_type IN :engines
    GROUP BY month, engine
    ORDER BY month ASC
"""

_SQL_DISTRIBUTION = """
    SELECT CASE a.artist_type WHEN 'NEUTRINO' THEN 'Neutrino' ELSE a.artist_type END AS type,
           COUNT(DISTINCT s.id) AS count
    FROM songs s
    JOIN song_artists sa ON s.id = sa.song_id
    JOIN artists a ON sa.artist_id = a.id
    WHERE s.song_type IN ('Original', 'Remaster', 'Remix', 'Cover')
      AND a.artist_type IN :engines
    GROUP BY type
    ORDER BY count DESC
"""

_SQL_RATIO_BY_RANGE = """
    WITH vocaloid_songs AS (
        SELECT DISTINCT s.id,
               s.youtube_views::float / s.niconico_views AS ratio,
               (s.youtube_views + s.niconico_views) AS total_views
        FROM songs s
        JOIN song_artists sa ON s.id = sa.song_id
        JOIN artists a ON sa.artist_id = a.id
        WHERE s.song_type IN ('Original', 'Remaster', 'Remix', 'Cover')
          AND a.artist_type IN :engines
          AND s.youtube_views IS NOT NULL AND s.youtube_views > 0
          AND s.niconico_views IS NOT NULL AND s.niconico_views > 0
    ),
    bucketed AS (
        SELECT
            CASE
                WHEN total_views < 10000      THEN '<10K'
                WHEN total_views < 100000     THEN '10K–100K'
                WHEN total_views < 1000000    THEN '100K–1M'
                WHEN total_views < 10000000   THEN '1M–10M'
                ELSE '>10M'
            END AS range,
            CASE
                WHEN total_views < 10000      THEN 0
                WHEN total_views < 100000     THEN 1
                WHEN total_views < 1000000    THEN 2
                WHEN total_views < 10000000   THEN 3
                ELSE 4
            END AS ord,
            ratio
        FROM vocaloid_songs
    )
    SELECT
        range,
        ord,
        ROUND(AVG(ratio)::numeric, 2)                                          AS mean_ratio,
        ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ratio)::numeric, 2)  AS median_ratio,
        ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY ratio)::numeric, 2)  AS p25_ratio,
        ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY ratio)::numeric, 2) AS p75_ratio,
        COUNT(*)                                                                AS count
    FROM bucketed
    GROUP BY range, ord
    ORDER BY ord
"""


def _run(db: Session, sql: str):
    return db.execute(text(sql).bindparams(bindparam("engines", expanding=True)),
                      {"engines": list(STATS_ENGINE_TYPES)})


def build_over_time(db: Session) -> list:
    rows = _run(db, _SQL_OVER_TIME).fetchall()
    return [{"date": r[0], "count": r[1]} for r in rows if r[0] >= "2000-01"]


def build_engine_over_time(db: Session) -> list:
    rows = _run(db, _SQL_ENGINE_OVER_TIME).fetchall()

    data_map: dict = {}
    for row in rows:
        dl, engine, cnt = row[0], row[1], row[2]
        if dl not in data_map:
            data_map[dl] = {"date": dl, **{e: 0 for e in ENGINES}}
        if engine in data_map[dl]:
            data_map[dl][engine] = cnt

    result = list(data_map.values())
    result.sort(key=lambda x: x["date"])
    return [r for r in result if r["date"] >= "2000-01"]


def build_distribution(db: Session) -> list:
    rows = _run(db, _SQL_DISTRIBUTION).fetchall()
    return [{"name": r[0], "value": r[1]} for r in rows]


def build_ratio_by_range(db: Session) -> list:
    rows = _run(db, _SQL_RATIO_BY_RANGE).fetchall()
    return [
        {"range": r[0], "order": r[1], "mean": float(r[2]), "median": float(r[3]), "p25": float(r[4]), "p75": float(r[5]), "count": r[6]}
        for r in rows
    ]


# statistic_cache key suffix (vocaloid_stats:<name>) -> builder
BUILDERS = {
    "over-time": build_over_time,
    "engine-over-time": build_engine_over_time,
    "distribution": build_distribution,
    "view-ratio-by-range": build_ratio_by_range,
}

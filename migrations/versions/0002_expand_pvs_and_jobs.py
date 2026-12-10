"""Phase 2 expand: song_pvs, sync_state, job_runs, new songs columns.

Additive only: new tables plus nullable columns on songs. Nothing reads them yet,
and the old columns (pv_data, *_history, last_update_time) stay complete and current.
Adding a nullable column without a default only changes the catalog, so the
lock on songs is held for milliseconds (env.py sets lock_timeout = 5s; if it
times out because a job holds songs, just run it again).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10
"""
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    # --- songs: new columns (filled by the Phase 2 backfill) -------------------------------
    op.execute("""
        ALTER TABLE songs
            ADD COLUMN primary_youtube_id  text,
            ADD COLUMN primary_niconico_id text,
            ADD COLUMN metadata_synced_at  timestamptz,
            ADD COLUMN views_fetched_at    timestamptz
    """)
    op.execute("COMMENT ON COLUMN songs.primary_youtube_id IS "
               "'YouTube PV used for rankings: the first non-\"- Topic\" PV, else the first Topic PV'")
    op.execute("COMMENT ON COLUMN songs.primary_niconico_id IS 'First NicoNico PV, used for rankings'")
    op.execute("COMMENT ON COLUMN songs.metadata_synced_at IS 'Last VocaDB metadata sync (dump or API)'")
    op.execute("COMMENT ON COLUMN songs.views_fetched_at IS 'Last YouTube/NicoNico view fetch'")

    # --- song_pvs: one row per PV, replaces songs.pv_data ----------------------------------
    op.execute("""
        CREATE TABLE song_pvs (
            song_id      integer  NOT NULL REFERENCES songs (id) ON DELETE CASCADE,
            service      text     NOT NULL,
            pv_id        text     NOT NULL,
            position     smallint NOT NULL,
            pv_type      text     CHECK (pv_type IN ('Original', 'Reprint', 'Other')),
            name         text,
            author       text,
            published_at timestamptz,
            thumb_url    text,
            url          text,
            views        bigint,
            is_disabled  boolean  NOT NULL DEFAULT false,
            source       text     NOT NULL DEFAULT 'legacy'
                                  CHECK (source IN ('legacy', 'vocadb_dump', 'vocadb_api')),
            updated_at   timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT pk_song_pvs PRIMARY KEY (song_id, service, pv_id)
        )
    """)
    op.execute("CREATE INDEX ix_song_pvs_service_pv_id ON song_pvs (service, pv_id)")
    op.execute("COMMENT ON TABLE song_pvs IS 'One row per PV of a song (replaces songs.pv_data)'")
    op.execute("COMMENT ON COLUMN song_pvs.position IS "
               "'Order within the song, as in pv_data: primary-PV selection depends on it'")
    op.execute("COMMENT ON COLUMN song_pvs.is_disabled IS "
               "'Dead or disabled PV (pv_data \"disabled\": true); fetch_views moves these last'")
    op.execute("COMMENT ON COLUMN song_pvs.source IS "
               "'legacy = copied from pv_data; vocadb_dump = Original PVs from the dump; "
               "vocadb_api = from the API (may include reprints)'")

    # --- sync_state / job_runs: checkpoints and run history for the jobs (Phase 3) ---------
    op.execute("""
        CREATE TABLE sync_state (
            key        text  PRIMARY KEY,
            value      jsonb NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE job_runs (
            id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            job         text NOT NULL,
            started_at  timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            status      text NOT NULL DEFAULT 'running'
                             CHECK (status IN ('running', 'succeeded', 'failed', 'skipped')),
            counts      jsonb,
            error       text
        )
    """)
    op.execute("CREATE INDEX ix_job_runs_job_started_at ON job_runs (job, started_at DESC)")


def downgrade():
    op.execute("DROP TABLE IF EXISTS job_runs")
    op.execute("DROP TABLE IF EXISTS sync_state")
    op.execute("DROP TABLE IF EXISTS song_pvs")
    op.execute("""
        ALTER TABLE songs
            DROP COLUMN IF EXISTS views_fetched_at,
            DROP COLUMN IF EXISTS metadata_synced_at,
            DROP COLUMN IF EXISTS primary_niconico_id,
            DROP COLUMN IF EXISTS primary_youtube_id
    """)

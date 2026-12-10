"""view_adjustments: primary-PV switches recorded instead of rewriting snapshot history.

A song's youtube_views/niconico_views follow its primary PV. When the primary changes
(a better PV is added, the primary goes offline, or it comes back), the counts jump by the
difference between the two videos. fetch_views used to hide that jump by rewriting all of
the song's past snapshots, which destroyed history and could not be undone; and because it
also moved the offline PV to the end of the list, the song never switched back when the
video returned.

Now each switch is one row here: delta = views of the new PV - views of the old PV, taking
effect from `day` (the first snapshot day that uses the new PV). Gain rankings subtract the
deltas between their two snapshot days; snapshots keep the counts as recorded.

songs.views_pv_youtube / views_pv_niconico record which PV the stored counts come from, so
fetch_views can detect a switch. NULL means "not recorded yet" (fetch_views fills it in).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-10
"""
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE view_adjustments (
            id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            song_id     integer NOT NULL REFERENCES songs (id) ON DELETE CASCADE,
            service     text    NOT NULL CHECK (service IN ('Youtube', 'NicoNicoDouga')),
            day         date    NOT NULL,
            delta       bigint  NOT NULL,
            old_pv_id   text,
            new_pv_id   text,
            old_views   bigint,
            new_views   bigint,
            reason      text    NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_view_adjustments_day ON view_adjustments (day, song_id)")
    op.execute("CREATE INDEX ix_view_adjustments_song_id ON view_adjustments (song_id, day)")
    op.execute("COMMENT ON TABLE view_adjustments IS "
               "'Primary-PV switches: gain rankings subtract delta for switches between their two snapshot days'")
    op.execute("COMMENT ON COLUMN view_adjustments.day IS "
               "'First snapshot day whose counts come from new_pv_id'")
    op.execute("ALTER TABLE songs ADD COLUMN views_pv_youtube text, ADD COLUMN views_pv_niconico text")
    op.execute("COMMENT ON COLUMN songs.views_pv_youtube IS "
               "'PV whose views youtube_views holds (NULL: not recorded yet)'")


def downgrade():
    op.execute("ALTER TABLE songs DROP COLUMN IF EXISTS views_pv_niconico, DROP COLUMN IF EXISTS views_pv_youtube")
    op.execute("DROP TABLE IF EXISTS view_adjustments")

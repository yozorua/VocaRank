from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from .. import models, schemas
from .auth import get_admin_user
from ..images import delete_static_file, read_image, save_image

router = APIRouter(redirect_slashes=False)

LIVE_COVER_FOLDER = "live_covers"


def _build_live_out(live: models.OfficialLive) -> schemas.OfficialLiveOut:
    return schemas.OfficialLiveOut(
        id=live.id,
        name=live.name,
        slug=live.slug,
        description=live.description,
        cover_url=live.cover_url,
        display_order=live.display_order,
        created_at=live.created_at,
        playlist_count=len(live.playlists),
    )


# ── GET /official-lives — list all ───────────────────────────────────────────

@router.get("", response_model=list[schemas.OfficialLiveOut])
def list_lives(db: Session = Depends(get_db)):
    lives = (
        db.query(models.OfficialLive)
        .options(selectinload(models.OfficialLive.playlists))
        .order_by(models.OfficialLive.display_order.asc(), models.OfficialLive.created_at.asc())
        .all()
    )
    return [_build_live_out(live) for live in lives]


# ── GET /official-lives/{slug} — detail with playlists ───────────────────────

@router.get("/{slug}", response_model=schemas.OfficialLiveOut)
def get_live(slug: str, db: Session = Depends(get_db)):
    live = db.query(models.OfficialLive).filter(models.OfficialLive.slug == slug).first()
    if not live:
        raise HTTPException(status_code=404, detail="Official live not found")
    return _build_live_out(live)


# ── GET /official-lives/{slug}/playlists — playlists for a live ──────────────

@router.get("/{slug}/playlists")
def get_live_playlists(slug: str, db: Session = Depends(get_db)):
    live = db.query(models.OfficialLive).filter(models.OfficialLive.slug == slug).first()
    if not live:
        raise HTTPException(status_code=404, detail="Official live not found")

    # The song's primary PVs, the same ones the song page and rankings use.
    def _youtube_id(song: models.Song):
        return song.primary_youtube_id

    def _niconico_thumb(song: models.Song):
        nico_id = song.primary_niconico_id
        return next((pv.thumb_url for pv in song.pvs
                     if pv.service == "NicoNicoDouga" and pv.pv_id == nico_id), None) if nico_id else None

    result = []
    sorted_playlists = sorted(live.playlists, key=lambda p: (p.live_display_order or 0, p.id))
    for pl in sorted_playlists:
        preview_songs = [
            {
                "song_id": ps.song_id,
                "youtube_id": _youtube_id(ps.song),
                "niconico_thumb_url": _niconico_thumb(ps.song),
                "name_english": ps.song.name_english,
                "name_japanese": ps.song.name_japanese,
            }
            for ps in pl.songs[:4]
        ]
        total_secs = sum(
            ps.song.length_seconds for ps in pl.songs if ps.song.length_seconds
        ) or None
        result.append({
            "id": pl.id,
            "user_id": pl.user_id,
            "title": pl.title,
            "description": pl.description,
            "cover_url": pl.cover_url,
            "is_public": pl.is_public,
            "created_at": pl.created_at,
            "updated_at": pl.updated_at,
            "song_count": len(pl.songs),
            "total_duration_seconds": total_secs,
            "favorite_count": len(pl.favorites),
            "is_favorited": False,
            "owner": {
                "id": pl.user.id,
                "name": pl.user.name,
                "picture_url": pl.user.picture_url,
            },
            "songs": preview_songs,
            "live_id": pl.live_id,
        })
    return result


# ── POST /official-lives/{live_id}/reorder — reorder playlists ───────────────

class ReorderRequest(BaseModel):
    playlist_ids: list[int]


@router.post("/{live_id}/reorder", status_code=200)
def reorder_live_playlists(
    live_id: int,
    data: ReorderRequest,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_admin_user),
):
    live = db.query(models.OfficialLive).filter(models.OfficialLive.id == live_id).first()
    if not live:
        raise HTTPException(status_code=404, detail="Official live not found")
    for order, pl_id in enumerate(data.playlist_ids):
        pl = db.query(models.Playlist).filter(
            models.Playlist.id == pl_id,
            models.Playlist.live_id == live_id,
        ).first()
        if pl:
            pl.live_display_order = order
    db.commit()
    return {"ok": True}


# ── POST /official-lives — create ─────────────────────────────────────────────

@router.post("", response_model=schemas.OfficialLiveOut, status_code=201)
def create_live(
    data: schemas.OfficialLiveCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_admin_user),
):
    existing = db.query(models.OfficialLive).filter(models.OfficialLive.slug == data.slug).first()
    if existing:
        raise HTTPException(status_code=409, detail="Slug already in use")
    live = models.OfficialLive(
        name=data.name,
        slug=data.slug,
        description=data.description,
        display_order=data.display_order,
        created_at=datetime.utcnow().isoformat(),
    )
    db.add(live)
    db.commit()
    db.refresh(live)
    return _build_live_out(live)


# ── PATCH /official-lives/{id} — update ──────────────────────────────────────

@router.patch("/{live_id}", response_model=schemas.OfficialLiveOut)
def update_live(
    live_id: int,
    data: schemas.OfficialLiveUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_admin_user),
):
    live = db.query(models.OfficialLive).filter(models.OfficialLive.id == live_id).first()
    if not live:
        raise HTTPException(status_code=404, detail="Official live not found")
    if data.name is not None:
        live.name = data.name
    if data.slug is not None:
        conflict = db.query(models.OfficialLive).filter(
            models.OfficialLive.slug == data.slug,
            models.OfficialLive.id != live_id,
        ).first()
        if conflict:
            raise HTTPException(status_code=409, detail="Slug already in use")
        live.slug = data.slug
    if data.description is not None:
        live.description = data.description or None
    if data.display_order is not None:
        live.display_order = data.display_order
    db.commit()
    db.refresh(live)
    return _build_live_out(live)


# ── DELETE /official-lives/{id} — delete ─────────────────────────────────────

@router.delete("/{live_id}", status_code=204)
def delete_live(
    live_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_admin_user),
):
    live = db.query(models.OfficialLive).filter(models.OfficialLive.id == live_id).first()
    if not live:
        raise HTTPException(status_code=404, detail="Official live not found")
    # Unassign all playlists first
    for pl in live.playlists:
        pl.live_id = None
    delete_static_file(live.cover_url, LIVE_COVER_FOLDER)
    db.delete(live)
    db.commit()


# ── POST /official-lives/{id}/cover — upload cover ───────────────────────────

@router.post("/{live_id}/cover")
async def upload_live_cover(
    live_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_admin_user),
):
    live = db.query(models.OfficialLive).filter(models.OfficialLive.id == live_id).first()
    if not live:
        raise HTTPException(status_code=404, detail="Official live not found")

    img = await read_image(file)
    live.cover_url = save_image(img, LIVE_COVER_FOLDER, f"live_{live_id}.jpg", 800)
    db.commit()
    return {"cover_url": live.cover_url}


# ── DELETE /official-lives/{id}/cover — remove cover ─────────────────────────

@router.delete("/{live_id}/cover", status_code=204)
def remove_live_cover(
    live_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_admin_user),
):
    live = db.query(models.OfficialLive).filter(models.OfficialLive.id == live_id).first()
    if not live:
        raise HTTPException(status_code=404, detail="Official live not found")

    delete_static_file(live.cover_url, LIVE_COVER_FOLDER)
    live.cover_url = None
    db.commit()

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..database import get_db
from .. import models, schemas
from vocarank.song_rows import ranking_rows
from .auth import get_current_user
from datetime import datetime

router = APIRouter(
    prefix="/favorites",
    tags=["favorites"],
)

@router.post("/song/{song_id}")
def favorite_song(song_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    song = db.query(models.Song).filter(models.Song.id == song_id).first()
    if not song:
        raise HTTPException(status_code=404, detail="Song not found")
        
    fav = db.query(models.UserFavoriteSong).filter_by(user_id=current_user.id, song_id=song_id).first()
    if not fav:
        new_fav = models.UserFavoriteSong(user_id=current_user.id, song_id=song_id, created_at=datetime.utcnow().isoformat())
        db.add(new_fav)
        try:
            db.commit()
        except IntegrityError:
            # A second request (double click) added it first: the unique key kept one row.
            db.rollback()
    return {"success": True, "is_favorite": True}

@router.delete("/song/{song_id}")
def unfavorite_song(song_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    fav = db.query(models.UserFavoriteSong).filter_by(user_id=current_user.id, song_id=song_id).first()
    if fav:
        db.delete(fav)
        db.commit()
    return {"success": True, "is_favorite": False}

@router.get("/song/{song_id}/check")
def check_favorite_song(song_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    fav = db.query(models.UserFavoriteSong).filter_by(user_id=current_user.id, song_id=song_id).first()
    return {"is_favorite": fav is not None}

@router.post("/artist/{artist_id}")
def favorite_artist(artist_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    artist = db.query(models.Artist).filter(models.Artist.id == artist_id).first()
    if not artist:
        raise HTTPException(status_code=404, detail="Artist not found")
        
    fav = db.query(models.UserFavoriteArtist).filter_by(user_id=current_user.id, artist_id=artist_id).first()
    if not fav:
        new_fav = models.UserFavoriteArtist(user_id=current_user.id, artist_id=artist_id, created_at=datetime.utcnow().isoformat())
        db.add(new_fav)
        try:
            db.commit()
        except IntegrityError:
            # A second request (double click) added it first: the unique key kept one row.
            db.rollback()
    return {"success": True, "is_favorite": True}

@router.delete("/artist/{artist_id}")
def unfavorite_artist(artist_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    fav = db.query(models.UserFavoriteArtist).filter_by(user_id=current_user.id, artist_id=artist_id).first()
    if fav:
        db.delete(fav)
        db.commit()
    return {"success": True, "is_favorite": False}

@router.get("/artist/{artist_id}/check")
def check_favorite_artist(artist_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    fav = db.query(models.UserFavoriteArtist).filter_by(user_id=current_user.id, artist_id=artist_id).first()
    return {"is_favorite": fav is not None}

@router.get("/songs", response_model=list[schemas.SongRanking])
def get_user_favorite_songs(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Retrieve all songs favorited by the current user, sorted by newest first."""
    favorites = (
        db.query(models.Song)
        .join(models.UserFavoriteSong, models.Song.id == models.UserFavoriteSong.song_id)
        .filter(models.UserFavoriteSong.user_id == current_user.id)
        .order_by(models.UserFavoriteSong.created_at.desc())
        .all()
    )

    if not favorites:
        return []

    return ranking_rows(db, [{
        'id': song.id, 'name_english': song.name_english, 'name_japanese': song.name_japanese,
        'name_romaji': song.name_romaji, 'song_type': song.song_type, 'publish_date': song.publish_date,
        'youtube_views': song.youtube_views or 0, 'niconico_views': song.niconico_views or 0,
        'total_views': (song.youtube_views or 0) + (song.niconico_views or 0),
        'primary_youtube_id': song.primary_youtube_id, 'primary_niconico_id': song.primary_niconico_id,
    } for song in favorites])

@router.get("/artists", response_model=list[schemas.Artist])
def get_user_favorite_artists(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Retrieve all artists favorited by the current user, sorted by newest first."""
    favorites = (
        db.query(models.Artist)
        .join(models.UserFavoriteArtist, models.Artist.id == models.UserFavoriteArtist.artist_id)
        .filter(models.UserFavoriteArtist.user_id == current_user.id)
        .order_by(models.UserFavoriteArtist.created_at.desc())
        .all()
    )
    
    # We must explicitly attach the is_favorite boolean for the UI
    for artist in favorites:
        artist.is_favorite = True
        
    return favorites

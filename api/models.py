from sqlalchemy import Column, Integer, BigInteger, String, Text, ForeignKey, Table, Boolean, DateTime
from sqlalchemy.orm import relationship, deferred
from .database import Base
from .types import UTCDateTime, UTCTimestampString, DateString
from datetime import datetime, timezone

# Association Tables
song_artists = Table('song_artists', Base.metadata,
    Column('song_id', Integer, ForeignKey('songs.id'), primary_key=True),
    Column('artist_id', Integer, ForeignKey('artists.id'), primary_key=True)
)

class Song(Base):
    __tablename__ = "songs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=False)   # VocaDB's id
    name_english = Column(String)
    name_japanese = Column(String)
    name_romaji = Column(String)
    song_type = Column(String)
    length_seconds = Column(BigInteger)
    # artist_ids stored as JSON string in legacy column, but we have song_artists table now
    publish_date = Column(String)
    original_song_id = Column(BigInteger)
    # Legacy JSON columns (Phase 2): megabytes for popular songs and no longer read by the API,
    # so they are deferred: an ORM query loads them only if the attribute is accessed.
    pv_data = deferred(Column(Text)) # JSON
    tag_ids = Column(Text) # JSON
    niconico_views = Column(BigInteger)
    youtube_views = Column(BigInteger)
    niconico_history = deferred(Column(Text)) # JSON
    youtube_history = deferred(Column(Text)) # JSON
    last_update_time = Column(String)
    excluded_from_ranking = Column(Boolean, default=False)
    introduction = Column(Text)
    introduction_en = Column(Text)
    introduction_ja = Column(Text)
    introduction_editor_id = Column(Integer, ForeignKey("users.id"))
    introduction_updated_at = Column(Text)
    # Phase 2 columns (migration 0002), kept current by fetch_views and import_dump
    primary_youtube_id = Column(Text)
    primary_niconico_id = Column(Text)
    metadata_synced_at = Column(DateTime(timezone=True))
    views_fetched_at = Column(DateTime(timezone=True))

    # Relationships
    artists = relationship("Artist", secondary=song_artists, back_populates="songs")
    introduction_editor = relationship("User", foreign_keys=[introduction_editor_id])
    pvs = relationship("SongPv", order_by="SongPv.position", viewonly=True)


class SongPv(Base):
    """One PV of a song (table song_pvs, migration 0002); written by the jobs, read-only here."""
    __tablename__ = "song_pvs"

    song_id = Column(Integer, ForeignKey("songs.id"), primary_key=True)
    service = Column(Text, primary_key=True)
    pv_id = Column(Text, primary_key=True)
    position = Column(Integer, nullable=False)
    pv_type = Column(Text)
    name = Column(Text)
    author = Column(Text)
    published_at = Column(DateTime(timezone=True))
    thumb_url = Column(Text)
    url = Column(Text)
    views = Column(BigInteger)
    is_disabled = Column(Boolean, nullable=False, default=False)
    source = Column(Text, nullable=False)

class Artist(Base):
    __tablename__ = "artists"

    id = Column(Integer, primary_key=True, index=True, autoincrement=False)   # VocaDB's id
    artist_type = Column(String)
    name_default = Column(String)
    name_english = Column(String)
    name_japanese = Column(String)
    name_romaji = Column(String)
    
    picture_mime = Column(String)
    picture_url_original = Column(String)
    picture_url_thumb = Column(String)
    external_links = Column(Text) # JSON string
    introduction = Column(Text)
    introduction_en = Column(Text)
    introduction_ja = Column(Text)
    introduction_editor_id = Column(Integer, ForeignKey("users.id"))
    introduction_updated_at = Column(Text)

    songs = relationship("Song", secondary=song_artists, back_populates="artists")
    introduction_editor = relationship("User", foreign_keys=[introduction_editor_id])

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String)
    picture_url = Column(String)
    created_at = Column(UTCTimestampString)
    country = Column(String)
    age_range = Column(String)
    last_login = Column(UTCTimestampString)
    is_admin = Column(Boolean, default=False)
    is_editor = Column(Boolean, default=False)
    contact_email     = Column(String(255))
    social_x          = Column(String(500))
    social_instagram  = Column(String(500))
    social_facebook   = Column(String(500))
    social_discord    = Column(String(500))
    about_title       = Column(String(100))
    paypal_url        = Column(String(500))

    oauth_accounts = relationship("OAuthAccount", back_populates="user", cascade="all, delete-orphan")

class OAuthAccount(Base):
    __tablename__ = "oauth_accounts"
    
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    provider = Column(String, primary_key=True)
    provider_account_id = Column(String, primary_key=True)
    
    user = relationship("User", back_populates="oauth_accounts")

class UserFavoriteSong(Base):
    __tablename__ = "user_favorite_songs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)   # covered by the unique (user_id, song_id)
    song_id = Column(Integer, ForeignKey("songs.id"), index=True, nullable=False)
    created_at = Column(UTCTimestampString, nullable=False)

    user = relationship("User")
    song = relationship("Song")

class UserFavoriteArtist(Base):
    __tablename__ = "user_favorite_artists"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)   # covered by the unique (user_id, artist_id)
    artist_id = Column(Integer, ForeignKey("artists.id"), index=True, nullable=False)
    created_at = Column(UTCTimestampString, nullable=False)

    user = relationship("User")
    artist = relationship("Artist")

class SongVote(Base):
    __tablename__ = "song_votes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    song_id = Column(Integer, ForeignKey("songs.id"), index=True, nullable=False)
    vote_type = Column(String, nullable=False) # e.g. happy, sad, love
    ip_address = Column(String, nullable=False)
    created_at = Column(UTCTimestampString, nullable=False)

    song = relationship("Song")

class OfficialLive(Base):
    __tablename__ = "official_lives"

    id            = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name          = Column(String(200), nullable=False)
    slug          = Column(String(200), unique=True, nullable=False)
    description   = Column(Text)
    cover_url     = Column(String(500))
    display_order = Column(Integer, default=0)
    created_at    = Column(UTCTimestampString)

    playlists = relationship("Playlist", back_populates="live")


class Playlist(Base):
    __tablename__ = "playlists"

    id          = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id     = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title       = Column(String, nullable=False)
    description = Column(Text)
    cover_url   = Column(String)
    is_public   = Column(Integer, default=1)  # 1=public, 0=private
    created_at  = Column(UTCTimestampString)
    updated_at  = Column(UTCTimestampString)
    live_id             = Column(Integer, ForeignKey("official_lives.id"), nullable=True)
    live_display_order  = Column(Integer, default=0)

    user      = relationship("User")
    songs     = relationship("PlaylistSong", back_populates="playlist",
                             order_by="PlaylistSong.position", cascade="all, delete-orphan")
    favorites = relationship("PlaylistFavorite", back_populates="playlist",
                             cascade="all, delete-orphan")
    live      = relationship("OfficialLive", back_populates="playlists")

class PlaylistSong(Base):
    __tablename__ = "playlist_songs"

    playlist_id = Column(Integer, ForeignKey("playlists.id"), primary_key=True)
    song_id     = Column(Integer, ForeignKey("songs.id"), primary_key=True)
    position    = Column(Integer, default=0, nullable=False)
    added_at    = Column(UTCTimestampString)

    playlist = relationship("Playlist", back_populates="songs")
    song     = relationship("Song")

class PlaylistFavorite(Base):
    __tablename__ = "playlist_favorites"

    playlist_id = Column(Integer, ForeignKey("playlists.id"), primary_key=True)
    user_id     = Column(Integer, ForeignKey("users.id"), primary_key=True)

    playlist = relationship("Playlist", back_populates="favorites")
    user     = relationship("User")

class SongComment(Base):
    __tablename__ = "song_comments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    song_id = Column(Integer, ForeignKey("songs.id"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(UTCTimestampString, nullable=False)
    updated_at = Column(UTCTimestampString)

    user = relationship("User")
    song = relationship("Song")

class SiteView(Base):
    __tablename__ = "site_views"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    page_name = Column(String, index=True, nullable=False)
    ip_address = Column(String, nullable=False)
    created_at = Column(UTCTimestampString, nullable=False)

class Announcement(Base):
    __tablename__ = "announcements"

    id         = Column(Integer, primary_key=True, autoincrement=True)
    title      = Column(String(300), nullable=False)
    content    = Column(Text, nullable=False)
    pinned     = Column(Boolean, default=False, nullable=False)
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)


class RoadmapItem(Base):
    __tablename__ = "roadmap_items"

    id                = Column(Integer, primary_key=True, autoincrement=True)
    title             = Column(String(300), nullable=False)
    description       = Column(Text, nullable=True)
    status            = Column(String(20), default="planned", nullable=False)  # planned | in-progress | completed
    display_order     = Column(Integer, default=0, nullable=False)
    event_date        = Column(DateString, nullable=True)  # YYYY-MM-DD, the date of the milestone
    created_at        = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    title_zh_tw       = Column(String(300), nullable=True)
    title_ja          = Column(String(300), nullable=True)
    description_zh_tw = Column(Text, nullable=True)
    description_ja    = Column(Text, nullable=True)


class Report(Base):
    __tablename__ = "reports"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    user_id     = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    report_type = Column(String(20), nullable=False)   # bug | feature
    title       = Column(String(300), nullable=False)
    description = Column(Text, nullable=True)
    status      = Column(String(20), default="open", nullable=False)  # open | resolved | closed
    created_at  = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    user    = relationship("User", backref="reports")
    upvotes = relationship("ReportUpvote", backref="report", cascade="all, delete-orphan")


class ReportUpvote(Base):
    __tablename__ = "report_upvotes"

    report_id  = Column(Integer, ForeignKey("reports.id"), primary_key=True)
    user_id    = Column(Integer, ForeignKey("users.id"), primary_key=True)
    created_at = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class Contributor(Base):
    __tablename__ = "about_contributors"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    user_id       = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True)
    role          = Column(String(200), nullable=True)
    display_order = Column(Integer, default=0, nullable=False)
    created_at    = Column(UTCDateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    user = relationship("User")


class RankingCache(Base):
    __tablename__ = "ranking_cache"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    cache_key = Column(String, unique=True, index=True, nullable=False)
    data = Column(Text, nullable=False)
    updated_at = Column(UTCTimestampString, nullable=False)

class StatisticCache(Base):
    __tablename__ = "statistic_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cache_key = Column(String, unique=True, index=True, nullable=False)
    data = Column(Text, nullable=False)
    updated_at = Column(UTCTimestampString, nullable=False)

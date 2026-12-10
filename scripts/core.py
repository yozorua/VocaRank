import psycopg2
import datetime
import time

# Configuration
YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3/videos"
NICONICO_API_URL = "https://snapshot.search.nicovideo.jp/api/v2/snapshot/video/contents/search"
USER_AGENT = "VocaRank/2.0 (+https://vocarank.live)"   # identifies us to NicoNico; VocaDB: vocarank.sources.vocadb
from vocarank.synth import SYNTH_TYPES  # noqa: E402,F401 (re-exported)


def get_db_connection() -> psycopg2.extensions.connection:
    """Gets a PostgreSQL connection safely configured."""
    from vocarank import config
    conn = psycopg2.connect(config.DATABASE_URL)
    return conn

def setup_database_schema(conn: psycopg2.extensions.connection):
    """Initializes the database schema if tables don't exist."""
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS artists (
            id SERIAL PRIMARY KEY,
            artist_type TEXT,
            name_default TEXT,
            name_default_lang TEXT,
            name_english TEXT,
            name_japanese TEXT,
            name_romaji TEXT,
            picture_mime TEXT,
            picture_url_original TEXT,
            picture_url_thumb TEXT,
            external_links TEXT,
            last_update_time TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS songs (
            id SERIAL PRIMARY KEY,
            name_english TEXT,
            name_japanese TEXT,
            name_romaji TEXT,
            song_type TEXT,
            length_seconds BIGINT,
            artist_ids TEXT, 
            publish_date TEXT,
            original_song_id BIGINT,
            pv_data TEXT,
            tag_ids TEXT,
            niconico_views BIGINT DEFAULT 0,
            youtube_views BIGINT DEFAULT 0,
            niconico_history TEXT DEFAULT '[]',
            youtube_history TEXT DEFAULT '[]',
            last_update_time TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS song_artists (
            song_id INTEGER,
            artist_id INTEGER,
            PRIMARY KEY (song_id, artist_id),
            FOREIGN KEY(song_id) REFERENCES songs(id) ON DELETE CASCADE,
            FOREIGN KEY(artist_id) REFERENCES artists(id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS song_tags (
            song_id INTEGER,
            tag_id INTEGER,
            PRIMARY KEY (song_id, tag_id),
            FOREIGN KEY(song_id) REFERENCES songs(id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS daily_snapshots (
            date TEXT,
            song_id INTEGER,
            niconico_views BIGINT,
            youtube_views BIGINT,
            PRIMARY KEY (date, song_id),
            FOREIGN KEY(song_id) REFERENCES songs(id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS system_cache (
            key_name TEXT PRIMARY KEY,
            json_data TEXT,
            last_updated TEXT
        )
    ''')
    conn.commit()

def log_message(level: str, message: str):
    """Prints a message with timestamp and color."""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    colors = {
        'INFO': '\033[94m', # Blue
        'SUCCESS': '\033[92m', # Green
        'WARNING': '\033[93m', # Yellow
        'ERROR': '\033[91m', # Red
        'DEBUG': '\033[90m', # Grey
        'RESET': '\033[0m'
    }
    
    color = colors.get(level, colors['RESET'])
    reset = colors['RESET']
    
    print(f"[{now} | {color}{level}{reset}] {message}")

def get_utc_now_iso() -> str:
    """Returns current UTC time in ISO 8601 format."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

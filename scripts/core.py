import psycopg2

from vocarank import config
import datetime

# Configuration
YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3/videos"
NICONICO_API_URL = "https://snapshot.search.nicovideo.jp/api/v2/snapshot/video/contents/search"
USER_AGENT = config.USER_AGENT


def get_db_connection() -> psycopg2.extensions.connection:
    """Gets a PostgreSQL connection safely configured."""
    from vocarank import config
    conn = psycopg2.connect(config.DATABASE_URL)
    return conn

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

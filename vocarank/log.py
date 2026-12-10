"""Job log lines: timestamp, coloured level, message (they end up in journalctl -u vocarank-worker)."""
import datetime

_COLORS = {'INFO': '\033[94m', 'SUCCESS': '\033[92m', 'WARNING': '\033[93m', 'ERROR': '\033[91m', 'DEBUG': '\033[90m'}
_RESET = '\033[0m'


def log_message(level: str, message: str):
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now} | {_COLORS.get(level, _RESET)}{level}{_RESET}] {message}")

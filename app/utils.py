from datetime import datetime

ISO_DATETIME = "%Y-%m-%d %H:%M:%S"


def now_str():
    return datetime.now().strftime(ISO_DATETIME)


def parse_dt(value):
    return datetime.strptime(value, ISO_DATETIME)


def format_seconds(total_seconds):
    seconds = int(total_seconds)
    if seconds < 0:
        seconds = 0
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def hours_from_seconds(total_seconds):
    return total_seconds / 3600.0


def fmt_float(value, decimals=2):
    return f"{value:.{decimals}f}"

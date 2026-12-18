from typing import Optional

from datetime import datetime, timezone


def stamp(written: Optional[str]) -> str:
    """
    A stored UTC timestamp as Discord's own "5 minutes ago"
    """
    try:
        moment = datetime.fromisoformat(written or "")
    except ValueError:
        return "some time ago"

    return f"<t:{int(moment.replace(tzinfo=timezone.utc).timestamp())}:R>"

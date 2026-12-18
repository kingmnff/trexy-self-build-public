"""
TREXY SELF - Session Manager
"""

from pathlib import Path
from typing import Optional
from loguru import logger

from config import settings


def session_exists() -> bool:
    session_file = settings.sessions_path / "trexy_self.session"
    return session_file.exists()


def get_session_path() -> Path:
    return settings.sessions_path / "trexy_self.session"


def delete_session() -> bool:
    """Dangerous: removes the session file."""
    path = get_session_path()
    if path.exists():
        path.unlink()
        # also journal
        journal = Path(str(path) + "-journal")
        if journal.exists():
            journal.unlink()
        logger.warning("Session file deleted")
        return True
    return False

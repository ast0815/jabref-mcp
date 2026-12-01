"""Find the library currently open in JabRef 5.x.

JabRef 5.x has no read API, and its remote-operation port only accepts command
line arguments - it cannot be queried for the open library. The GUI does however
record the focused library in its ``java.util.prefs`` store, which is readable
without touching JabRef. This module reads that value so the MCP server can
follow whatever the user has open instead of a fixed file list.

The preference is written promptly when a library gets focus, but it is cached
by ``(mtime, size)`` anyway because it is consulted before every read.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path
from threading import RLock

#: Preference keys holding the focused library, most specific first.
_LIBRARY_KEYS = ("lastFocused", "lastEdited")


def default_prefs_path() -> Path:
    """JabRef's java.util.prefs file for the current user.

    Flatpak builds see the host home directory (``--filesystem=home``), so the
    same path applies to packaged and Flatpak installs on Linux.
    """
    return Path.home() / ".java" / ".userPrefs" / "org" / "jabref" / "prefs.xml"


def _read_entries(prefs_path: Path) -> dict[str, str]:
    """Parse ``<entry key=... value=.../>`` nodes into a plain mapping."""
    root = ET.parse(prefs_path).getroot()
    entries: dict[str, str] = {}
    for node in root.iter("entry"):
        key = node.get("key")
        value = node.get("value")
        if key and value is not None:
            entries[key] = value
    return entries


def _usable(path: str | None) -> str | None:
    """Return ``path`` if it names an existing ``.bib`` file."""
    if not path:
        return None
    candidate = Path(path).expanduser()
    if candidate.suffix.lower() != ".bib":
        return None
    return str(candidate) if candidate.is_file() else None


class LibraryDetector:
    """Tracks the library JabRef currently has focused, with a cheap cache."""

    def __init__(self, prefs_path: str | os.PathLike[str] | None = None):
        self.prefs_path = Path(prefs_path).expanduser() if prefs_path else default_prefs_path()
        self._lock = RLock()
        self._cached_signature: tuple[int, int] | None = None
        self._cached_library: str | None = None

    def detect(self) -> str | None:
        """Path of the focused library, or ``None`` if it cannot be determined."""
        with self._lock:
            try:
                stat = self.prefs_path.stat()
            except OSError:
                self._cached_signature = None
                self._cached_library = None
                return None

            signature = (stat.st_mtime_ns, stat.st_size)
            if signature == self._cached_signature:
                return self._cached_library

            self._cached_signature = signature
            self._cached_library = self._detect_uncached()
            return self._cached_library

    def _detect_uncached(self) -> str | None:
        try:
            entries = _read_entries(self.prefs_path)
        except (OSError, ET.ParseError):
            return None

        for key in _LIBRARY_KEYS:
            found = _usable(entries.get(key))
            if found:
                return found

        # Fall back to the most recently used database that still exists.
        for path in (entries.get("recentDatabases") or "").split(";"):
            found = _usable(path.strip())
            if found:
                return found
        return None

"""
Disk-based cache with per-key TTL.

Used to avoid hammering APIs - historical daily data doesn't change within
the day, so caching it for hours dramatically reduces API calls.
"""
import json
import os
import time
from typing import Any, Optional


class DiskCache:
    """Simple JSON-on-disk cache with TTL per key."""

    def __init__(self, path: str = "cache.json"):
        self.path = path
        self._data: dict = {}
        self._load()

    def _load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, 'r', encoding='utf-8') as f:
                    self._data = json.load(f)
            except (json.JSONDecodeError, IOError):
                self._data = {}

    def _save(self):
        try:
            with open(self.path, 'w', encoding='utf-8') as f:
                json.dump(self._data, f, default=str)
        except IOError:
            pass

    def get(self, key: str) -> Optional[Any]:
        """Return cached value if not expired, else None."""
        entry = self._data.get(key)
        if not entry:
            return None
        if time.time() > entry.get('expires', 0):
            return None
        return entry.get('value')

    def set(self, key: str, value: Any, ttl_seconds: int):
        """Store value with expiration ttl_seconds from now."""
        self._data[key] = {
            'value': value,
            'expires': time.time() + ttl_seconds,
            'stored': time.time(),
        }
        self._save()

    def invalidate(self, key: str):
        if key in self._data:
            del self._data[key]
            self._save()

    def clear_expired(self):
        """Remove all expired entries."""
        now = time.time()
        keys_to_delete = [k for k, v in self._data.items() if v.get('expires', 0) < now]
        for k in keys_to_delete:
            del self._data[k]
        if keys_to_delete:
            self._save()

    def stats(self) -> dict:
        """Return cache statistics."""
        now = time.time()
        total = len(self._data)
        valid = sum(1 for v in self._data.values() if v.get('expires', 0) > now)
        return {'total': total, 'valid': valid, 'expired': total - valid}

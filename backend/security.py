"""Tiny login helpers: constant-time password check, login throttle.
No web-framework imports, so it can be unit-tested on its own."""
import hashlib
import hmac
import time

def check_password(given: str, expected: str) -> bool:
    a = hashlib.sha256((given or "").encode()).digest()
    b = hashlib.sha256((expected or "").encode()).digest()
    return hmac.compare_digest(a, b)


class Throttle:
    """Block an address after `limit` wrong passwords within `window` seconds."""

    def __init__(self, limit: int = 5, window: int = 300):
        self.limit, self.window, self.fails = limit, window, {}

    def _recent(self, key: str, now: float) -> list:
        xs = [t for t in self.fails.get(key, []) if now - t < self.window]
        if xs:
            self.fails[key] = xs
        else:
            self.fails.pop(key, None)
        return xs

    def blocked(self, key: str, now: float | None = None) -> bool:
        return len(self._recent(key, time.time() if now is None else now)) >= self.limit

    def fail(self, key: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._recent(key, now)
        self.fails.setdefault(key, []).append(now)

    def reset(self, key: str) -> None:
        self.fails.pop(key, None)

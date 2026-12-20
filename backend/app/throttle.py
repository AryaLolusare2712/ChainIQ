import hashlib
import math
import time

from fastapi import HTTPException, Request
from sqlalchemy import text

from .database import engine


def throttle(request: Request, email: str, action: str):
    address = request.client.host if request.client else "unknown"
    keys = [(f"{action}:ip:{address}", 120),
            (f"{action}:pair:{address}:{email.lower()}", 5)]
    retry_after = None
    with engine.begin() as conn:
        for key, limit in keys:
            timestamp = int(time.time() * 1000)
            digest = hashlib.sha256(key.encode()).hexdigest()
            conn.execute(text("""INSERT INTO auth_throttles (bucket_key, window_id, attempts)
                VALUES (:key, :window, 0) ON DUPLICATE KEY UPDATE window_id = :window"""),
                {"key": digest, "window": timestamp // 60000})
            # Account for time spent waiting for another request holding this bucket.
            timestamp = int(time.time() * 1000)
            conn.execute(text("DELETE FROM auth_attempts WHERE bucket_key=:key AND occurred_ms <= :cutoff"),
                         {"key": digest, "cutoff": timestamp - 60000})
            count, oldest = conn.execute(text("""SELECT COUNT(*), MIN(occurred_ms)
                FROM auth_attempts WHERE bucket_key=:key"""), {"key": digest}).one()
            if count >= limit:
                retry_after = max(1, math.ceil((oldest + 60000 - timestamp) / 1000))
                break
            conn.execute(text("INSERT INTO auth_attempts (bucket_key, occurred_ms) VALUES (:key, :timestamp)"),
                         {"key": digest, "timestamp": timestamp})
    if retry_after is not None:
        raise HTTPException(429, "Too many attempts. Try again later.",
                            headers={"Retry-After": str(retry_after)})

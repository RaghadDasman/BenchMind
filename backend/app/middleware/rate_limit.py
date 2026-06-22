"""
Rate limiting via slowapi.

Limits are applied per remote IP address (adjustable to per-user later).

Default limits:
  - POST /auth/register  →  10 requests / minute   (prevent account farming)
  - POST /auth/login     →  20 requests / minute   (prevent brute-force)
  - POST .../runs        →  30 requests / minute   (prevent pipeline abuse)
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address, default_limits=[])

from slowapi import Limiter
from slowapi.util import get_remote_address

# Module-level singleton — imported by both main.py (to register the exception
# handler) and routes.py (to apply per-route limits).
limiter = Limiter(key_func=get_remote_address)

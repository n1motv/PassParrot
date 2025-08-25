# src/PassParrot/totp.py
from typing import Optional
try:
    import pyotp
except Exception:
    pyotp = None

def current_totp(secret: Optional[str]) -> Optional[str]:
    if not secret or pyotp is None: return None
    try: return pyotp.TOTP(secret).now()
    except Exception: return None

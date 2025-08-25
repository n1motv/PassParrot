# src/PassParrot/clipboard.py
import threading, time
try:
    import pyperclip
except Exception:
    pyperclip = None

def copy_then_clear(text: str, seconds: int = 25):
    if pyperclip is None: return False
    pyperclip.copy(text)
    t = threading.Thread(target=_clear_after, args=(seconds,), daemon=True)
    t.start()
    return True

def _clear_after(seconds: int):
    time.sleep(max(1, int(seconds)))
    try: pyperclip.copy("")
    except Exception: pass

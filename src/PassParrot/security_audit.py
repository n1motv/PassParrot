# src/PassParrot/security_audit.py
from __future__ import annotations
import math, time, hashlib, threading
from typing import Dict, Any, List, Tuple, Optional

# zxcvbn optionnel
try:
    from zxcvbn import zxcvbn as zxc_analyze  # pip install zxcvbn
except Exception:
    zxc_analyze = None

# HTTP client (requests si dispo, sinon urllib)
try:
    import requests
except Exception:
    requests = None
import urllib.request, urllib.error

HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/{}"
USER_AGENT = "PassParrot/1.0 (+local audit)"
# cache local {sha1_hex_upper: count}
_PWN_CACHE: Dict[str, int] = {}

def _http_get(url: str, headers: Dict[str,str], timeout: float) -> str:
    """
    GET minimaliste compatible: utilise requests si dispo, sinon urllib.
    Retourne la réponse 'text' (utf-8). Exceptions remontées au caller.
    """
    if requests is not None:
        r = requests.get(url, headers=headers, timeout=timeout)
        r.raise_for_status()
        r.encoding = "utf-8"
        return r.text
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        return data.decode("utf-8", errors="replace")

def _pwned_count(password: str, *, timeout: float = 2.5) -> Tuple[bool, int]:
    """
    Vérifie si 'password' est dans Pwned Passwords via k-anonymity.
    - SHA1 hex en UPPERCASE
    - Envoie seulement le préfixe (5 premières lettres) au endpoint /range
    - Header Add-Padding: true (réponses 800-1000 lignes)
    Retourne (ok, count); ok=False si offline/erreur.
    """
    try:
        sha1 = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    except Exception:
        return False, 0

    if sha1 in _PWN_CACHE:
        return True, _PWN_CACHE[sha1]

    prefix, suffix = sha1[:5], sha1[5:]
    url = HIBP_RANGE_URL.format(prefix)
    headers = {
        "User-Agent": USER_AGENT,
        "Add-Padding": "true",  # renforce la confidentialité de la taille de réponse
    }
    try:
        text = _http_get(url, headers, timeout)
    except Exception:
        # offline ou échec → on marque comme non vérifié
        return False, 0

    leaked = 0
    # Réponse: lignes "SUFFIX:COUNT"
    for line in text.splitlines():
        try:
            suf, cnt = line.strip().split(":")
        except ValueError:
            continue
        if suf.upper() == suffix:
            try:
                leaked = int(cnt.strip())
            except Exception:
                leaked = 1
            break

    _PWN_CACHE[sha1] = leaked
    return True, leaked

def _char_classes(pw: str) -> Dict[str, bool]:
    has_lower = any("a" <= c <= "z" for c in pw)
    has_upper = any("A" <= c <= "Z" for c in pw)
    has_digit = any("0" <= c <= "9" for c in pw)
    has_symbol = any(not c.isalnum() for c in pw)
    return {"lower": has_lower, "upper": has_upper, "digit": has_digit, "symbol": has_symbol}

def _charspace_size(classes: Dict[str,bool]) -> int:
    size = 0
    if classes["lower"]:  size += 26
    if classes["upper"]:  size += 26
    if classes["digit"]:  size += 10
    if classes["symbol"]: size += 33  # approx ASCII punctuations
    return max(size, 1)

def _entropy_bits_estimate(pw: str, classes: Dict[str,bool]) -> float:
    """
    Estimation simple de l'entropie:
    - si zxcvbn dispo: bits = log2(guesses)
    - sinon: |pw| * log2(charspace) (approx)
    """
    if not pw:
        return 0.0
    if zxc_analyze is not None:
        try:
            r = zxc_analyze(pw)
            guesses_log10 = float(r.get("guesses_log10", 0.0))
            return guesses_log10 * 3.321928094887362  # log2(10)
        except Exception:
            pass
    # fallback
    space = _charspace_size(classes)
    return len(pw) * math.log2(space)

def _zxc_score(pw: str) -> int:
    """Score 0..4 (zxcvbn). Fallback: heuristique par longueur/classes."""
    if zxc_analyze is not None:
        try:
            return int(zxc_analyze(pw)["score"])
        except Exception:
            pass
    # fallback: très grossier mais stable
    L = len(pw)
    cls = _char_classes(pw)
    buckets = sum(1 for v in cls.values() if v)
    score = 0
    if L >= 8:  score += 1
    if L >= 12: score += 1
    if buckets >= 3: score += 1
    if L >= 16 and buckets == 4: score += 1
    return min(score, 4)

def _risk_score(entropy_bits: float, length: int, classes: Dict[str,bool],
                reused: bool, leaked: Optional[int], age_days: int, zscore: int) -> int:
    """
    Compose un score 0..100 (100 = très sûr). on part de 100 et on enlève des pénalités.
    """
    score = 100

    # zxcvbn
    penalty_by_z = {0: 50, 1: 35, 2: 20, 3: 10, 4: 0}
    score -= penalty_by_z.get(zscore, 20)

    # entropie
    if entropy_bits < 40:   score -= 20
    elif entropy_bits < 60: score -= 10
    elif entropy_bits < 80: score -= 5

    # longueur + classes
    if length < 8:   score -= 25
    elif length < 12: score -= 10
    missing = 4 - sum(1 for v in classes.values() if v)
    score -= 5 * missing

    # fuite (leaked)
    if leaked is not None:
        if leaked > 0:
            score -= 60 if leaked > 1000 else 40

    # réutilisation
    if reused:
        score -= 30

    # ancienneté
    if age_days > 365*2: score -= 20
    elif age_days > 365: score -= 10

    return max(0, min(100, score))

def _severity(score: int) -> str:
    if score < 40:  return "Critical"
    if score < 60:  return "High"
    if score < 80:  return "Medium"
    return "Low"

def _recommendations(pw: str, classes: Dict[str,bool], reused: bool,
                     leaked: Optional[int], age_days: int, zscore: int,
                     target_len: int = 14) -> List[str]:
    rec: List[str] = []
    L = len(pw)
    if leaked is not None and leaked > 0:
        rec.append("Ce mot de passe figure dans des fuites connues — change-le partout immédiatement.")
    if reused:
        rec.append("Évite la réutilisation : un mot de passe unique par site.")
    if zscore < 3 or L < target_len:
        rec.append(f"Allonge-le (≥ {target_len} caractères) ou utilise une passphrase.")
    if not classes.get("digit"):  rec.append("Ajoute des chiffres.")
    if not classes.get("upper"):  rec.append("Ajoute des majuscules.")
    if not classes.get("lower"):  rec.append("Ajoute des minuscules.")
    if not classes.get("symbol"): rec.append("Ajoute des symboles.")
    if age_days > 365:
        rec.append("Il est ancien : change-le et active le MFA si possible.")
    return list(dict.fromkeys(rec))  # dédoublonne en gardant l'ordre

def audit_vault(entries: List[Any], *, online: bool = True, timeout: float = 2.5) -> Dict[str, Any]:
    """
    Audit complet, compatible avec l'ancien retour :
    - weak: [entry_id]
    - reused: {entry_id_seed: [others]}
    - scores: {entry_id: zxcvbn_score_0to4}
    + details: par entrée (entropie, classes, âge, fuite, risque, recommandations)
    + groups: liste des groupes de réutilisation (ids)
    + meta: infos d'exécution
    """
    now = time.time()
    # 1) regrouper par password pour détecter réutilisations
    pw_groups: Dict[str, List[Any]] = {}
    for e in entries:
        pwd = getattr(e, "password", "") or ""
        if not pwd:
            continue
        pw_groups.setdefault(pwd, []).append(e)

    groups = [[x.id for x in lst] for lst in pw_groups.values() if len(lst) > 1]
    reused_dict: Dict[str, List[str]] = {}
    for g in groups:
        if not g: 
            continue
        reused_dict[g[0]] = g[1:]

    out_weak: List[str] = []
    out_scores: Dict[str, int] = {}
    details: Dict[str, Any] = {}

    # 2) si online: préparer check PwnedPassword sur mots de passe uniques (dedup)
    unique_pwds = list(pw_groups.keys())
    pwn_res: Dict[str, Tuple[bool, int]] = {}
    online_ok = False

    def query_one(pw: str):
        ok, cnt = _pwned_count(pw, timeout=timeout)
        pwn_res[pw] = (ok, cnt)

    if online and unique_pwds:
        try:
            # petit "warm-up" sur un préfixe fixe — si ça plante, on skippe (offline)
            ok, _ = _pwned_count("warmup-password-123", timeout=timeout)
            if ok:
                online_ok = True
        except Exception:
            online_ok = False

        if online_ok:
            # simple → séquentiel (les résultats sont mis en cache par sha1)
            for pw in unique_pwds:
                query_one(pw)

    # 3) passer chaque entrée
    for e in entries:
        eid = getattr(e, "id", None)
        if not eid:
            continue
        pw = getattr(e, "password", "") or ""
        length = len(pw)
        classes = _char_classes(pw)
        entropy_bits = _entropy_bits_estimate(pw, classes)
        zscore = _zxc_score(pw)
        age_secs = int(now - (getattr(e, "updated_at", None) or getattr(e, "created_at", now)))
        age_days = max(0, age_secs // 86400)
        is_reused = len(pw_groups.get(pw, [])) > 1

        leaked_count: Optional[int] = None
        if online_ok and pw:
            ok, cnt = pwn_res.get(pw, (False, 0))
            leaked_count = cnt if ok else None

        risk = _risk_score(entropy_bits, length, classes, is_reused, leaked_count, age_days, zscore)
        sev = _severity(risk)
        recs = _recommendations(pw, classes, is_reused, leaked_count, age_days, zscore)

        # compat 'weak' : comme avant, on marque "weak" si score<3 (zxcvbn) ou longueur<12
        if zscore < 3 or length < 12:
            out_weak.append(eid)

        out_scores[eid] = zscore
        details[eid] = {
            "length": length,
            "entropy_bits": round(entropy_bits, 1),
            "classes": classes,
            "age_days": age_days,
            "reused_with": [x.id for x in pw_groups.get(pw, []) if getattr(x, "id", None) != eid],
            "pwned": None if leaked_count is None else {"leaked": leaked_count > 0, "count": leaked_count},
            "risk": {"score": risk, "severity": sev},
            "recommendations": recs,
        }

    # 4) résultat final
    return {
        "weak": out_weak,
        "reused": reused_dict,
        "scores": out_scores,
        "details": details,
        "groups": groups,
        "meta": {
            "online_breach_check": bool(online_ok),
            "provider": "HIBP Pwned Passwords (k-anonymity)",
            "ts": int(now),
        },
    }

# src/PassParrot/password_gen.py
import secrets, string
from dataclasses import dataclass

@dataclass
class GeneratorOptions:
    length: int = 20
    upper: bool = True
    lower: bool = True
    digits: bool = True
    symbols: bool = False
    no_ambiguous: bool = True

AMBIGUOUS = set("Il1O0B8S5Z2")

def generate_password(opts: GeneratorOptions) -> str:
    pool = ""
    if opts.upper: pool += string.ascii_uppercase
    if opts.lower: pool += string.ascii_lowercase
    if opts.digits: pool += string.digits
    if opts.symbols: pool += "!@#$%^&*()-_=+[]{};:,.?/"
    if not pool: raise ValueError("Empty pool")
    if opts.no_ambiguous: pool = ''.join(ch for ch in pool if ch not in AMBIGUOUS)
    chars = []
    cats = []
    if opts.upper: cats.append(string.ascii_uppercase)
    if opts.lower: cats.append(string.ascii_lowercase)
    if opts.digits: cats.append(string.digits)
    if opts.symbols: cats.append("!@#$%^&*()-_=+[]{};:,.?/")
    for cat in cats:
        s = ''.join(ch for ch in cat if (not opts.no_ambiguous or ch not in AMBIGUOUS))
        if s: chars.append(secrets.choice(s))
    while len(chars) < opts.length:
        chars.append(secrets.choice(pool))
    for i in range(len(chars)-1, 0, -1):
        j = secrets.randbelow(i+1); chars[i], chars[j] = chars[j], chars[i]
    return ''.join(chars[:opts.length])

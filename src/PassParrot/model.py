
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict
import time, uuid, base64

@dataclass
class Attachment:
    filename: str
    content_b64: str

    @staticmethod
    def from_bytes(filename: str, data: bytes) -> "Attachment":
        return Attachment(filename=filename, content_b64=base64.b64encode(data).decode())

    def to_bytes(self) -> bytes:
        return base64.b64decode(self.content_b64.encode())

@dataclass
class Entry:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: str = "login"  # login | secure_note | card | identity
    title: str = ""
    username: str = ""
    password: str = ""
    url: str = ""
    notes: str = ""
    tags: List[str] = field(default_factory=list)

    # card fields
    card_number: Optional[str] = None
    card_expiry: Optional[str] = None
    card_cvv: Optional[str] = None

    # identity fields
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None

    # totp
    totp_secret: Optional[str] = None

    # attachments
    attachments: List[Attachment] = field(default_factory=list)

    created_at: float = field(default_factory=lambda: time.time())
    updated_at: float = field(default_factory=lambda: time.time())

    def to_dict(self) -> Dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: Dict) -> "Entry":
        atts = [Attachment(**a) for a in d.get("attachments", [])]
        d2 = dict(d); d2["attachments"] = atts
        return Entry(**d2)

"""R5: clinician accounts, sign-in tokens and per-patient access control.

Passcodes are not stored in the code: set MEDLINK_PASSCODE in your .env (or
shell). If it is unset, the demo passcode "medlink2026" is used so the
prototype runs out of the box. This is fine for simulated data only.
Sensors authenticate with a shared key (MEDLINK_DEVICE_KEY) if one is set.
"""

import hashlib
import hmac
import os
import secrets
import time

TOKEN_TTL_S = 8 * 60 * 60  # one clinical shift


def _ids(start, end):
    return [f"P{n:03d}" for n in range(start, end + 1)]


CLINICIANS = {
    "clinician_01": {"name": "Dr. 1", "patients": _ids(1, 15)},
    "clinician_02": {"name": "Dr. 2", "patients": _ids(16, 30)},
    "clinician_03": {"name": "Dr. 3", "patients": _ids(31, 45)},
    "clinician_04": {"name": "Dr. 4", "patients": _ids(46, 60)},
}

# Who looks after each patient (used to route alerts, R4)
CLINICIAN_FOR = {pid: cid for cid, c in CLINICIANS.items() for pid in c["patients"]}


def _hash(passcode: str) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", passcode.encode(), b"medlink-ipms", 100_000)


_PASSCODE_HASH = _hash(os.environ.get("MEDLINK_PASSCODE", "medlink2026"))
_tokens: dict[str, tuple[str, float]] = {}  # token -> (clinician_id, expires_at)


def login(clinician_id: str, passcode: str) -> str | None:
    if clinician_id not in CLINICIANS:
        _hash(passcode)  # same work either way, so timing doesn't reveal valid IDs
        return None
    if not hmac.compare_digest(_hash(passcode), _PASSCODE_HASH):
        return None
    token = secrets.token_urlsafe(32)
    _tokens[token] = (clinician_id, time.time() + TOKEN_TTL_S)
    return token


def clinician_for_token(token: str) -> str | None:
    entry = _tokens.get(token)
    if not entry:
        return None
    cid, expires = entry
    if time.time() > expires:
        _tokens.pop(token, None)
        return None
    return cid


def logout(token: str) -> None:
    _tokens.pop(token, None)


def can_view(clinician_id: str, patient_id: str) -> bool:
    return patient_id in CLINICIANS[clinician_id]["patients"]


def device_key_ok(key: str | None) -> bool:
    expected = os.environ.get("MEDLINK_DEVICE_KEY")
    if not expected:
        return True  # no key configured: open ingestion (local demo)
    return key is not None and hmac.compare_digest(key, expected)

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

ITERATIONS = 240_000
KEY_FILE = Path(".secret_key")


def load_key():
    env = os.environ.get("QA_SECRET_KEY")
    if env:
        return env.encode()
    if KEY_FILE.exists():
        stored = KEY_FILE.read_text().strip()
        if stored:
            return stored.encode()
    key = secrets.token_hex(32)
    try:
        KEY_FILE.write_text(key)
        os.chmod(KEY_FILE, 0o600)
    except OSError:
        pass
    return key.encode()


SECRET = load_key()


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"pbkdf2${ITERATIONS}${salt}${digest.hex()}"


def verify_password(password, stored):
    try:
        scheme, iterations, salt, digest = stored.split("$")
        if scheme != "pbkdf2":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    except ValueError:
        return False
    return hmac.compare_digest(calc.hex(), digest)


DUMMY_HASH = hash_password(secrets.token_hex(8))


def password_stamp(stored):
    return hashlib.sha256(stored.encode()).hexdigest()[:10]


def sign(payload):
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def unsign(token):
    try:
        body, sig = token.rsplit(".", 1)
        expected = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("e", 0) < time.time():
        return None
    return data
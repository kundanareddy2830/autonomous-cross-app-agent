"""Local account registry. Workspaces are selected only from authenticated sessions."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
from hmac import compare_digest
from pathlib import Path
import re
import secrets
import sqlite3
import time

from .local_artifacts import checked

SESSION_AGE = 12 * 3600
IDLE_AGE = 30 * 60


class AccountError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Profile:
    id: str
    email: str
    name: str
    theme: str

    def public(self):
        return {"workspace": self.id, "email": self.email, "name": self.name, "theme": self.theme}


def email_address(value):
    if not isinstance(value, str) or len(value) > 254:
        raise AccountError("Enter a valid email address.")
    value = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", value):
        raise AccountError("Enter a valid email address.")
    return value


def display_name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 64 or not value.isprintable():
        raise AccountError("Enter a display name of 1–64 characters.")
    return value.strip()


def password_bytes(value, *, new=False):
    if not isinstance(value, str) or len(value) > 128:
        raise AccountError("Enter a password of 12–128 characters." if new else "Invalid email or password.")
    raw = value.encode("utf-8")
    if new and len(value) < 12:
        raise AccountError("Enter a password of 12–128 characters.")
    return raw


def password_hash(raw, salt):
    return hashlib.scrypt(raw, salt=salt, n=2**17, r=8, p=1, dklen=32, maxmem=160 * 1024**2)


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def csrf_for(token):
    return digest("workspace-csrf:" + token)


class Accounts:
    def __init__(self, root: Path, *, now=time.time):
        self.root = root.absolute()
        self.root.mkdir(parents=True, exist_ok=True)
        checked(self.root)
        self.path = self.root / "accounts.sqlite"
        if self.path.exists() or self.path.is_symlink():
            checked(self.path, regular=True)
        elif any(self.root.iterdir()):
            raise ValueError("Choose a new account workspace root. Existing data stays in its original workspace.")
        self.users = self.root / "users"
        self.now = now
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, theme TEXT NOT NULL,
                    salt BLOB NOT NULL, hash BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
                    expires INTEGER NOT NULL, seen INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS limits (
                    key TEXT PRIMARY KEY, start INTEGER NOT NULL, count INTEGER NOT NULL
                );
            """)
        self.users.mkdir(exist_ok=True)
        checked(self.users)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def limit(self, key, maximum, seconds):
        now = int(self.now())
        with self.db() as db:
            db.execute("DELETE FROM limits WHERE start <= ?", (now - 3600,))
            row = db.execute("SELECT start,count FROM limits WHERE key=?", (key,)).fetchone()
            if row and row[0] + seconds > now:
                if row[1] >= maximum:
                    raise AccountError("Too many attempts. Wait and try again.", 429)
                db.execute("UPDATE limits SET count=count+1 WHERE key=?", (key,))
            else:
                db.execute("INSERT OR REPLACE INTO limits VALUES(?,?,1)", (key, now))

    def register(self, email, name, password, previous=None):
        self.limit("registration", 8, 600)
        email, name, raw = email_address(email), display_name(name), password_bytes(password, new=True)
        salt = secrets.token_bytes(16)
        profile = Profile(secrets.token_hex(16), email, name, "system")
        derived = password_hash(raw, salt)
        try:
            with self.db() as db:
                db.execute("INSERT INTO users VALUES(?,?,?,?,?,?)", (profile.id, email, name, "system", salt, derived))
                token = self._session(db, profile.id, previous)
        except sqlite3.IntegrityError:
            raise AccountError("Unable to register with that email. Try signing in.", 409) from None
        return profile, token

    def login(self, email, password, previous=None):
        self.limit("login", 24, 300)
        try:
            email = email_address(email)
        except AccountError:
            raise AccountError("Invalid email or password.", 401) from None
        self.limit("email:" + digest(email), 6, 300)
        raw = password_bytes(password)
        with self.db() as db:
            row = db.execute("SELECT id,email,name,theme,salt,hash FROM users WHERE email=?", (email,)).fetchone()
            candidate = password_hash(raw, row[4] if row else bytes(16))
            if row is None or not compare_digest(candidate, row[5]):
                raise AccountError("Invalid email or password.", 401)
            return Profile(*row[:4]), self._session(db, row[0], previous)

    def _session(self, db, identity, previous):
        now = int(self.now())
        db.execute("DELETE FROM sessions WHERE expires <= ? OR seen <= ?", (now, now - IDLE_AGE))
        if previous:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(previous),))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(token), identity, now + SESSION_AGE, now))
        return token

    def identity(self, token, *, touch=True):
        if not token:
            return None
        now = int(self.now())
        with self.db() as db:
            row = db.execute("""SELECT u.id,u.email,u.name,u.theme,s.seen FROM users u
                JOIN sessions s ON s.user_id=u.id WHERE s.token_hash=? AND s.expires>? AND s.seen>?""",
                (digest(token), now, now - IDLE_AGE)).fetchone()
            if row and touch and now - row[4] >= 60:
                db.execute("UPDATE sessions SET seen=? WHERE token_hash=?", (now, digest(token)))
        return Profile(*row[:4]) if row else None

    def logout(self, token):
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))

    def profile(self, profile, name, theme):
        name = display_name(name)
        if theme not in ("light", "dark", "system"):
            raise AccountError("Choose light, dark or system appearance.")
        with self.db() as db:
            db.execute("UPDATE users SET name=?,theme=? WHERE id=?", (name, theme, profile.id))
        return Profile(profile.id, profile.email, name, theme)

    def change_password(self, profile, current, new):
        self.limit("password:" + profile.id, 5, 300)
        current, new = password_bytes(current), password_bytes(new, new=True)
        with self.db() as db:
            salt, old = db.execute("SELECT salt,hash FROM users WHERE id=?", (profile.id,)).fetchone()
            if not compare_digest(old, password_hash(current, salt)):
                raise AccountError("Current password is incorrect.", 403)
            salt = secrets.token_bytes(16)
            db.execute("UPDATE users SET salt=?,hash=? WHERE id=?", (salt, password_hash(new, salt), profile.id))
            db.execute("DELETE FROM sessions WHERE user_id=?", (profile.id,))
            return self._session(db, profile.id, None)

    def workspace(self, profile):
        path = self.users / profile.id
        path.mkdir(exist_ok=True)
        checked(path)
        return path

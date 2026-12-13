"""Staff accounts and logins.

- Two roles. The **owner** sets the shop up (menu, UPI, operator voice, staff
  accounts, reset). **Staff** run the counter: slips, bills, hisaab, Smart.
- The first account is made on first start, from the login screen (or from
  OWNER_USERNAME / OWNER_PASSWORD in the environment), and is the owner.
- Passwords are hashed with scrypt (Python's standard library; no extra package).
- A login is a random token in an HttpOnly cookie, so page scripts can't read
  it. Only its SHA-256 is stored, so a copy of the database can't be used to
  log in. A script can send the same token as `Authorization: Bearer <token>`.
- Five wrong passwords for one username in five minutes locks that username
  for five minutes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Literal

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

from .config import settings
from .db import db, local_now

COOKIE = "ordersuno_session"
SESSION_DAYS = 30  # a counter tablet stays logged in for a month
Role = Literal["owner", "staff"]

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


# ---------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(key).decode()


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, key_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        key = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), **_SCRYPT)
        return hmac.compare_digest(key, base64.b64decode(key_b64))
    except (ValueError, TypeError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- models


class User(BaseModel):
    id: int
    username: str
    role: Role
    created_at: str
    last_login_at: str | None = None


class Credentials(BaseModel):
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        value = value.strip()
        if not 2 <= len(value) <= 32 or not all(c.isalnum() or c in "._-" for c in value):
            raise ValueError("Username: 2 to 32 letters, digits, dot, dash or underscore")
        return value


class NewUser(Credentials):
    role: Role = "staff"

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        return check_new_password(value)


def check_new_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password needs at least 8 characters")
    if len(value) > 200:
        raise ValueError("Password is too long")
    return value


def _user(row) -> User:
    return User(id=row["id"], username=row["username"], role=row["role"],
                created_at=row["created_at"], last_login_at=row["last_login_at"])


# ---------------------------------------------------------------- accounts


class Accounts:
    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def count(self) -> int:
        return db.one("SELECT COUNT(*) AS n FROM users")["n"]

    def needs_setup(self) -> bool:
        return self.count() == 0

    def list(self) -> list[User]:
        return [_user(r) for r in db.query("SELECT * FROM users ORDER BY role DESC, username")]

    def get(self, user_id: int) -> User | None:
        row = db.one("SELECT * FROM users WHERE id = ?", (user_id,))
        return _user(row) if row else None

    def create(self, username: str, password: str, role: Role) -> User:
        check_new_password(password)
        with db.tx() as conn:
            if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                raise HTTPException(409, f"Username {username} is taken")
            cur = conn.execute("INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                               (username, hash_password(password), role, local_now()))
            user_id = cur.lastrowid
        return self.get(user_id)  # type: ignore[return-value]

    def create_first_owner(self, username: str, password: str) -> User:
        """Only while there are no accounts at all; checked inside the same transaction."""
        check_new_password(password)
        with db.tx() as conn:
            if conn.execute("SELECT 1 FROM users").fetchone():
                raise HTTPException(409, "The shop already has an owner. Log in instead.")
            cur = conn.execute("INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, 'owner', ?)",
                               (username, hash_password(password), local_now()))
            user_id = cur.lastrowid
        return self.get(user_id)  # type: ignore[return-value]

    def delete(self, user_id: int, acting: User) -> None:
        target = self.get(user_id)
        if not target:
            raise HTTPException(404, "No such account")
        if target.id == acting.id:
            raise HTTPException(409, "You can't delete your own account")
        with db.tx() as conn:
            if target.role == "owner":
                owners = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'owner'").fetchone()[0]
                if owners <= 1:
                    raise HTTPException(409, "The shop needs at least one owner")
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    def password_matches(self, user_id: int, password: str) -> bool:
        row = db.one("SELECT password_hash FROM users WHERE id = ?", (user_id,))
        return bool(row) and check_password(password, row["password_hash"])

    def set_password(self, user_id: int, password: str) -> None:
        check_new_password(password)
        with db.tx() as conn:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), user_id))
            # A new password logs every device out.
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    # ------------------------------------------------------------ login

    def _locked(self, username: str) -> bool:
        tries = self._failures[username.lower()]
        while tries and time.monotonic() - tries[0] > 300:
            tries.popleft()
        return len(tries) >= 5

    def authenticate(self, username: str, password: str) -> User:
        if self._locked(username):
            raise HTTPException(429, "Too many wrong passwords. Wait 5 minutes and try again.")
        row = db.one("SELECT * FROM users WHERE username = ?", (username.strip(),))
        # Hash even for an unknown user, so the reply takes the same time either way.
        ok = check_password(password, row["password_hash"] if row else hash_password("x"))
        if not row or not ok:
            self._failures[username.lower()].append(time.monotonic())
            raise HTTPException(401, "Wrong username or password")
        self._failures.pop(username.lower(), None)
        with db.tx() as conn:
            conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (local_now(), row["id"]))
        return self.get(row["id"])  # type: ignore[return-value]

    def start_session(self, user: User) -> str:
        token = secrets.token_urlsafe(32)
        expires = (datetime.now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
        with db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at < ?", (local_now(),))
            conn.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                         (_token_hash(token), user.id, local_now(), expires))
        return token

    def end_session(self, token: str) -> None:
        with db.tx() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))

    def user_for_token(self, token: str | None) -> User | None:
        if settings.multi_counter:
            return PREVIEW_USER
        if not token:
            return None
        row = db.one("""SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id
                        WHERE sessions.token_hash = ? AND sessions.expires_at > ?""",
                     (_token_hash(token), local_now()))
        return _user(row) if row else None

    def seed_owner_from_env(self) -> None:
        """OWNER_USERNAME / OWNER_PASSWORD: make the first owner without the setup screen."""
        if settings.owner_username and settings.owner_password and self.needs_setup():
            self.create_first_owner(Credentials(username=settings.owner_username, password="x").username,
                                    settings.owner_password)


accounts = Accounts()


# ---------------------------------------------------------------- request helpers


# The online preview asks for no login: every visitor is the owner of their own
# counter (each has a private database, so nothing is shared).
PREVIEW_USER = User(id=0, username="preview", role="owner", created_at="2026-12-13T00:00:00")


def token_from(request_or_ws) -> str | None:
    header = request_or_ws.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request_or_ws.cookies.get(COOKIE)


def current_user(request: Request) -> User:
    user = getattr(request.state, "user", None) or accounts.user_for_token(token_from(request))
    if user is None:
        raise HTTPException(401, "Log in first")
    return user


def require_owner(user: User = Depends(current_user)) -> User:
    if user.role != "owner":
        raise HTTPException(403, "Only the shop owner can change this")
    return user

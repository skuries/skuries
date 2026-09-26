"""SQLite 저장소. 아이디/비밀번호/메모는 Fernet 으로 암호화해서 저장한다."""

import sqlite3
import time
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken


class StorageMismatch(Exception):
    pass


@dataclass
class Entry:
    id: int
    name: str  # "네이버, naver" 처럼 쉼표로 여러 이름(별칭)을 둘 수 있다
    username: str
    password: str
    memo: str

    @property
    def aliases(self) -> list[str]:
        return [n.strip() for n in self.name.split(",") if n.strip()]


class Storage:
    FIELDS = ("name", "username", "password", "memo")
    ENCRYPTED = ("username", "password", "memo")

    def __init__(self, path: str, key: str):
        self.fernet = Fernet(key.encode() if isinstance(key, str) else key)
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                username BLOB NOT NULL,
                password BLOB NOT NULL,
                memo BLOB NOT NULL,
                updated_at INTEGER NOT NULL
            )"""
        )
        self.conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value BLOB NOT NULL)")
        self.conn.commit()
        self._check_key()

    def _meta(self, key: str):
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def _set_meta(self, key: str, value) -> None:
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))
        self.conn.commit()

    def _check_key(self) -> None:
        """다른 암호화 키로 이 DB 를 열려고 하면 바로 멈춘다."""
        check = self._meta("key_check")
        if check is None:
            self._set_meta("key_check", self._enc("ok"))
            return
        try:
            self._dec(check)
        except InvalidToken:
            raise StorageMismatch("SECRET_KEY 가 이 DB 파일의 키와 달라요. 설정 파일을 확인하세요.")

    def bind_owner(self, bot_id: str) -> None:
        """DB 파일을 처음 연 봇에게 묶는다. 다른 봇이 같은 파일을 쓰면 멈춘다 (엄마/아빠 데이터 섞임 방지)."""
        owner = self._meta("owner_bot_id")
        if owner is None:
            self._set_meta("owner_bot_id", bot_id)
        elif owner != bot_id:
            raise StorageMismatch(
                f"이 DB 파일은 다른 봇(ID {owner}) 전용이에요. 봇마다 DB_PATH 를 따로 지정하세요."
            )

    def users(self) -> set[int]:
        """초대 링크로 등록된 사용자 ID 들."""
        raw = self._meta("users")
        return {int(x) for x in raw.split(",") if x} if raw else set()

    def invite_used(self) -> bool:
        return self._meta("invite_used") is not None

    def claim_invite(self, user_id: int) -> None:
        """초대 링크는 한 번만 쓸 수 있다. 처음 누른 사람이 이 봇의 주인이 된다."""
        self._set_meta("users", ",".join(str(u) for u in sorted(self.users() | {user_id})))
        self._set_meta("invite_used", "1")

    def _enc(self, value: str) -> bytes:
        return self.fernet.encrypt(value.encode())

    def _dec(self, value: bytes) -> str:
        return self.fernet.decrypt(value).decode()

    def _row(self, row) -> Entry:
        return Entry(row[0], row[1], self._dec(row[2]), self._dec(row[3]), self._dec(row[4]))

    def add(self, name: str, username: str, password: str, memo: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO entries (name, username, password, memo, updated_at) VALUES (?, ?, ?, ?, ?)",
            (name, self._enc(username), self._enc(password), self._enc(memo), int(time.time())),
        )
        self.conn.commit()
        return cur.lastrowid

    def get(self, entry_id: int) -> Entry | None:
        row = self.conn.execute(
            "SELECT id, name, username, password, memo FROM entries WHERE id = ?", (entry_id,)
        ).fetchone()
        return self._row(row) if row else None

    def all(self) -> list[Entry]:
        rows = self.conn.execute(
            "SELECT id, name, username, password, memo FROM entries ORDER BY name"
        ).fetchall()
        return [self._row(r) for r in rows]

    def update(self, entry_id: int, field: str, value: str) -> bool:
        if field not in self.FIELDS:
            raise ValueError(f"unknown field: {field}")
        stored = self._enc(value) if field in self.ENCRYPTED else value
        cur = self.conn.execute(
            f"UPDATE entries SET {field} = ?, updated_at = ? WHERE id = ?",
            (stored, int(time.time()), entry_id),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def delete(self, entry_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        self.conn.commit()
        return cur.rowcount > 0

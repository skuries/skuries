"""SQLite 저장소. 아이디/비밀번호/메모는 Fernet 으로 암호화해서 저장한다."""

import sqlite3
import time
from dataclasses import dataclass

from cryptography.fernet import Fernet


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
        self.conn.commit()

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

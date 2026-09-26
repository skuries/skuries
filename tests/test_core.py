import sqlite3

import pytest
from cryptography.fernet import Fernet

import search
from storage import Storage


@pytest.fixture
def db(tmp_path):
    s = Storage(str(tmp_path / "t.db"), Fernet.generate_key().decode())
    s.add("네이버, naver", "mom01", "pw!1")
    s.add("카카오", "mom@kakao.com", "kk2")
    s.add("국민은행", "mom_kb", "kb3", "인증서 비번 따로")
    s.add("신한은행", "mom_sh", "sh4")
    return s


def names(results):
    return [e.name for _, e in results]


@pytest.mark.parametrize(
    "query, expected",
    [
        ("네이버", "네이버, naver"),
        ("NAVER", "네이버, naver"),
        ("www.naver.com", "네이버, naver"),
        ("네이바", "네이버, naver"),  # 오타
        ("카카오톡", "카카오"),  # 포함
        ("국민", "국민은행"),
        ("국민 은행", "국민은행"),
    ],
)
def test_find_best(db, query, expected):
    results = search.find(query, db.all())
    assert results and results[0][1].name == expected
    assert search.is_confident(results)


def test_ambiguous_asks_to_pick(db):
    results = search.find("은행", db.all())
    assert set(names(results)) == {"국민은행", "신한은행"}
    assert not search.is_confident(results)


def test_no_match(db):
    assert search.find("쿠팡", db.all()) == []


def test_crud_and_encryption(db, tmp_path):
    e = search.find("국민", db.all())[0][1]
    assert (e.username, e.password, e.memo) == ("mom_kb", "kb3", "인증서 비번 따로")
    assert db.update(e.id, "password", "new-pw")
    assert db.get(e.id).password == "new-pw"
    raw = sqlite3.connect(str(tmp_path / "t.db")).execute("SELECT password FROM entries").fetchall()
    assert all(b"new-pw" not in r[0] for r in raw)  # 평문으로 저장되지 않음
    assert db.delete(e.id)
    assert db.get(e.id) is None
    with pytest.raises(ValueError):
        db.update(1, "id; DROP TABLE entries", "x")


def test_app_builds(db):
    import bot

    app = bot.build_app("123:ABC", db, {1}, 0)
    assert app.handlers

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


def test_db_bound_to_one_bot(tmp_path):
    from storage import StorageMismatch

    key = Fernet.generate_key().decode()
    path = str(tmp_path / "mom.db")
    Storage(path, key).bind_owner("111")
    Storage(path, key).bind_owner("111")  # 같은 봇은 OK
    with pytest.raises(StorageMismatch):
        Storage(path, key).bind_owner("222")  # 아빠 봇이 엄마 DB 를 열면 거부


def test_wrong_key_rejected(tmp_path):
    from storage import StorageMismatch

    path = str(tmp_path / "mom.db")
    Storage(path, Fernet.generate_key().decode())
    with pytest.raises(StorageMismatch):
        Storage(path, Fernet.generate_key().decode())


def test_load_env_file(tmp_path, monkeypatch):
    import bot

    f = tmp_path / "mom.env"
    f.write_text("# 주석\nDB_PATH=mom.db\nALLOWED_USER_IDS='1,2'\n", encoding="utf-8")
    monkeypatch.delenv("DB_PATH", raising=False)
    bot.load_env_file(str(f))
    import os

    assert os.environ["DB_PATH"] == "mom.db" and os.environ["ALLOWED_USER_IDS"] == "1,2"


def test_invite_is_one_time(tmp_path):
    key = Fernet.generate_key().decode()
    path = str(tmp_path / "mom.db")
    s = Storage(path, key)
    assert not s.invite_used() and s.users() == set()
    s.claim_invite(7)
    again = Storage(path, key)  # 재시작해도 유지
    assert again.invite_used() and again.users() == {7}


def test_app_loads_saved_owner(db):
    import bot

    db.claim_invite(42)
    app = bot.build_app("123:ABC", db, set(), 0, "code")
    assert app.bot_data["allowed_ids"] == {42}


def test_skip_leaves_field_empty():
    import bot

    assert bot.skip_or(bot.BTN_SKIP) == ""
    assert bot.skip_or(" 모름 ") == ""
    assert bot.skip_or("mom01") == "mom01"


def test_entry_with_missing_fields_is_readable(db):
    import bot

    e = db.get(db.add("다음", "", ""))
    text = bot.format_entry(e)
    assert "아이디: (아직 없음" in text and "비밀번호: (아직 없음" in text

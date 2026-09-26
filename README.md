# 부모님 비밀번호 알림 텔레그램 봇

부모님이 사이트 이름만 보내면 그 사이트의 **아이디 / 비밀번호**를 알려주는 텔레그램 봇입니다.

- `네이버`, `naver`, `네이바`(오타), `www.naver.com` 처럼 **비슷하게만 써도** 찾아줍니다.
- 애매하면(예: `은행` → 국민은행, 신한은행) 버튼으로 고르게 합니다.
- 화면 아래 큰 버튼으로 **➕ 등록 / ✏️ 수정 / 🗑 삭제 / 📋 목록** 을 할 수 있습니다.
- 등록된 가족(텔레그램 ID)만 쓸 수 있고, 데이터는 **암호화**되어 저장됩니다.

## 사용 화면

```
엄마: 네이버
봇:  🔐 네이버, naver
     아이디: mom01
     비밀번호: secret!1
     (글자를 누르면 복사돼요)
```

등록: `➕ 등록` → 사이트 이름 → 아이디 → 비밀번호 → 메모(없으면 "없음").
사이트 이름에 `네이버, naver` 처럼 쉼표로 여러 이름을 넣으면 어느 이름으로도 찾을 수 있습니다.
입력한 비밀번호 메시지는 봇이 대화창에서 바로 지웁니다.

## 설치 & 실행

1. 텔레그램에서 **@BotFather** → `/newbot` 으로 봇을 만들고 토큰을 받습니다.
2. 설치:
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   python bot.py --genkey      # 나온 값을 .env 의 SECRET_KEY 에 붙여넣기
   ```
3. `.env` 에 `TELEGRAM_BOT_TOKEN` 을 넣고 실행합니다:
   ```bash
   set -a; source .env; set +a
   python bot.py
   ```
4. 부모님과 본인이 봇에게 아무 말이나 보내면 **텔레그램 ID** 를 알려줍니다.
   그 숫자들을 `.env` 의 `ALLOWED_USER_IDS` 에 쉼표로 적고 봇을 다시 시작하세요.

봇은 계속 켜져 있어야 하므로 집 PC, 라즈베리파이, 또는 작은 클라우드 서버에서
`systemd` / `tmux` / Docker 등으로 상시 실행하세요.

## 설정 (`.env`)

| 이름 | 설명 |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather 에게 받은 토큰 |
| `ALLOWED_USER_IDS` | 봇을 쓸 수 있는 텔레그램 ID (쉼표 구분). 비어 있으면 아무도 못 씀 |
| `SECRET_KEY` | 암호화 키 (`python bot.py --genkey`). **잃어버리면 저장된 비밀번호를 복구할 수 없습니다** |
| `DB_PATH` | 데이터 파일 경로 (기본 `passwords.db`) |
| `AUTO_DELETE_SECONDS` | 비밀번호 메시지를 N초 뒤 자동 삭제 (0 = 삭제 안 함) |

## 보안 주의사항

- 텔레그램 봇 대화는 **종단간 암호화가 아닙니다.** 텔레그램 서버에 대화가 남을 수 있으니
  은행 공동인증서 비밀번호처럼 아주 중요한 것은 넣지 않는 걸 권합니다.
  `AUTO_DELETE_SECONDS` 를 켜면 대화창에 남는 시간을 줄일 수 있습니다.
- `.env` 와 `passwords.db` 는 git 에 올리지 마세요 (`.gitignore` 에 포함됨).
- `passwords.db` 는 가끔 백업하고, `SECRET_KEY` 는 따로 안전한 곳에 적어두세요.
- 부모님 폰에 텔레그램 잠금(설정 → 개인정보 및 보안 → 암호 잠금)을 걸어두면 더 안전합니다.

## 테스트

```bash
pip install pytest
pytest
```

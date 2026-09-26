"""처음 한 번만 실행하는 설치 도우미.

봇 토큰만 붙여넣으면 암호화 키, 설정 파일, 초대 링크, 자동 시작까지 알아서 만든다.
이미 만든 설정 파일은 절대 덮어쓰지 않는다 (덮어쓰면 저장된 비밀번호를 못 읽게 됨).
"""

import json
import os
import secrets
import subprocess
import sys
import urllib.request
from pathlib import Path

from cryptography.fernet import Fernet

from storage import Storage

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
BOTS = [("mom", "엄마"), ("dad", "아빠")]


def get_bot_username(token: str) -> str | None:
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=15) as r:
            data = json.load(r)
        return data["result"]["username"] if data.get("ok") else None
    except Exception:
        return None


def read_env(path: Path) -> dict[str, str]:
    env = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def ask_yes(question: str) -> bool:
    return input(f"{question} (y/n): ").strip().lower() in ("y", "yes", "ㅇ", "네", "예")


def setup_bot(key: str, who: str, used_tokens: set[str]) -> str | None:
    env_path = HERE / f"{key}.env"
    if env_path.exists():
        env = read_env(env_path)
        used_tokens.add(env.get("TELEGRAM_BOT_TOKEN", ""))
        print(f"\n[{who} 봇] 이미 설정되어 있어요. 그대로 둘게요.")
        db = Path(env.get("DB_PATH", ""))
        if db.is_file() and Storage(str(db), env["SECRET_KEY"]).invite_used():
            print("        주인도 이미 등록됐어요.")
            return None
        username = get_bot_username(env.get("TELEGRAM_BOT_TOKEN", ""))
        return f"https://t.me/{username}?start={env.get('INVITE_CODE', '')}" if username else None

    print(f"\n[{who} 봇] BotFather 에게 받은 토큰을 붙여넣고 Enter 를 누르세요.")
    print("        (건너뛰려면 그냥 Enter)")
    while True:
        token = input("토큰: ").strip()
        if not token:
            return None
        if token in used_tokens:
            print("❌ 다른 봇과 같은 토큰이에요. 엄마 봇과 아빠 봇은 따로 만들어야 해요.")
            continue
        username = get_bot_username(token)
        if username:
            break
        print("❌ 토큰이 맞지 않거나 인터넷 연결이 안 돼요. 다시 붙여넣어 주세요.")

    used_tokens.add(token)
    invite = secrets.token_urlsafe(12).replace("-", "").replace("_", "")
    DATA.mkdir(exist_ok=True)
    env_path.write_text(
        "\n".join(
            [
                f"# {who} 전용 봇 설정. 이 파일과 SECRET_KEY 를 잃어버리면 저장된 비밀번호를 복구할 수 없어요.",
                f"TELEGRAM_BOT_TOKEN={token}",
                f"SECRET_KEY={Fernet.generate_key().decode()}",
                f"DB_PATH={DATA / f'{key}.db'}",
                f"INVITE_CODE={invite}",
                "ALLOWED_USER_IDS=",
                "AUTO_DELETE_SECONDS=0",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"✅ @{username} 설정 완료")
    return f"https://t.me/{username}?start={invite}"


def install_autostart_windows() -> None:
    startup = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup"
    pythonw = HERE / ".venv/Scripts/pythonw.exe"
    vbs = startup / "parents-password-bot.vbs"
    vbs.write_text(
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f'sh.CurrentDirectory = "{HERE}"\r\n'
        f'sh.Run """{pythonw}"" ""{HERE / "run_all.py"}""", 0, False\r\n',
        encoding="utf-16",
    )
    print("✅ 컴퓨터를 켜면 봇이 자동으로 시작돼요.")


def start_now() -> None:
    if os.name == "nt":
        pythonw = HERE / ".venv/Scripts/pythonw.exe"
        exe = str(pythonw if pythonw.exists() else sys.executable)
        subprocess.Popen([exe, str(HERE / "run_all.py")], cwd=HERE, creationflags=subprocess.DETACHED_PROCESS)
    else:
        subprocess.Popen(
            [sys.executable, str(HERE / "run_all.py")], cwd=HERE, start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    print("✅ 봇을 켰어요.")


def main() -> None:
    print("=" * 50)
    print(" 부모님 비밀번호 봇 설치")
    print("=" * 50)
    links = {}
    used: set[str] = set()
    for key, who in BOTS:
        link = setup_bot(key, who, used)
        if link:
            links[who] = link

    if not links:
        print("\n설정된 봇이 없어요. 토큰을 준비해서 다시 실행해 주세요.")
        return

    if os.name == "nt":
        install_autostart_windows()
        if ask_yes("\n컴퓨터가 절전 모드로 들어가면 봇이 멈춰요. 절전 모드를 끌까요?"):
            subprocess.run(["powercfg", "/change", "standby-timeout-ac", "0"])
            subprocess.run(["powercfg", "/change", "hibernate-timeout-ac", "0"])
            print("✅ 절전 모드를 껐어요 (모니터는 꺼져도 괜찮아요).")
    elif "--service" not in sys.argv:
        print(f"\n자동 시작: 'crontab -e' 에 다음 줄을 추가하세요\n  @reboot cd {HERE} && {sys.executable} run_all.py")

    # 리눅스 서버에서는 install.sh 가 systemd 서비스로 켜 준다
    if "--service" not in sys.argv:
        start_now()

    lines = ["부모님께 아래 링크를 각각 카톡으로 보내세요.",
             "링크를 누르고 '시작'을 누른 첫 사람이 그 봇의 주인이 되고, 그 뒤로는 링크가 막혀요.",
             "⚠️ 본인이 먼저 누르면 본인이 주인이 되니 누르지 마세요!", ""]
    lines += [f"{who}: {link}" for who, link in links.items()]
    text = "\n".join(lines)
    (HERE / "초대링크.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + "=" * 50 + "\n" + text + "\n" + "=" * 50)
    print("(이 내용은 '초대링크.txt' 파일에도 저장했어요.)")


if __name__ == "__main__":
    main()

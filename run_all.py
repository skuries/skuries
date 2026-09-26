"""설정 파일(mom.env, dad.env 등)마다 봇을 하나씩 띄우고, 꺼지면 다시 켠다.

    python run_all.py          # 모든 봇 실행 (이미 실행 중이면 아무것도 안 함)
    python run_all.py --stop   # 모든 봇 종료
"""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG_DIR = HERE / "logs"
PID_FILE = HERE / "logs" / "running.pid"
LOCK_PORT = 47631  # 두 번 실행되는 것을 막기 위한 잠금용 포트
RESTART_DELAY = 30


def env_files() -> list[Path]:
    return sorted(p for p in HERE.glob("*.env") if p.name != ".env.example")


def stop() -> None:
    if not PID_FILE.exists():
        print("실행 중인 봇이 없어요.")
        return
    pids = [int(x) for x in PID_FILE.read_text().split() if x.strip()]
    for pid in pids:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
            else:
                os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    PID_FILE.unlink(missing_ok=True)
    print("봇을 모두 껐어요.")


def main() -> None:
    if "--stop" in sys.argv:
        stop()
        return

    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        print("이미 실행 중이에요.")
        return

    files = env_files()
    if not files:
        sys.exit("설정 파일(mom.env 등)이 없어요. 먼저 setup 을 실행하세요.")

    LOG_DIR.mkdir(exist_ok=True)
    # 창 없이 실행(pythonw)될 때도 같은 폴더의 python 으로 봇을 띄운다
    python = sys.executable.replace("pythonw.exe", "python.exe")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    procs: dict[Path, subprocess.Popen] = {}

    def start(env: Path) -> None:
        log = open(LOG_DIR / f"{env.stem}.log", "a", encoding="utf-8")
        env_vars = dict(os.environ, PYTHONIOENCODING="utf-8")
        procs[env] = subprocess.Popen(
            [python, str(HERE / "bot.py"), str(env)],
            cwd=HERE, stdout=log, stderr=subprocess.STDOUT, env=env_vars, creationflags=flags,
        )

    def write_pids() -> None:
        PID_FILE.write_text("\n".join(str(p) for p in [os.getpid(), *(p.pid for p in procs.values())]))

    for env in files:
        start(env)
    write_pids()

    def shutdown(*_):
        for p in procs.values():
            p.terminate()
        PID_FILE.unlink(missing_ok=True)
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    while True:
        time.sleep(5)
        for env, p in list(procs.items()):
            if p.poll() is not None:
                time.sleep(RESTART_DELAY)  # 인터넷이 끊겼을 때 너무 자주 재시작하지 않도록
                start(env)
                write_pids()


if __name__ == "__main__":
    main()

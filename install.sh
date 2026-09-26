#!/usr/bin/env bash
# 리눅스 서버(Vultr 등)용 설치 스크립트. 봇을 systemd 서비스로 등록해서
# 서버가 재부팅돼도, 봇이 죽어도 자동으로 다시 켜지게 한다.
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd)"
SERVICE=parents-pwbot

if ! python3 -m venv --help >/dev/null 2>&1; then
  echo "python3-venv 를 설치할게요."
  sudo apt-get update -qq && sudo apt-get install -y -qq python3-venv
fi

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
.venv/bin/python setup.py --service

# 비밀번호 파일은 이 사용자만 읽을 수 있게
chmod 600 ./*.env 2>/dev/null || true
[ -d data ] && chmod 700 data

sudo tee /etc/systemd/system/$SERVICE.service >/dev/null <<UNIT
[Unit]
Description=Parents password Telegram bots
After=network-online.target
Wants=network-online.target

[Service]
User=$(id -un)
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python $DIR/run_all.py
Restart=always
RestartSec=10
# 서버의 다른 서비스와 섞이지 않도록 제한
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$DIR
PrivateTmp=true
MemoryMax=300M

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now $SERVICE
sudo systemctl restart $SERVICE
echo
echo "✅ 봇이 서비스로 실행 중이에요."
echo "   상태 보기:  sudo systemctl status $SERVICE"
echo "   로그 보기:  tail -f $DIR/logs/mom.log"
echo "   끄기:       sudo systemctl stop $SERVICE"

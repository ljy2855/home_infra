#!/usr/bin/env bash
# soyo-watch를 NCP 워커에 설치하고 timer를 켠다. 노트북에서 실행한다.
#   ./install.sh root@"$(terraform -chdir=ncp output -raw worker_public_ip)"
# 설치하는 것: /usr/local/sbin/soyo-watch, /etc/systemd/system/soyo-watch.{service,timer},
# /etc/soyo-watch/(0700, 웹훅은 따로 넣는다). kubelet·containerd·WireGuard는 건드리지 않는다.
set -euo pipefail
host="${1:?사용법: ./install.sh root@<NCP 워커 공인 IP>}"
here="$(cd "$(dirname "$0")" && pwd)"

scp -q "$here/soyo-watch" "$here/soyo-watch.service" "$here/soyo-watch.timer" "$host:/tmp/"
ssh "$host" bash -s <<'REMOTE'
set -euo pipefail
install -m 0755 /tmp/soyo-watch /usr/local/sbin/soyo-watch
install -m 0644 /tmp/soyo-watch.service /tmp/soyo-watch.timer /etc/systemd/system/
install -d -m 0700 /etc/soyo-watch
rm -f /tmp/soyo-watch /tmp/soyo-watch.service /tmp/soyo-watch.timer
systemd-analyze verify /etc/systemd/system/soyo-watch.service /etc/systemd/system/soyo-watch.timer
systemctl daemon-reload
systemctl enable --now soyo-watch.timer
systemctl list-timers soyo-watch.timer --no-pager
if [ -s /etc/soyo-watch/webhook ]; then echo "webhook: 있음"; else echo "webhook: 없음 (알림은 journal에만 출력)"; fi
REMOTE

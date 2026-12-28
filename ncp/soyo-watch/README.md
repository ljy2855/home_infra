# soyo-watch

NCP 워커(`k8s-ncp-worker`)에서 홈 컨트롤 플레인 `soyo`(`172.16.1.21`)가 응답하는지 1분마다 보고,
멈추면 디스코드로 알린다. 집 밖에 있는 노드에서 보므로 soyo 전원이 나가거나 집 네트워크가 끊겨도
알림이 나간다.

| 파일 (repo) | 설치 위치 (NCP 워커) |
|---|---|
| `soyo-watch` (Python 3, 표준 라이브러리만) | `/usr/local/sbin/soyo-watch` |
| `soyo-watch.service` (oneshot, root + 샌드박스) | `/etc/systemd/system/soyo-watch.service` |
| `soyo-watch.timer` (부팅 2분 뒤부터 1분마다) | `/etc/systemd/system/soyo-watch.timer` |
| — | `/var/lib/soyo-watch/state.json` 상태·전송 대기 알림 |
| — | `/etc/soyo-watch/webhook` 디스코드 웹훅 URL (root 0600, repo에 없음) |
| — | `/etc/soyo-watch/env` 설정 덮어쓰기 (선택) |

## 동작

- 한 회차: soyo TCP `6443`과 `22`에 연결해 본다. **둘 다** 실패해야 실패로 센다(연결 시간 제한 3초).
- **연속 3회** 실패하면 다운으로 판정하고 알림을 **한 번** 보낸다. 다운이 이어지는 동안은 더 보내지 않는다.
  알림에는 감지 시각(KST), 첫 실패 시각, WireGuard 마지막 handshake 경과, 평일 08:30~15:30이면
  "자동매매 중단 상태" 강조가 들어간다.
- 다시 응답하면 복구 알림을 한 번 보낸다(다운 지속 시간, 장중과 겹친 시간).
- 판정과 전송 대기 알림은 상태 파일에 남는다. 노드가 재부팅돼도 같은 다운을 다시 알리지 않는다.
- 디스코드 전송이 실패하면 journal에 남기고 다음 회차에 순서대로 다시 보낸다(최대 20건 보관).
- 웹훅 파일이 없으면 보내지 않고 journal에 문구만 출력한다(dry-run과 같음).

**인증서 만료 (1시간에 한 번).** 2026-12-27에 kubeadm 1년 인증서가 만료돼 controller-manager·scheduler가
API에 붙지 못하고 CronJob이 하루 멈췄다. 이때 TCP는 열려 있어 위 점검으로는 잡지 못했다. 그래서 아래 둘의 만료 시각도 본다.

| 대상 | 읽는 법 | 왜 |
|---|---|---|
| soyo `6443` serving cert (kube-apiserver) | TLS로 인증서만 받아 `openssl`로 만료일을 읽는다(검증하지 않으므로 만료된 것도 읽힌다) | kubeadm 인증서(apiserver·etcd·admin.conf·controller-manager·scheduler)는 모두 같은 날 발급·만료된다 |
| 이 노드 `/var/lib/kubelet/pki/kubelet-client-current.pem` | `openssl x509 -enddate` (같은 파일의 키는 읽거나 출력하지 않는다) | 자동 회전이 멈추면(controller-manager 장애 등) 노드가 끊긴다 |

- **30·14·7·3·1일** 남았을 때와 **만료됐을 때** 기준마다 한 번 알린다. 처음 본 시점에 이미 여러 기준을 지났으면 한 건만 보낸다.
- 알린 뒤 만료일이 바뀌면(갱신) "갱신 확인"을 한 번 보낸다. 알린 적 없이 바뀐 것(kubelet 정기 회전)은 조용히 넘어간다.
- 6443이 응답하지 않는 회차는 인증서 점검을 건너뛴다(다운 알림이 따로 나간다). 읽기 실패는 journal에만 남긴다.

**원인 범위.** soyo는 집 쪽 WireGuard 끝점(`wg1`, `192.168.200.1`)이고 NCP 워커가 집 LAN에 닿는 길도
이 터널뿐이다. 그래서 soyo가 꺼진 것인지 집 공유기·인터넷이 끊긴 것인지 여기서는 구분하지 못하고,
알림도 "soyo 전원 / 집 네트워크 확인 필요"로 적는다. 집 공인 IP는 ping에 응답하지 않아 보조 판단에 쓰지 않는다.

## 설치·갱신

repo 루트에서:

```bash
ncp/soyo-watch/install.sh root@"$(terraform -chdir=ncp output -raw worker_public_ip)"
```

파일 세 개를 복사하고 `systemctl enable --now soyo-watch.timer`만 한다. kubelet·containerd·WireGuard·k8s
워크로드는 건드리지 않는다.

웹훅은 kiwoom-watcher가 쓰는 것과 같은 것을 쓴다(값을 화면에 띄우지 않고 바로 옮긴다):

```bash
kubectl -n tools get secret kiwoom-watcher-env -o jsonpath='{.data.DISCORD_WEBHOOK_URL}' | base64 -d \
  | ssh root@<NCP 워커> 'install -D -m600 /dev/stdin /etc/soyo-watch/webhook'
ssh root@<NCP 워커> soyo-watch --test-message     # 디스코드에 시험 메시지 1건
```

## 설정과 시험

옵션은 명령줄 또는 `/etc/soyo-watch/env`(`KEY=값`)로 바꾼다.

| 옵션 | 환경변수 | 기본값 |
|---|---|---|
| `--target` | `SOYO_WATCH_TARGET` | `172.16.1.21` |
| `--ports` | `SOYO_WATCH_PORTS` | `6443,22` |
| `--threshold` | `SOYO_WATCH_THRESHOLD` | `3` |
| `--connect-timeout` | `SOYO_WATCH_CONNECT_TIMEOUT` | `3` (초) |
| `--wg-iface` | `SOYO_WATCH_WG_IFACE` | `wg0` |
| `--state-file` | `SOYO_WATCH_STATE_FILE` | `/var/lib/soyo-watch/state.json` |
| `--webhook-file` | `SOYO_WATCH_WEBHOOK_FILE` | `/etc/soyo-watch/webhook` |
| `--cert-port` | `SOYO_WATCH_CERT_PORT` | `6443` (0이면 serving cert 점검 끔) |
| `--cert-files` | `SOYO_WATCH_CERT_FILES` | `/var/lib/kubelet/pki/kubelet-client-current.pem` (쉼표 구분, 빈 값이면 끔) |
| `--cert-days` | `SOYO_WATCH_CERT_DAYS` | `30,14,7,3,1,0` (0 = 만료) |
| `--cert-interval` | `SOYO_WATCH_CERT_INTERVAL` | `3600` (초) |
| `--dry-run` | | 보내지 않고 출력. `--state-file`을 주지 않으면 실제 상태 대신 `/tmp/soyo-watch-dryrun/`을 쓴다 |
| `--test-message` | | 점검 없이 시험 메시지 1건만 보낸다 |

없는 IP로 흐름을 볼 때(실제 상태는 건드리지 않음):

```bash
for i in 1 2 3 4 5; do soyo-watch --dry-run --target 172.16.1.250 --state-file /tmp/t.json; done
# 3회째에 다운 알림 1건, 4·5회째는 조용함
```

인증서 알림 문구 미리 보기(실제 상태는 건드리지 않음): `soyo-watch --dry-run --state-file /tmp/c.json --cert-interval 0 --cert-days 400`

로직 시험(노트북): `python3 -m unittest ncp/soyo-watch/test_soyo_watch.py`

운영 확인: `systemctl list-timers soyo-watch.timer`, `journalctl -u soyo-watch -n 50`, `cat /var/lib/soyo-watch/state.json`

## 끄기·지우기

```bash
systemctl disable --now soyo-watch.timer
rm -f /etc/systemd/system/soyo-watch.{service,timer} /usr/local/sbin/soyo-watch
rm -rf /var/lib/soyo-watch /etc/soyo-watch
systemctl daemon-reload
```

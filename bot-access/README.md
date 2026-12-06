# Read-only access for the Orca bots

The owner's laptop runs three Orca bots. Two of them must not change the
cluster: **투자 관리자** (portfolio analysis) needs no Kubernetes access at all,
and **운영 점검** (the weekday post-close check of the trading system) only reads.
Both used to run with the owner's cluster-admin kubeconfig. This directory adds
a ServiceAccount that can only read what the post-close check reads.

| | |
|---|---|
| identity | ServiceAccount `bot-access/bot-readonly`, long-lived token Secret `bot-access/bot-readonly-token` |
| laptop kubeconfig | `~/.kube/bot-readonly.yaml` (chmod 600, never committed), same server and CA as the admin context |
| manifest | [`readonly-rbac.yaml`](readonly-rbac.yaml) |

## What it can and cannot do

| | allowed | not allowed |
|---|---|---|
| `tools`, `edge`, `arc-systems`, `arc-runners` | ClusterRole `view`: get/list/watch pods, `pods/log`, Deployments, ReplicaSets, CronJobs, Jobs, Services, events, ConfigMaps | Secrets, `pods/exec`, `pods/attach`, `pods/portforward`, every create/update/patch/delete |
| `tools` services | `GET` through the API-server proxy to `kiwoom-watcher:8001` (status API) and `kiwoom-mcp:8000` (dashboard API) | any other service; `POST` (so not the MCP JSON-RPC endpoint) |
| cluster scope | nodes get/list | `nodes/proxy`, namespaces, everything else |
| other namespaces | nothing | `kube-system`, `monitoring`, `harbor`, `bot-access`, ... |

**Why no `nodes/proxy`.** The post-close check used to read the kubelet's
rotated container log files through `nodes/proxy`. The kubelet authorizes a
WebSocket upgrade, which is an HTTP GET, to `/exec`, `/attach` and
`/portforward` with the same `get nodes/proxy` check, so even "read-only"
`nodes/proxy` means exec in every pod on the node. The check was changed
instead (agent-trader PR #8): it reads rotated files only on a day the log
rotated after midnight, and says from what time it counted when it cannot.

**`view` and ConfigMaps.** `view` includes ConfigMaps. In the four namespaces
they hold only `kube-root-ca.crt` and the runner's job-started hook script.
Keep secrets out of ConfigMaps there.

## Install

```bash
kubectl apply -f bot-access/readonly-rbac.yaml
```

Build the laptop kubeconfig without printing the token:

```bash
CA=$(kubectl config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')
SERVER=$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')
umask 077
kubectl -n bot-access get secret bot-readonly-token -o json | CA="$CA" SERVER="$SERVER" python3 -c '
import base64, json, os, sys
tok = base64.b64decode(json.load(sys.stdin)["data"]["token"]).decode()
path = os.path.expanduser("~/.kube/bot-readonly.yaml")
cfg = f"""apiVersion: v1
kind: Config
clusters:
- name: kubernetes
  cluster: {{server: {os.environ["SERVER"]}, certificate-authority-data: {os.environ["CA"]}}}
users:
- name: bot-readonly
  user: {{token: {tok}}}
contexts:
- name: bot-readonly@kubernetes
  context: {{cluster: kubernetes, user: bot-readonly, namespace: tools}}
current-context: bot-readonly@kubernetes
"""
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.fdopen(fd, "w").write(cfg)
'
kubectl --kubeconfig ~/.kube/bot-readonly.yaml auth whoami   # system:serviceaccount:bot-access:bot-readonly
```

## Check

Use `--subresource` for subresources: `kubectl auth can-i get pods/exec`
asks about a pod *named* `exec`.

```bash
K="kubectl --kubeconfig $HOME/.kube/bot-readonly.yaml"
$K auth can-i list pods -n tools                                    # yes
$K auth can-i get pods --subresource=log -n edge                    # yes
$K auth can-i list cronjobs.batch -n tools                          # yes
$K auth can-i get nodes                                             # yes
$K auth can-i get services/kiwoom-watcher:8001 --subresource=proxy -n tools   # yes
$K auth can-i get secrets -n tools                                  # no
$K auth can-i create pods --subresource=exec -n tools               # no
$K auth can-i create pods --subresource=portforward -n tools        # no
$K auth can-i get nodes --subresource=proxy                         # no
$K auth can-i patch deployments.apps -n tools                       # no
$K auth can-i list pods -n kube-system                              # no
```

The 2026-12-07 run: 61 checks, 22 allowed and 39 denied as expected, and
`exec`, `port-forward`, `get secret` and `scale` against real objects were
refused with 403.

## The bots' side (not in this repo)

The laptop enforces the rest in each bot's Claude Code project settings (bot
folder `.claude/settings.json`, outside any repository): `KUBECONFIG` points at
the read-only kubeconfig, and a PreToolUse hook refuses kubectl/helm writes,
other kubeconfigs or `--context/--as/--token`, gh and Multica writes, and
remote changes over ssh. 투자 관리자 gets no kubectl, helm or ssh at all.
The hook is a guardrail on command strings; this ServiceAccount's RBAC is the
actual Kubernetes boundary.

## Revoke / remove

```bash
kubectl -n bot-access delete secret bot-readonly-token   # the token stops working at once
rm ~/.kube/bot-readonly.yaml
kubectl delete -f bot-access/readonly-rbac.yaml          # everything above
```

To issue a new token after a revoke, re-apply the manifest (the Secret comes
back with a new token) and rebuild the kubeconfig.

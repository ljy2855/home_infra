# Infra

> 우리집을 클라우드로!!

Home-lab Kubernetes cluster — kubeadm `v1.30.14`, Cilium `1.18` (VXLAN), MetalLB L2, Traefik `v3.6` —
running on two machines at home plus one NCP cloud VM joined over WireGuard.

## Traffic Flow

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/traffic-dark.svg">
  <img alt="Internet users reach Traefik through Cloudflare Tunnel and cloudflared; LAN clients resolve *.home.internal at the internal-dns VIP and connect to the Traefik VIP. Traefik routes both to services by host." src="docs/diagrams/traffic.svg">
</picture>

Internal LAN path (`*.home.internal`):
1. Client queries `172.16.200.53` (internal-dns VIP).
2. internal-dns answers with `172.16.200.20` (Traefik VIP).
3. Client sends HTTP(S) to Traefik.
4. Traefik routes to the target service by `Host()`.

External Internet path (`*.cocopam.dev`):
1. External user reaches the Cloudflare edge.
2. Cloudflare Tunnel forwards to `cloudflared` in the `edge` namespace. The tunnel is dialed *out*
   from the cluster, so no port is forwarded on the home router.
3. `cloudflared` forwards to Traefik, which routes to the target service.
4. `/mcp` on `stock` / `dev-stock` is blocked from outside by the `block-all` middleware.

## Cluster Topology

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/topology-dark.svg">
  <img alt="Three-node hybrid cluster: control plane soyo and NFS host soyo-2 with the k8s-worker-1 VM on the home LAN, and the tainted k8s-ncp-worker on NCP joined over WireGuard." src="docs/diagrams/topology.svg">
</picture>

| Node | Role | Address | Runs |
|---|---|---|---|
| `soyo` | control plane + main worker | `172.16.1.21` | control plane, Traefik, cloudflared, internal-dns, Harbor, Prometheus/Grafana, n8n, kiwoom-*, sp-brief, one-night-wolf |
| `k8s-worker-1` | worker (libvirt VM on soyo-2) | `192.168.121.166` | postgres, redis, buildkit, nfs-provisioner, wolf-redis |
| `k8s-ncp-worker` | remote worker (NCP KR-1, `s2-g3a`) | `192.168.200.2` (wg0) | DaemonSets only — see below |
| `soyo-2` *(not a node)* | KVM host + NFS server | `172.16.1.22` | `/data/nfs/k8s` export, k8s-worker-1 VM |

- **soyo is the single point of failure**: the only control plane, the only MetalLB L2 announcer
  (`L2Advertisement` is pinned to it), and the WireGuard hub.
  [`ncp/soyo-watch/`](ncp/soyo-watch/) on the NCP node checks it every minute and posts to Discord when it
  stops answering (and again when it comes back). It also warns 30/14/7/3/1 days before the kubeadm
  certificates (read from the 6443 serving cert) and its own kubelet client cert expire. kubeadm leaf certs
  last one year; renew with `kubeadm certs renew all` or any `kubeadm upgrade apply`.
- **k8s-ncp-worker** is tainted `node.home-infra/remote=true:NoSchedule` and labeled
  `node.home-infra/location=ncp`, `topology.kubernetes.io/zone=ncp-kr1`. Only workloads that tolerate the
  taint land there (today: cAdvisor and node-exporter, plus the system DaemonSets). NFS PVCs and
  MetalLB-fronted services must not run on it. Provisioned by [`ncp/`](ncp/) (Terraform).
- **WireGuard**: soyo `wg1` `192.168.200.1` ↔ NCP `wg0` `192.168.200.2`, UDP `51820`, soyo initiates.
  soyo's peer `AllowedIPs` must include `10.0.200.0/24`, otherwise Cilium on the NCP node cannot reach
  `10.96.0.1` and crash-loops. soyo-2 routes `192.168.200.0/24` via soyo so the worker VM can reach it.
- **MTU** is `1370` cluster-wide (`cilium-config`: WireGuard 1420 − VXLAN 50).

## Service Networks

| Network | CIDR / address |
|---|---|
| Home LAN | `172.16.0.0/16` |
| MetalLB VIPs (pool `lan-services`) | `172.16.200.20` Traefik, `172.16.200.53` internal-dns |
| WireGuard (soyo ↔ NCP) | `192.168.200.0/24` |
| libvirt NAT on soyo-2 | `192.168.121.0/24` |
| NCP VPC subnet `k8s-worker` | `10.0.200.0/24` |
| Pods (Cilium cluster-pool, VXLAN) | `10.0.0.0/8`, one `/24` per node |
| Services (`ClusterIP`) | `10.96.0.0/12` |

The NCP node's pod CIDR (`10.0.2.0/24`) overlaps the NCP VPC `pri` subnet, so that node cannot talk to
hosts in `pri`.

## Routes

`*.home.internal` resolves only on the LAN (internal-dns). `*.cocopam.dev` arrives through the
Cloudflare Tunnel. Every route is a Traefik `IngressRoute` in the `edge` namespace.

| Host | Backend | Manifest |
|---|---|---|
| `traefik.home.internal`, `traefik.cocopam.dev` | Traefik dashboard (`/api`, `/dashboard`) | [`ingress_route/traefik-dashboard.yaml`](ingress_route/traefik-dashboard.yaml) |
| `hubble.home.internal` | `kube-system/hubble-ui` | [`ingress_route/huble-ui.yaml`](ingress_route/huble-ui.yaml) |
| `grafana.home.internal` | `monitoring/grafana-service:3000` | [`ingress_route/grafana.yaml`](ingress_route/grafana.yaml) |
| `harbor.home.internal` | `harbor/harbor:80` (web + websecure) | [`ingress_route/harbor.yaml`](ingress_route/harbor.yaml) |
| `n8n.home.internal`, `n8n.cocopam.dev` | `tools/n8n:5678` | [`ingress_route/n8n.yaml`](ingress_route/n8n.yaml) |
| `stock.home.internal`, `stock.cocopam.dev` | `tools/kiwoom-mcp:8000` | [`ingress_route/kiwoom-mcp.yaml`](ingress_route/kiwoom-mcp.yaml) |
| `dev-stock.home.internal`, `dev-stock.cocopam.dev` | `tools/kiwoom-mcp-mock:8000` | [`ingress_route/kiwoom-mcp-mock.yaml`](ingress_route/kiwoom-mcp-mock.yaml) |
| `sp-brief.home.internal` | `stock-advice/sp-brief-collector:8080` | [`ingress_route/sp-brief.yaml`](ingress_route/sp-brief.yaml) |
| `docs.cocopam.dev/investment-theory` | `docs/investment-docs:80` | [`ingress_route/investment-docs.yaml`](ingress_route/investment-docs.yaml) |
| `docs.cocopam.dev` | `docs/ai-study-docs:80` | `ai_study` repo (`deploy/k8s/ingressroute.yaml`) |
| `wolf.cocopam.dev` | `one-night-wolf/wolf-server:3001` (`/api`, `/socket.io`, `/health`), `wolf-client:80` | `one_night_wolf` repo (`k8s/ingressroute.yaml`) |

## Storage

| StorageClass | Backend | Notes |
|---|---|---|
| `nfs-client` | nfs-subdir-external-provisioner → `172.16.1.22:/data/nfs/k8s` (soyo-2) | RWX, `Delete`. Used by Harbor, Prometheus, Grafana, postgres, redis, docs. Do not use from the NCP node |
| `local-fs-soyo` | static local PV on soyo `/var/lib/kiwoom-watcher-ledger` | `Retain`, `WaitForFirstConsumer`. kiwoom-watcher order ledger, applied outside this repo |

## Repository Layout

| Path | Contents |
|---|---|
| [`edge/`](edge/) | cloudflared Deployment, Traefik Helm values |
| [`ingress_route/`](ingress_route/) | Traefik `IngressRoute`s and middlewares |
| [`internal-dns/`](internal-dns/) | CoreDNS Corefile and `home.internal` zone |
| [`metallb/`](metallb/) | `IPAddressPool` / `L2Advertisement` |
| [`monitoring/`](monitoring/) | Prometheus, Grafana (+ dashboards), node-exporter, cAdvisor |
| [`harbor/`](harbor/) | Harbor Helm values |
| [`storage/`](storage/) | NFS subdir provisioner |
| [`tools/`](tools/) | n8n, postgres, redis, kiwoom-mcp-mock |
| [`sealed/`](sealed/) | SealedSecrets |
| [`bot-access/`](bot-access/) | Read-only ServiceAccount for the Orca bots on the owner's laptop |
| [`ncp/`](ncp/) | Terraform for the NCP remote worker |
| [`ncp/soyo-watch/`](ncp/soyo-watch/) | systemd timer on the NCP worker that alerts Discord when soyo goes down or a kubeadm/kubelet cert nears expiry |
| [`worker-vm/`](worker-vm/) | Vagrant (libvirt) definition of k8s-worker-1 |
| [`provisioning/`](provisioning/) | OpenStack Terraform (earlier setup) |
| [`docs/diagrams/`](docs/diagrams/) | Diagram sources (`*.html`) and the exported `*.svg` used above |

Running in the cluster but managed elsewhere: the `wolf` and `docs` routes (app repos above),
the `buildkit/k8s-amd640` builder (`docker buildx` kubernetes driver, builder `k8s-amd64`), and the
kiwoom / stock-advice workloads.

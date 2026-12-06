# Actions Runner Controller (self-hosted GitHub Actions runners)

Ephemeral GitHub Actions runners for **one repository**, `ljy2855/agent-trader`,
installed with the official `gha-runner-scale-set` charts. Each job gets a fresh
pod that is deleted when the job ends. The only job meant to run here is that
repository's `deploy` job (and its read-only `runner-check`).

| | |
|---|---|
| charts | `gha-runner-scale-set-controller` / `gha-runner-scale-set` **0.15.1** (OCI, `ghcr.io/actions/actions-runner-controller-charts`) |
| controller + listener | namespace `arc-systems`, release `arc`, watches only `arc-runners` |
| runner scale set | namespace `arc-runners`, release `agent-trader-deploy`, `runs-on: agent-trader-deploy`, min 0 / max 1 |
| runner image | `ghcr.io/actions/actions-runner:2.338.2` pinned by digest |
| node | `soyo`, PriorityClass `ci-low` (-100, never preempts) |

## Why it looks like this

The repository is **public**, and the cluster runs live trading. GitHub warns
that a fork pull request can ask for a self-hosted runner. So:

- **Repository side**: fork PR workflows need approval for every outside
  contributor; the default `GITHUB_TOKEN` is read-only; only GitHub-owned and
  three named actions are allowed, pinned by full commit SHA; the deploy job
  uses the `production` environment (owner as required reviewer, `main` only).
  Pull-request tests run on GitHub-hosted runners with no secrets.
- **Runner side** (`agent-trader-runner-hooks.yaml`): a job-started hook fails
  every job that is not a `push` to `main` or a `workflow_dispatch`, not from
  this repository, or not triggered by an allowed actor, before its first step.
- **Kubernetes identity** (`agent-trader-rbac.yaml`): ServiceAccount
  `arc-runners/agent-trader-deploy` may `get/patch` the two trading Deployments
  and seven CronJobs in `tools` by name, watch their rollout, and `GET` the
  watcher's read-only status API through the API-server proxy. No secrets, no
  pods, no exec, nothing in other namespaces.
- **Admission** (`agent-trader-image-only-policy.yaml`): for that
  ServiceAccount only, an update may change nothing but the container image,
  and the image must be `library/kiwoom-mcp` pinned by digest. Args, env,
  volumes, replicas and schedules are fixed.
- **Network** (`agent-trader-runner-netpol.yaml`): runner pods reach cluster
  DNS, the API server on 6443, the registry VIP, and the internet on 443.
  Every other LAN host, node port and pod is blocked; nothing connects in.
- **No privilege**: `arc-runners` enforces Pod Security `restricted`; no
  Docker-in-Docker. Images are built on GitHub-hosted runners; the runner only
  pushes the finished image and runs `kubectl`.

**Why soyo and not k8s-worker-1**: the worker's node resolver cannot reach
public registries (`lookup ghcr.io on 127.0.0.53:53: server misbehaving`), so
it cannot pull the controller or runner images. Runner jobs are light (no
builds), capped at 1 CPU / 1 GiB, and `ci-low` makes the kubelet evict CI pods
before anything else.

## Credentials (created out of band, never committed)

| secret (ns `arc-runners`) | what | rotate / revoke |
|---|---|---|
| `agent-trader-github-app` | GitHub App `home-infra-self-runner` (Administration r/w + Metadata r, installed on agent-trader only): keys `github_app_id`, `github_app_installation_id`, `github_app_private_key` | generate a new private key on the app page, `kubectl -n arc-runners create secret generic agent-trader-github-app ... --dry-run=client -o yaml \| kubectl apply -f -`, delete the old key; revoke by uninstalling the app |
| `agent-trader-harbor-push` | Harbor project robot `robot$library+agent-trader-ci`, repository push + pull on project `library`, 365-day expiry | Harbor UI > library > Robot Accounts > refresh secret, then recreate the secret the same way; revoke by disabling or deleting the robot |

The push robot is project-wide: it could overwrite any repository in
`library`. Deployments pin images by digest, so an overwritten tag does not
change a running workload, but keep that in mind before adding projects there.

## Install

```bash
kubectl apply -f arc/namespaces.yaml -f arc/priorityclass.yaml
helm upgrade --install arc \
  oci://ghcr.io/actions/actions-runner-controller-charts/gha-runner-scale-set-controller \
  --version 0.15.1 -n arc-systems -f arc/controller-values.yaml --wait
# create the two secrets above, then
kubectl apply -f arc/agent-trader-rbac.yaml -f arc/agent-trader-image-only-policy.yaml \
  -f arc/agent-trader-runner-hooks.yaml -f arc/agent-trader-runner-netpol.yaml
helm upgrade --install agent-trader-deploy \
  oci://ghcr.io/actions/actions-runner-controller-charts/gha-runner-scale-set \
  --version 0.15.1 -n arc-runners -f arc/agent-trader-runner-values.yaml
```

Check: `kubectl -n arc-systems get pods` shows the controller and an
`agent-trader-deploy-…-listener`; the repository's Actions > `runner-check`
workflow (manual) runs a read-only job on the runner.

## Remove

```bash
helm uninstall agent-trader-deploy -n arc-runners   # deregisters the scale set
helm uninstall arc -n arc-systems
kubectl delete -f arc/agent-trader-runner-netpol.yaml -f arc/agent-trader-runner-hooks.yaml \
  -f arc/agent-trader-image-only-policy.yaml -f arc/agent-trader-rbac.yaml
kubectl delete -f arc/namespaces.yaml -f arc/priorityclass.yaml   # also deletes both secrets
kubectl get crd -o name | grep actions.github.com | xargs kubectl delete
```

Then uninstall the GitHub App from the repository and delete or disable the
Harbor robot.

## Upgrading

Bump both chart versions together and the runner image (tag and digest).
GitHub stops accepting runners that fall too far behind, so update the runner
image every few months.

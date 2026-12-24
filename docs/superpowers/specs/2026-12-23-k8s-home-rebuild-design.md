# k8s-home rebuild design

Status: approved by Marcos, then built and tested on a throwaway VM, 2026-12-23. Not yet running on the real server.

## Goal

Replace the unmaintained tree with a small one that Flux deploys to the new single-server cluster, `k3s-home`. It should be
easy to read, cheap to run, and quick to rebuild on other hardware. The cluster itself (Debian, K3s, bundled Traefik,
ServiceLB, CoreDNS, local-path storage) is built by Ansible in `ansible-home` and is not covered here.

## Agreed with Marcos

| Topic | Decision |
| --- | --- |
| Repository | Stays public. Flux pulls over HTTPS without a credential |
| Layout | One folder per app, each its own Flux unit |
| First apps | changedetection and Gatus, plus Flux, cert-manager and monitoring |
| Updates | Weekly grouped pull request at 7 days old. Patches checked daily at 3 days old |
| Who merges | App patches merge themselves. Flux, cert-manager and GitHub Actions wait for Marcos |
| Update bot | Mend's hosted Renovate app, on this repository only |
| Alerts | Home Assistant polls Gatus. No token in the cluster |
| Rebuild | Git, the age key and the app folders. The K3s database is disposable |

## The three choices that shape the rest

1. **App folders cannot leave their namespace.** GitHub's rules alone do not make self-merging safe. Whoever can merge into
   `apps/` could add a manifest that takes over the cluster, because Flux normally applies everything as administrator. So
   Flux applies each app with a restricted account, and the app's namespace, permissions, network rules and secrets move
   out of `apps/` into a folder only Marcos can approve.
2. **CI starts a real cluster.** Self-merging patches need more than a syntax check. CI boots K3s on the GitHub runner and
   waits for the apps to become healthy. The same script runs the local VM test.
3. **The age key is post-quantum.** The encrypted files are public for good, so they should resist being stored now and
   broken later. Flux v2.10.2 decrypted such a file in the VM test.

## Layout

```text
clusters/k3s-home/
  flux-system/        Flux itself, generated and pinned
  cert-manager.yaml   Flux unit
  ingress.yaml        Flux unit, waits for cert-manager
  monitoring.yaml     Flux unit
  storage.yaml        Flux unit
  changedetection/    the walls: namespace, restricted account, quota, network rules, secret, Flux unit
  gatus/              the same for Gatus
infrastructure/
  cert-manager/       Helm chart, network rules
  ingress/            certificate issuer, wildcard certificate, Traefik settings
  monitoring/         VictoriaMetrics, kube-state-metrics, node_exporter
  storage/            storage class
  app-namespace/      template shared by the walls
apps/
  changedetection/    deployment, service, route, volume
  gatus/              deployment, service, route, public checks
docs/                 this design, bootstrap guide
scripts/              check, create-secrets, test-cluster
```

- Helm only where upstream maintains the chart: cert-manager now, Loki and Grafana later. Small apps are plain manifests.
- `clusters/k3s-home/` is applied as administrator. Each app unit runs as an account limited to deployments, services,
  routes, volumes and config maps in its own namespace. It cannot create namespaces, permissions or network rules.
- App units cannot decrypt anything. Otherwise a manifest in `apps/` could carry a copy of another app's encrypted secret
  and have Flux decrypt it, because Flux does not check SOPS signatures.
- Flux runs its source, kustomize and helm controllers only, checks Git every 5 minutes, and refuses remote kustomize bases.
- Removing an app: delete its folder under `clusters/`. Its data stays on disk.

## Secrets

- SOPS with one new age key. The private half lives in 1Password and in the cluster; the public half is in `.sops.yaml`.
- Three secrets: a Cloudflare token limited to DNS on `msrpi.com`, the changedetection password hash, and the Gatus checks
  that name internal hosts.
- All credentials are new. Nothing encrypted to the old PGP key is reused.
- CI and a local Git hook reject a `*.sops.yaml` file that is not encrypted, and scan for known secret formats.

## Names, HTTPS and access

- Apps are `<app>.k3s.msrpi.com`: two DNS-only Cloudflare records point at `10.10.10.12`. Nothing is exposed to the internet.
- cert-manager requests one wildcard certificate from Let's Encrypt by DNS challenge, checking only through `10.10.10.1`.
- That certificate is Traefik's default, so an app's route needs no TLS section. HTTP redirects to HTTPS.
- Routes use the standard Kubernetes `Ingress`. Gateway API adds more objects and gains nothing for two apps.
- changedetection has its own password. Gatus is read-only and open to the house and VPN.

## Limits on every app

- **Pod security:** `restricted`, stricter than the cluster's `baseline`: no root, no added privileges, read-only root disk
  where the app allows it.
- **User:** each app has a user ID of its own (10001 to 10005) that no account on the server uses.
- **Resources:** each namespace has a quota, so Kubernetes refuses a pod without a memory limit. No processor limits.
- **Network:** all traffic is blocked in both directions, then opened as below.

| Namespace | In | Out |
| --- | --- | --- |
| changedetection | Traefik | Cluster DNS; ports 80 and 443 on public addresses only |
| Gatus | Traefik | Cluster DNS; the ports its checks use; VictoriaMetrics |
| Monitoring | VictoriaMetrics: Gatus. Exporters: VictoriaMetrics | The Kubernetes API, the kubelet and metrics ports, on private addresses |
| cert-manager | The Kubernetes API, for its webhook | DNS, the Kubernetes API, port 443 on public addresses |
| Flux | Its own namespace | Unrestricted, as upstream ships it |

K3s applies these rules a moment after a pod starts: in the VM, a new pod could connect freely for about 50 ms. So
changedetection first runs a small container that waits until the Kubernetes API is out of reach. Gatus does not need it: its
checks may reach private hosts anyway.

This matters most for changedetection. Several of its December 2026 advisories bypass its own block on private addresses. The
network rules still hold when that check fails. It can always send data out to public sites; that is its job.

## Storage and rebuild

- A storage class gives each volume a fixed folder, `<namespace>/<volume>/data`, and keeps it when the volume is deleted.
- Rebuild on any machine: install K3s, copy the folders back, load the age key, apply Flux, wait.
- Gatus stores nothing. Home Assistant's sensors keep the history.
- **Change for `ansible-home`:** the nightly backup needs only the volume folders, not the K3s database or token. The restore
  test on `pi-1064` should follow these steps.

## Monitoring

- VictoriaMetrics collects and keeps 90 days of metrics. It finds pods and nodes through the Kubernetes API, as Prometheus does.
  Its sources are kube-state-metrics, node_exporter, the kubelet, Flux and Traefik.
- **Alerts:** Gatus asks VictoriaMetrics one question for each rule, and Home Assistant polls Gatus. So there is no
  Alertmanager. The rules are in `apps/gatus/checks.yaml`. A question without an answer counts as a failure.
- node_exporter runs without access to the host's files. It reports processor, memory, disk space and temperature, but not
  network traffic or disk health.
- kube-state-metrics cannot read secrets or config maps.
- VictoriaMetrics has no login, so it has no public name. Only Gatus reaches it, or `kubectl port-forward`.
- If the whole server stops, Gatus stops answering, and Home Assistant must treat that as an alert.

## Updates

| Lane | What | Wait | Merge |
| --- | --- | --- | --- |
| Fast, daily | Patch releases of apps | 3 days | By itself when CI passes |
| Fast, daily | Patch releases of Flux, cert-manager and CI tools | 3 days | Marcos |
| Weekly, one grouped pull request | Minor releases | 7 days | Marcos |
| Separate | Major releases | 7 days | Marcos |

- Renovate cannot tell which container releases fix security problems, so every patch takes the fast lane. Gatus publishes
  almost only minor releases and will mostly arrive weekly.
- To skip the wait for an urgent fix, tick the update on Renovate's dashboard issue.
- App images are pinned by version and digest; GitHub Actions by commit.
- GitHub enforces the split: a branch rule requires CI, and `CODEOWNERS` requires Marcos for everything outside `apps/`.
  Marcos can still push straight to `main`.
- K3s and its bundled Traefik are updated from `ansible-home`, not here.

## Checks

- `scripts/check`, run by CI and a pre-push hook: every folder builds and matches its schemas, images have digests, secrets are
  encrypted.
- `scripts/test-cluster`, run by CI and in the local VM: apps become healthy under their walls, with throwaway secrets and a
  self-signed certificate.
- CI has read-only access and holds no secrets.

## Later

- **Logs, dashboards and Home Assistant history** (own design): Loki, Alloy and Grafana with SQLite each become one more folder.
  VictoriaMetrics accepts InfluxDB's write format, so it may replace the planned InfluxDB 3. Alloy can read logs through the
  Kubernetes API, so it needs no access to the host's disk.
- **Galicia and Barcelona:** those nodes are tainted, so nothing here runs there unless its manifest says so. A remote app gets
  its own folder that names its site. The first candidate is a second Gatus in Galicia, watching the UK from outside.

## Tested

All of these passed on a throwaway Debian 13 VM (arm64) built with the Ansible roles:

1. Flux synced from a local copy of the repository and everything became healthy.
2. A second sync changed nothing.
3. A secret encrypted with a temporary post-quantum key was decrypted.
4. HTTPS worked with a self-signed issuer, and HTTP redirected.
5. changedetection reached a public site, but not the node, the VM's gateway, the Kubernetes API or Gatus.
6. A manifest in `apps/` that tried to create a namespace, a permission or a privileged pod was refused.
7. The cluster was wiped and rebuilt under another name, the folders were copied back, and changedetection still had its data.

Not covered by the VM: amd64 (CI covers the apps), Let's Encrypt, Cloudflare, and the real network.

## Old tree

- Tag it `legacy-2025`, then remove it in one commit.
- Tag the old `main` as `legacy-main`, because `legacy-2025` lacks 33 of its commits. Delete it, then rename `next` to `main`.
- With Marcos's approval at that point: close the 134 open pull requests, delete the bot branches, uninstall the old bot, and
  delete the old Actions secrets.

## Only Marcos can do

- 1Password: create the age key entry and confirm the 2021 Connect server is gone.
- Cloudflare: create the token and the two records, and revoke the old account key.
- GitHub: revoke the old token, install Renovate, add the branch rule, turn on secret scanning and push protection, and push.
- Home Assistant: add the Gatus integration and an automation.

## Left out on purpose

Single sign-on, automatic K3s upgrades, a policy engine, a web dashboard, commit signature checks in Flux, and a webhook to
speed up syncing. Each can be added later without changing the layout.

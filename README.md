# k8s-home

What runs on `k3s-home`, my single-server K3s cluster. [Flux](https://fluxcd.io) applies the `main` branch every five minutes.

| Folder | Contents |
| --- | --- |
| [clusters/k3s-home](clusters/k3s-home) | What is switched on, and the limits around each app |
| [infrastructure](infrastructure) | cert-manager, certificate and Traefik settings, monitoring, storage |
| [apps](apps) | changedetection and Gatus |
| [scripts](scripts) | Checks, secrets, and a test on a throwaway cluster |

- [Bootstrap and rebuild](docs/bootstrap.md)
- [Design](docs/superpowers/specs/2026-12-23-k8s-home-rebuild-design.md)

Patches of the apps merge themselves once CI passes. Everything else needs review, because it can change the cluster.
The tree before December 2026 is at the tag `legacy-2025`.

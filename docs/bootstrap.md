# Bootstrap and rebuild

From a fresh K3s server, built by `playbooks/k3s/site.yml` in `ansible-home`, to running apps.

## Once: tools, key and secrets

1. Install the pinned tools and turn on the check that runs before each push:

   ```bash
   mise install
   git config core.hooksPath .githooks
   ```

   With asdf, run `asdf install` instead, after adding a plugin for each line of `.tool-versions`.

2. Create the age key straight into 1Password, then write its public half to `.sops.yaml`:

   ```bash
   age-keygen -pq 2>/dev/null | op document create - --vault Private --title "k3s-home age key" --file-name k3s-home.agekey
   ```

   ```bash
   printf 'creation_rules:\n  - path_regex: \\.sops\\.yaml$\n    encrypted_regex: ^(data|stringData)$\n    age: %s\n' \
     "$(op document get "k3s-home age key" --vault Private | age-keygen -y)" >.sops.yaml
   ```

3. In Cloudflare, create an API token with `Zone / DNS / Edit` and `Zone / Zone / Read`, for `msrpi.com` only.
   Add two DNS-only A records pointing at `10.10.10.12`: `*.k3s` and `api.k3s`.

4. Optional: put Gatus checks that name private hosts in `internal-checks.yaml`. Git ignores that file; the next step encrypts it.

   ```yaml
   endpoints:
     - name: home-assistant
       group: uk
       url: http://HOST:8123/manifest.json
       interval: 1m
       conditions: ["[STATUS] == 200"]
   ```

5. Encrypt the three secrets. It asks for the Cloudflare token and a password for changedetection:

   ```bash
   scripts/create-secrets
   ```

6. Run `scripts/check`, commit, and push `main`.

## Every time: start Flux

1. Point `kubectl` at the new cluster, and check that this names the right one:

   ```bash
   kubectl get nodes
   ```

2. On a rebuild, first copy the app folders back into `/var/lib/rancher/k3s/storage/` on the server, keeping their owners.
   Each app finds its data by folder name, whatever the server is called.

3. Install Flux and give it the key:

   ```bash
   kubectl apply --server-side --force-conflicts -f clusters/k3s-home/flux-system/gotk-components.yaml
   ```

   ```bash
   op document get "k3s-home age key" --vault Private | kubectl -n flux-system create secret generic sops-age --from-file=key.agekey=/dev/stdin
   ```

   ```bash
   kubectl apply --server-side --force-conflicts -k clusters/k3s-home/flux-system
   ```

4. Watch until everything is ready. The certificate can take a few minutes:

   ```bash
   flux get kustomizations -A --watch
   ```

## Later

- **Change a secret:** `op document get "k3s-home age key" --vault Private --out-file ~/.k3s-home.agekey`, then
  `SOPS_AGE_KEY_FILE=~/.k3s-home.agekey sops edit FILE`, then delete the key file. Pods read secrets at start, so restart the app.
- **Look at metrics:** run `kubectl -n monitoring port-forward service/victoria-metrics 8428`, then open
  <http://localhost:8428/vmui>.
- **Add an alert:** add a check to `apps/gatus/checks.yaml`. Copy one that queries VictoriaMetrics.
- **Add an app:** copy `apps/gatus` and `clusters/k3s-home/gatus`, rename, and list the new folder in
  `clusters/k3s-home/kustomization.yaml`. Give it a user ID of its own. Open only the ports it needs in `network-policy.yaml`.
- **Remove an app:** delete its line in `clusters/k3s-home/kustomization.yaml`. Its data stays on the server until you delete it.
- **Run something in Galicia or Barcelona:** give the app its own folder, with a `nodeSelector` for its
  `topology.kubernetes.io/zone` and a toleration for the node's taint. Without both, everything stays in the UK.
- **Test a change on a throwaway cluster:** `KUBECONFIG=... GIT_HOST=... scripts/test-cluster`. It refuses any cluster that is not
  on `127.0.0.1`. For a Lima VM, `GIT_HOST` is `192.168.5.2`.

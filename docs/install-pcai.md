# Install on HPE PCAI (Imported Framework)

P3 recipe. No live PCAI cluster is required to inspect or pack the chart.
Do not clone GitHub at install. Do not hardcode cluster IPs.

## Import

1. Pack (optional) or point Tools and Frameworks at `deploy/helm/donna`:

   ```bash
   helm package deploy/helm/donna
   ```

   Run that on a machine that already has Helm. Air-gapped import uses the local chart directory or the `.tgz` you packed yourself.

2. Import via **Tools and Frameworks** as a Helm framework.

3. Install with the PCAI overlay (same keys as `config/donna.yaml.example` / instance `donna.yaml`):

   ```bash
   helm install donna deploy/helm/donna -f deploy/helm/donna/values-pcai.yaml
   ```

   `values-pcai.yaml` is a full profile: in-cluster DNS names, `imagePullPolicy: IfNotPresent`, Kyverno `hpe-ezua/type=vendor-service`, and empty `pcai.mlis` / `pcai.knowledge_base` / `pcai.object_storage` until you fill them.

Native listen is still `app.bind` (default `127.0.0.1`). Pods set `DONNA_CONTAINER_BIND` so the process accepts in-cluster traffic. Host / Istio host comes from values, not from a hardcoded IP.

## Wire platform services

Fill values. Do not put cluster IPs in YAML — use in-cluster DNS names.

### MLIS (model provider)

Leave `inference.base_url` empty until MLIS is available (no public OpenAI default). Then set:

- `inference.base_url` — in-cluster MLIS OpenAI-compatible URL
- `pcai.mlis.base_url` / `pcai.mlis.model` — same endpoint recorded under `pcai.*`

Optional public providers remain behind `egress.allow_public_endpoints` plus `egress.allowlist`. Do not add a public vendor URL to the default allowlist.

### Knowledge Bases or Qdrant

Either:

- `vector.host` / `vector.endpoint` — imported Qdrant in-cluster DNS, or
- `pcai.knowledge_base.endpoint` / `pcai.knowledge_base.collection` — PCAI Knowledge Bases

### Object storage

Either:

- `s3.host` / `s3.endpoint` — S3-compatible in-cluster DNS, or
- `pcai.object_storage.endpoint` / `pcai.object_storage.bucket` — platform object storage

Copy access keys into secrets; installers never overwrite an existing config.

## Istio

Set `pcai.istio.host` and `pcai.istio.gateway` from the cluster, then `pcai.istio.enabled: true`. The chart renders a VirtualService that routes `/api`, `/health`, and `/ready` to the API service and everything else to web. Host and gateway come from values (`pcai.istio.*` or `pcai.virtualService.*`).

## Kyverno vendor-service label

Every template resource is labeled `hpe-ezua/type=vendor-service` (overridable via `pcai.kyverno.*`). A Kyverno ClusterPolicy Helm **pre-install** hook mutates matching namespaced resources with the same label.

## SSO

PCAI SSO is configured by the System Admin. Donna has an OIDC hook (`auth.oidc_*`). Leave `auth.oidc_enabled` false until those values are filled.

## Notes

See `deploy/pcai/NOTES` and `deploy/pcai/values-snippet.yaml` for a fill-in snippet. The chart is valid without a live cluster (`helm template` / `helm package`).

# Container / IaC lint: `zh iac`

Containers and infrastructure are code that ships to
production with the widest blast radius in the repo: a root
final stage, a secret baked into an image layer, a privileged
compose service, a `hostNetwork` pod, a security group open to
the whole internet. `zh iac` grades that surface statically.

It **extends the existing gates; it does not rerun them**.
The position, per tool:

- **`zh packaging`** already fails unpinned or `latest`
  Dockerfile bases (ST-DEP-14) beside manifest and
  end-of-life grading. `zh iac` reuses the same pin helper,
  so the verdict is identical; an IaC-only adopter gets the
  pin check without opting into packaging, and nobody gets
  two different answers.
- **hadolint** already runs in `zh lint` when it is
  installed. Inside `zh iac` it is the deep Dockerfile lint
  beside the built-in checks: when installed it grades every
  Dockerfile (with `.hadolint.yaml` when present), when
  missing the detail names the skip and the built-in
  Dockerfile checks still ran.
- **tflint** grades each Terraform directory when installed
  (`tflint --format compact`); missing is a named skip.
- **Checkov** grades every IaC file this gate graded when
  installed (`checkov --compact --quiet --file ...`), so its
  policy library covers what the built-in heuristics cannot;
  missing is a named skip.
- **Conftest** grades Kubernetes/Terraform/compose files
  against the repo's own Rego policies when installed **and**
  a `policy/`, `policies/` or `opa/` directory exists.
  Installed without policies is a named skip saying so -
  Conftest without the repo's policies has nothing to grade
  against, and zh ships no opinionated policy pack.
- A missing external tool never changes the verdict on its
  own and is never silent. Only tools whose surface exists
  are mentioned: a repo with no Terraform is not told tflint
  is missing.

Everything is **static and offline**: no cloud, cluster,
registry or `terraform plan` call, no image pull. It is
**opt-in, default off**: running `zh iac` directly always
grades; declaring an `iac` block in `zh.json` grades it in
`zh pr` (not in `zh check`). A repo with no IaC files skips
and states the position - never a silent pass.

## Opting in

```json
{
  "iac": {
    "enabled": true,
    "allow": ["Dockerfile:dockerfile-no-user"]
  }
}
```

`enabled: false` keeps the block but skips the gate in
`zh pr` (a direct run still grades). `allow` entries are a
path, or `path:kind`, kept deliberately - the same shape as
`zh config-lint` allow entries. A malformed block - unknown
key, non-boolean `enabled`, non-list `allow` - fails named,
so a typo cannot silently disable the gate.

## What fails, what warns

Exposure and baked secrets **fail**; absence heuristics and
hygiene **warn**. Findings are `file:line kind (message)`.

### Dockerfile (`Dockerfile`, `Dockerfile.*`, `*.dockerfile`)

- **dockerfile-unpinned-base** (fail, ST-DEP-14) - a `FROM`
  base that is untagged or `latest`. A version tag, a digest,
  `scratch`, a build-arg reference and an earlier stage alias
  pass. Same helper as `zh packaging`.
- **dockerfile-root-user** (fail, ST-BUILD-06) - the final
  stage declares `USER root` or `USER 0`. A root builder
  stage is fine; only the shipped stage is judged, and a
  final stage built `FROM` an earlier stage inherits its
  `USER`.
- **dockerfile-no-user** (warn) - the final stage declares
  no `USER`, so it runs as root by default unless the base
  image says otherwise.
- **dockerfile-secret-env** (fail, ST-SEC-01) - `ENV` or
  `ARG` with a secret-shaped name (`PASSWORD`, `TOKEN`,
  `API_KEY`, ...) and a literal value: it ships in the image
  layers and history. A reference (`$VAR`), a
  `*_FILE`/`*_PATH` pointer to a secret mount, and a bare
  `ARG` with no default pass. Inject at runtime or use a
  build secret mount.
- **dockerfile-download-exec** (fail, ST-CI-04) - a `RUN`
  piping `curl`/`wget` into a shell. Download a pinned,
  checksum-verified file and run that instead.
- **dockerfile-package-cache** (warn) - `apt install`
  without `rm -rf /var/lib/apt/lists/*` in the same `RUN`,
  `apk add` without `--no-cache`, `yum`/`dnf install`
  without `clean all`: the package cache ships in the layer.

### Compose (`compose*.yml`, `docker-compose*.yml`)

- **compose-privileged** (fail, ST-COMPOSE-02) -
  `privileged: true` removes container isolation.
- **compose-host-namespace** (fail, ST-COMPOSE-02) -
  `network_mode: host`, `pid: host` or `ipc: host`.
- A `zh-compose-ok` comment with the reason on the line or
  in the three lines above justifies privileged/host/cap
  findings beside the service, per ST-COMPOSE-02.
- **compose-capability** (fail) - `cap_add` of `ALL` or
  `SYS_ADMIN`.
- **compose-unpinned-image** (fail, ST-COMPOSE-01) - a
  service image that is untagged or `latest`. A local
  `build:` service with no image is not judged here.
- **compose-secret-env** (fail, ST-COMPOSE-05) - a
  plaintext secret value in `environment`. `${VAR}`
  references and `*_FILE` pointers pass; use env files or
  secret references.
- **compose-docker-sock** (warn) - the Docker socket
  mounted into a service is root-equivalent host access.

### Kubernetes (YAML declaring `apiVersion` + `kind`)

Content decides, not filename: a workflow or app config
YAML is never graded as a manifest.

- **k8s-privileged** (fail) - `privileged: true`.
- **k8s-host-namespace** (fail) - `hostNetwork`,
  `hostPID` or `hostIPC` set true.
- **k8s-root-user** (fail) - `runAsUser: 0` or
  `runAsNonRoot: false`.
- **k8s-run-as-non-root-missing** (warn) - a workload kind
  (Pod/Deployment/StatefulSet/DaemonSet/Job/CronJob/
  ReplicaSet) with no `runAsNonRoot: true` anywhere.
- **k8s-privilege-escalation / k8s-capability** (fail) -
  `allowPrivilegeEscalation: true`, capabilities adding
  `ALL` or `SYS_ADMIN`.
- **k8s-unpinned-image** (fail) - a container image that
  is untagged or `latest`; digests and templated images
  pass.
- **k8s-host-path** (warn) - a `hostPath` volume mounts
  node filesystem into the pod.

### Terraform (`.tf`)

- **terraform-public-ingress** (fail) - `0.0.0.0/0` or
  `::/0` in an ingress/firewall/network-security context,
  or `source_address_prefix = "*"`. The same CIDR in an
  egress block passes; outside any named block it warns
  (**terraform-public-cidr**) so egress-only intent is
  verified, not assumed.
- **terraform-public-bucket / terraform-public-access**
  (fail) - `acl = "public-read"`, public blob access
  allowed, the S3 public access block disabled,
  `publicly_accessible = true`. An `aws_s3_bucket` with no
  `aws_s3_bucket_public_access_block` anywhere in the repo
  **warns** - the compensating resource may live in another
  file, so absence is a warning, not a verdict.
- **terraform-unencrypted** (fail when explicit, warn when
  absent) - `encrypted = false`, `storage_encrypted =
  false` or `encryption_enabled = false` fail; an
  `aws_ebs_volume`/`aws_db_instance`/`aws_rds_cluster`
  declaring no encryption attribute warns, because
  encryption then depends on account defaults, not code.
- **terraform-plain-http** (fail) - HTTPS-only traffic or
  `force_ssl` disabled.
- **terraform-secret-literal** (fail, ST-SEC-01) - a
  secret-shaped attribute with a literal string value.
  `var.`/`local.`/`data.` references pass.
- **terraform-weak-tls / terraform-public-network**
  (warn) - minimum TLS below 1.2; public network access
  enabled where a private endpoint is the safer default.

### Bicep (`.bicep`) and ARM (`azuredeploy*.json`, templates)

- **bicep-public-blob / arm-public-blob** (fail) -
  `allowBlobPublicAccess: true`.
- **bicep-plain-http / arm-plain-http** (fail) -
  `supportsHttpsTrafficOnly: false`.
- **bicep-public-ingress / arm-public-ingress** (fail) -
  `sourceAddressPrefix: '*'`.
- **bicep-secret-literal / arm-secret-literal** (fail,
  ST-SEC-01) - a literal secret value; a `@secure()` param
  or `[parameters(...)]` reference passes.
- **public-network / weak-tls** (warn) -
  `publicNetworkAccess: 'Enabled'`, minimum TLS below 1.2;
  Bicep also warns on Key Vault purge protection disabled
  and `networkAcls` defaulting to Allow.

ARM templates are recognised by the `deploymentTemplate`
schema, an `azuredeploy*` name, or `resources` +
`apiVersion` + a `Microsoft.` type - an ordinary
`appsettings.json` is never graded as ARM.

Files over 2 MB are skipped by name in the detail.
Generated skill copies under `skill/slopthreshold_review/dist/`
and `skills/slopthreshold-review*` are not graded; the
source is.

## Severity and the ratchet

Like `zh config-lint`, an exposure finding is not legacy
debt that can wait for a diff to touch it: the bucket is
public today, so it fails whole-repo. Warn-level absence
heuristics stay warnings until fixed or allow-listed. In
`--diff`/`--staged` composites, a failure on untouched IaC
files downgrades to a non-blocking pre-existing warning, the
same diff-truth rule as the other whole-repo gates.

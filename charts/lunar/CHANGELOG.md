# Changelog

All notable changes to the `lunar` Helm chart are recorded here.

The format roughly follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
chart versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

History starts at 1.0.0 (the snippet→script rename and ghcr.io
switchover); earlier 0.x versions had no production users. For 0.x
history see `git log -- charts/lunar/`.

## [Unreleased]

### Added

- `gitCache.networkPolicy.enabled` creates an optional NetworkPolicy. It
  allows the script namespace on `http` (8010). Set
  `gitCache.networkPolicy.metricsFrom` to limit
  access to `health` (8011), which otherwise accepts all sources. Enable
  `gitCache.networkPolicy.egress.enabled` to restrict DNS and Git traffic.
  Both switches default to off and require a CNI that enforces NetworkPolicy.
  Probes share `health` with metrics. The default Git peers include private
  ranges. Add proxies to `egress.to` and configure other DNS resolvers in
  `egress.dns`. See [Git cache network policy](https://github.com/earthly/charts#git-cache-network-policy).
- The cache's memory request defaults to `gitCache.resources.limits.memory`.
  Kubernetes checks an explicit request against the limit.
- Before upgrading, remove `HUB_GIT_CACHE_TIMEOUTS` and `HUB_HUB_GIT_CACHE_TIMEOUTS`
  from `hub.extraEnv` and `OPERATOR_GIT_CACHE_URL`, `OPERATOR_GIT_CACHE_WAIT_TIMEOUT`
  and `OPERATOR_GIT_CACHE_TIMEOUTS` from `operator.extraEnv`. The chart reserves
  all five names even with the cache disabled.
- The chart rejects unknown keys in chart-owned `gitCache` settings. When
  enabled, the cache requires a positive `gitCache.storage.size` and an
  image repository without whitespace or a tag. Quote `gitCache.image.tag`
  and omit whitespace. The chart accepts SHA-256 digests only, with 64
  lowercase hexadecimal digits.
  List allowed hosts as strings. Routing requires a valid cache hostname
  derived from `clusterDomain`.
- `gitCache.tuning` sets retry delays, pin queue time, access checks,
  concurrency and checkout deadlines. The defaults keep existing budgets.
  `keepWaitingSeconds` must be at most 10 times `retryMaxSeconds`.
  Access checks may allow a revoked login
  for the reuse window, at most 15 minutes.
- One optional Git cache pod shares downloads from your Git server across
  script pods. `gitCache.enabled` deploys the cache, its
  volume (30Gi by default), Service on port 8010 and ServiceAccount. It needs
  `gitCache.image.tag` and `gitCache.allowedHosts`. The Service name including
  `-git-cache` must fit in 63 characters.
  `gitCache.routeClones` sends clones through the cache. Both switches are off
  by default. Routing requires images that support `/shallow/` and `/full/`
  cache URLs. Check [repository access, the network path and image versions](https://github.com/earthly/charts#git-cache)
  before enabling the cache. Even with routing off, any client that can reach
  the Service can use it. Script pods send Git logins and receive source code over
  plain HTTP. We strongly recommend enforced network restrictions and a mesh
  that verifies the cache's identity with mutual TLS.
  The cache can hold the first fetch for `gitCache.waitSeconds` (default 30).
  If it fails before any pack data arrives, the script pod clones directly.
  `gitCache.coldDownloadsPerHost` limits first downloads of new repositories
  to 8 at a time per Git server by default.
  `gitCache.upstreamStallSeconds` sets the upstream stall window for ordinary
  fetches and cold downloads (30 to 300 seconds, default 60).
  Choose a volume performance profile with `gitCache.storage.className`.

## [6.0.0]

### Changed

- Update the default Hub, script operator, init, and sidecar images from
  5.5.0 to 6.0.0.

### Fixed

- Skip the Grafana provisioning Job when `hub.replicaCount` is zero so Helm
  does not time out waiting for a suspended Hub. Database migrations still run.
  Provisioning resumes on a Helm upgrade that restores Hub replicas.

## [5.5.0] - 2026-12-16

### Changed

- Update the default Hub, script operator, init, and sidecar images from
  5.4.1 to 5.5.0.

## [5.4.1] - 2026-12-09

### Changed

- Update the default Hub, script operator, init, and sidecar images from
  5.4.0 to 5.4.1.

### Fixed

- The Hub evaluates GitLab merge request heads that moved while the request was
  closed, avoids collecting on metadata edits when the diff cannot be listed,
  and treats diffs truncated by GitLab's limits as unknown for path scoping.

## [5.4.0] - 2026-12-09

### Changed

- Update the default Hub, script operator, init, and sidecar images from
  5.3.1 to 5.4.0.

## [5.2.1]

Chart-only release using the same default images as 5.2.0.

### Added

- `grafana.sso.extraRedirectURIs`: more URIs the Hub may send a signed-in
  browser back to, appended after Grafana's own callback in
  `HUB_UI_OAUTH_REDIRECT_URIS`. It lets another UI sign people in through the
  Hub as the `lunar-grafana` client, such as the Lunar web UI at
  `https://<host>/auth/callback`. Each entry must be an absolute http(s) URL
  without commas or spaces, or the render fails. The default `[]` leaves the
  rendered Hub environment unchanged.

## [5.2.0] - 2026-11-24

### Changed

- Hooks that omit `clone_depth` now check out only the commit under test by
  default. Set `hub.snippetDefaultCloneDepth: full` to keep full history as the
  installation default. Use `clone_depth: full` on individual hooks that read
  older history. A matching `hub.extraEnv` entry continues to take precedence
  over the Helm value.

## [5.1.1] - 2026-11-19

### Security

- Upgrade the Grafana kiosk sidecar from nginx 1.31.8 to 1.31.9, fixing
  CVE-2026-123007, CVE-2026-123633, CVE-2026-123634, CVE-2026-121810,
  and CVE-2026-113425 (NGINX2Root). The bundled kiosk configuration does not
  enable HTTP/2, HTTP/3, request-time DNS resolution, or mail proxying.
  See the [nginx security advisories](https://nginx.org/en/security_advisories.html).

## [5.1.0] - 2026-11-18

### Added

- Opt-in `grafana.provisioning.contentOwner: release` for bundled Postgres-backed
  Grafana: pods install only local plugins and the post-release hook owns shared
  content, reporting failures to Helm. Local plugin failures retry every 30 seconds
  within the running sidecar so they do not take a healthy Grafana out of service.
  The default `pod` retains existing SQLite
  and external behavior. Requires a tool image supporting `--plugins-only` and
  `--content-only`, and serialized release/recovery runs. No SQL lock or new
  provisioner volume mounts. This additive value requires a chart minor release.

### Security

- The Grafana kiosk sidecar no longer shows its nginx version in the `Server`
  header or on error pages.
- Fixed response header injection in the kiosk sidecar: an encoded line break
  in a dashboard URL could add a header, such as `Set-Cookie`, to its redirect.
- The bundled Grafana is upgraded from 13.1.6 to 13.1.10, and the kiosk
  sidecar's nginx from 1.31.3 to 1.31.8, for their security fixes.

## [5.0.0] - 2026-11-12

### Added

- Grant the operator core Events `list` in the script-pod namespace for image
  pull tracing. Image tracing follows normal tracing configuration and sampling,
  with no separate option or environment flag. Existing Events `create` / `patch`
  permissions remain in place. Requires an operator image with image pull tracing
  support.

## [4.14.0] - 2026-11-03

### Added

- **`hub.snippetDefaultCloneDepth`** (`full` | `shallow` | `base`, default
  `full`) sets `HUB_SNIPPET_DEFAULT_CLONE_DEPTH` for snippet hooks without an
  explicit `clone_depth`. Unsupported values fail at render time. Existing
  `hub.extraEnv` entries for this variable take precedence, including
  `valueFrom` references, without rendering a duplicate environment variable.
  Upgrades retain full clones unless an override is configured.

## [4.13.0] - 2026-10-29

### Added

- **`grafana.provisioning.dbPassword.mode`** (`generate` | `secret` |
  `unmanaged`, default `generate`) — the same choice `hub.db.sqlapiPassword`
  has had since 3.19.0, now for the `grafana_user` role behind the dashboards'
  datasource. A shared Postgres cluster whose Hub DB role has no `CREATEROLE`
  could not run the migration with Grafana enabled: the migrate Job sent the
  password, `02_grafana` ran `ALTER ROLE … PASSWORD`, Postgres refused, and
  because the Job is a pre-upgrade hook the upgrade aborted. With
  `mode: unmanaged`, pre-create `grafana_user` with a password you choose and
  point `secretName` at a Secret holding it: the Hub hands it to the
  datasource, and the migrate Job no longer receives it, so the role's
  password is never changed. Unlike `sqlapiPassword`'s `unmanaged`, this mode
  requires `secretName`, because Lunar's own provisioning connects with it.
  Use letters and digits only: the Hub puts the password in a `postgres://`
  URL without percent-encoding. Existing values need no change: `secretName`
  without a `mode` still reads that Secret, exactly as before (ENG-1639).

- **Reserved `HUB_GRAFANA_DB_PASSWORD` in `hub.extraEnv`.** Set
  `grafana.provisioning.dbPassword.secretName` and `passwordKey` instead,
  pointing at the same Secret to preserve the existing password. This prevents
  `extraEnv` from overriding the chart credential or sending it to the migrate
  Job in `unmanaged` mode. The variable is rejected even with Grafana off.

## [4.12.1] - 2026-10-21

### Security

- The bundled Grafana (`grafana.mode: chart`) no longer calls grafana.com in
  the background or offers to send data to Grafana Labs; plugin installs still
  download from it. The chart now sets:

  | Variable | Value |
  | --- | --- |
  | `GF_PLUGINS_PUBLIC_KEY_RETRIEVAL_DISABLED` | `true` |
  | `GF_ANALYTICS_REPORTING_ENABLED` | `false` |
  | `GF_ANALYTICS_CHECK_FOR_UPDATES` | `false` |
  | `GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES` | `false` |
  | `GF_NEWS_NEWS_FEED_ENABLED` | `false` |
  | `GF_SNAPSHOTS_EXTERNAL_ENABLED` | `false` |
  | `GF_CLOUD_MIGRATION_ENABLED` | `false` |

  The first matters most. With key retrieval on, Grafana fetches the keys it
  verifies plugin signatures with from grafana.com, so anyone able to
  impersonate grafana.com to the Grafana pod (for example with a certificate
  from a compromised CA, as in the October 2026 eMudhra intermediate CA
  incident) could supply their own key and then a plugin signed with it. With
  it off, plugins verify against the key bundled in the Grafana image.
  Disabling external snapshots removes the option to publish a dashboard,
  query results included, to Grafana Labs' public snapshot service, and
  disabling cloud migration removes the option to upload dashboards and
  datasources to Grafana Cloud. The others stop usage reporting and update
  checks, and hide the news feed panel (which the browser, not Grafana, fetches).

  No values change. Any of these set in `grafana.extraEnv` takes precedence
  over the chart's value. Plugin installs still download from grafana.com
  (`grafana.provisioning.skipPlugins` covers installs without that egress).
  The external Grafana modes are unaffected: set these on your own Grafana.
  The Grafana pod restarts on upgrade.

## [4.12.0] - 2026-10-20

### Changed

- Update the Hub, operator, init, and sidecar images to 4.12.0.
  Dashboard provisioning follows the Hub version.

## [4.11.0] - 2026-10-13

### Added

- **`grafana.provisioning.extraEnv`** (default `[]`) — extra environment
  variables for the containers that run the `lunar-dashboards` provisioning
  tool: the provisioning Job and the reconverge sidecar in the Grafana pod. The
  default renders nothing, so installs that don't set it keep an identical
  Grafana pod template and no restart on upgrade.

- **Custom workload `labels`** (`hub.labels`, `grafana.labels`, and the new
  `operator.labels`; default `{}`) — merge onto each workload's Deployment
  `metadata.labels`, alongside the chart's standard `lunar.labels` (custom keys
  win on collision). `hub.labels` and `grafana.labels` also land on the
  `hub-migrate` and `grafana-provision` hook Jobs, and `hub.podLabels` /
  `grafana.podLabels` now reach those Jobs' pods (matching their
  `annotations` and `podAnnotations`), so a required-labels admission policy
  scoped to Deployments, Jobs, or Pods covers the whole install. Distinct from
  `podLabels`, which apply to pod templates; Deployment selectors and pod
  labels are unchanged. `hub.labels` and
  `grafana.labels` already existed as values but were never wired into a
  template. Empty by default — no change for existing installs.

## [4.10.0] - 2026-10-12

### Added

- **`operator.metricsPort`** (default `8080`) — the operator container now
  declares its Prometheus `/metrics` endpoint as a named `metrics` port, so a
  PodMonitor can scrape it. Alongside controller-runtime's own metrics it
  serves `lunar_snippet_pods{snippet_type, phase}`: current snippet pod counts
  in a fixed 20 series, however many pods churn through. Each replica reports
  the full count, so aggregate with `max`, not `sum`. The metric needs an
  operator image with earthly/lunar#3385 (ENG-1670); older images serve
  controller-runtime's metrics on `8080` only, so leave the default there.
- The Hub now mounts every `imagePullSecrets` entry read-only under
  `/secrets/image-pull/<name>/config.json` and points
  `HUB_IMAGE_PULL_CONFIG_DIR` at it, so the Hub can verify that a config's
  snippet images exist, using the credentials snippet pods pull with, before
  it accepts the config. No values change. Each volume is `optional` and maps
  only the `.dockerconfigjson` key, so a missing secret, or one of another
  type, leaves that registry unverified instead of keeping the Hub from
  starting. With `operator.scriptNamespace` set, the same secrets must also
  exist in the release namespace for the Hub to read them. Credentials that
  live on the node (ECR through the node IAM role, kubelet credential
  providers) aren't covered. Older Hub images ignore the variable. Pairs with
  earthly/lunar#3390.

### Changed

- The bundled Grafana (`grafana.mode: chart`) now compresses its API responses
  (`GF_SERVER_ENABLE_GZIP=true`; Grafana's default is off). The Catalogers
  dashboard's Tree and Diff tabs download the whole catalog document through
  `/api/ds/query` — around 27 MB per version at 42k components, roughly 38x
  smaller gzipped — so large catalogs open noticeably faster and move far
  fewer bytes. No values change; `grafana.extraEnv` still overrides it. The
  external modes are unaffected: enable gzip on your own Grafana (Grafana
  Cloud already does). Pairs with earthly/lunar#3367 (ENG-2136).

## [4.9.0] - 2026-10-05

### Added

- **`grafana.sso`** (default off) — sign people in to Grafana through the Hub.
  Grafana's login page becomes a single **Sign in with Lunar** button; the Hub
  sends the person to their Git platform (GitHub or GitLab) and lets them in if
  they hold `hub.read`, read access on the configuration repository. Everyone
  who gets in is a Viewer; a sign-in lasts at most 7 days and renews on its
  own, a sign-out sticks until the person asks to sign in again, and a lost
  `hub.read` takes effect within 15 minutes. Needs a Hub that serves `/oauth`
  (the release that includes earthly/lunar#3292 or later); upgrade the Hub
  before enabling it, since an older one answers Grafana's sign-in with a 404.

  In `chart` mode the chart does the whole thing: it configures the bundled
  Grafana's generic OAuth, generates the secret Grafana presents to the Hub
  (`<release>-grafana-sso`, kept like the other chart-managed secrets), and
  routes `/oauth` on Grafana's origin to the Hub through the kiosk sidecar, so
  it holds for the chart's ingress, yours, or a port-forward. In the `external`
  modes it renders the Hub's side and `NOTES.txt` prints what to configure on
  your Grafana.

  Grafana's password form is off while SSO is on. `grafana.sso.loginForm: true`
  keeps it, under the button and only on `/login?disableAutoLogin`, for whoever
  holds the admin secret: the way in by `kubectl port-forward`, where the
  sign-in cannot complete because it ends on `grafana.url`.

  The Hub signs in with a Git platform OAuth app: the one `lunar login` uses
  (`HUB_AUTH_OAUTH_APPS`; on GitHub with its `client_secret_path`), or a
  confidential application of the UI's own under `grafana.sso.forgeApp` — on
  GitLab the latter is what spares people the authorization page on every
  sign-in. `grafana.sso.provider` (`<forge>/<host>`) picks between apps. The
  render fails without `HUB_AUTH_SESSION_KEY_PATH` in `hub.extraEnv`, together
  with `grafana.anonymousViewer`, or with any `HUB_UI_OAUTH_*` /
  `GF_AUTH_GENERIC_OAUTH_*` entry in `extraEnv`, which the chart now owns.

## [4.7.1] - 2026-09-30

### Fixed

- Setting `operator.replicaCount: 0` now renders the operator Deployment with
  zero replicas instead of silently falling back to one (the template's
  `| default 1` treated `0` as unset). This lets you suspend the operator —
  e.g. during a maintenance window alongside `hub.replicaCount: 0` — without
  scaling it by hand. While suspended, no script pods are scheduled. The
  default stays `1`.

## [4.5.0] - 2026-09-25

### Fixed

- **The bundled Grafana is upgraded from 13.1.0 to 13.1.6.** This includes
  Grafana's fix for an unbounded goroutine and buffer leak in its gzip
  middleware when serving `HEAD` requests or when a compressed response write
  fails ([grafana/grafana#130893](https://github.com/grafana/grafana/pull/130893)),
  along with the security fixes from the intervening 13.1 patch releases.

- **A restart of the Grafana container no longer wipes the dashboards.** In
  `chart` mode the bundled Grafana had no volume at `/var/lib/grafana`, so its
  SQLite database — every dashboard, datasource and folder the chart had
  provisioned — lived in the container's writable layer. A restart of the
  Grafana *container* alone (an OOM kill at the memory limit, a failed
  liveness probe) discarded it, and because that is not a *pod* start, the
  reconverge sidecar that provisions at pod start did not run again. Nothing
  re-provisioned until the next Helm upgrade or a manual pod restart; on the
  tenant this was found on, the UI showed no dashboards for 13 minutes until
  the provisioning Job was re-run by hand (ENG-1947).

  **`grafana.dataVolume.type`** (default `emptyDir`) now mounts an `emptyDir`
  at `/var/lib/grafana`, so Grafana's state survives a container restart. Set
  it to `none` to mount nothing, as before. The generated volume is named
  `grafana-data`, now reserved in `grafana.volumes`. A new pod starts with a
  new `emptyDir`, then the existing reconverge sidecar provisions it once as
  before.

### Upgrading

The Grafana pod template changes (a new volume and mount), so the upgrade
restarts the Grafana pod once. Its state was not persisted before this release,
so nothing is lost that a pod restart didn't already lose; the sidecar
re-provisions it on start.

If you already mount something at `/var/lib/grafana` through
`grafana.volumeMounts`, set `grafana.dataVolume.type: none` before upgrading,
or the pod is rejected for two mounts at one path.

## [4.2.0] - 2026-09-16

### Added

- **`grafana.resourceSuffix` — several Hubs can now share one Grafana.**
  Every Grafana object a release owns was previously created under a fixed
  global identifier: the folder `lunar`, the datasources `lunar-postgresql`
  and `lunar-infinity`, and a hardcoded UID per dashboard. Pointing a second
  Hub (staging, another region, another business unit — each with its own
  Postgres) at the same Grafana therefore overwrote the first Hub's.

  Nothing errored when that happened, which is the point of this change: the
  datasource upsert is by UID, so the second install rewrote the first's
  connection details in place and the first Hub's dashboards carried on
  rendering — against the second Hub's database.

  Set a distinct suffix per release and they coexist:

  ```yaml
  # release "lunar-prod"                  # release "lunar-staging"
  grafana:                                grafana:
    mode: external                          mode: external
    url: "https://grafana.example.com"      url: "https://grafana.example.com"
    resourceSuffix: "-prod"                 resourceSuffix: "-staging"
  ```

  The suffix is applied to the folder, both datasources, and every dashboard
  UID, and the chart passes it to the Hub as `HUB_GRAFANA_RESOURCE_SUFFIX` so
  the `[More Details]` links in PR comments resolve to that release's
  dashboards rather than whichever Hub owns the unsuffixed ones. Letters,
  digits, `-` and `_`, up to 24 characters (Grafana caps a UID at 40); the
  chart rejects anything else at template time.

  Each Hub gets its own full copy of the dashboard set. That is deliberate
  rather than one shared copy behind a datasource picker: two Hubs are rarely
  on the same Lunar version, the dashboards have to match the schema of the
  Hub that installed them, and whichever Hub upgraded last would otherwise
  overwrite the other's.

  A suffixed release also stops claiming Grafana's default **home dashboard**.
  That is one org-wide preference, so with several Hubs installed every deploy
  would take the landing page off the previous one. Each Hub's dashboards are
  reachable in its own folder; set the org (or per-user) home dashboard by hand
  if you want one of them to be the default. Unsuffixed releases still set it,
  unchanged.

  In `grafana.mode: external-manual` there is no Job to set it on, so it adds
  `-e GRAFANA_RESOURCE_SUFFIX=...` to the command `NOTES.txt` prints instead.
  Pass it yourself if you don't use that command — a Hub configured with a
  suffix whose dashboards were installed without one has deep links pointing
  at dashboards that aren't there.

  Needs a Hub image that understands `HUB_GRAFANA_RESOURCE_SUFFIX`. Against an
  older Hub the dashboards are still namespaced correctly, but its deep links
  keep pointing at the unsuffixed UIDs.

  **Set it at first install and leave it alone.** Changing or removing it on an
  existing release re-keys everything: the release installs a fresh set under
  the new identifiers and orphans the old folder, dashboards, and datasources
  for you to delete by hand. Unset (the default) keeps the identifiers a
  single-Hub install has always used — an existing release renders
  byte-for-byte the same manifests as 4.1.0.

## [4.1.0] - 2026-09-16

### Added

- **`grafana.mode: external-manual`** — a new mode: same as `external`, but the
  chart renders no dashboard-provisioning Job. You run the `lunar-dashboards`
  tool yourself.

  Lunar's dashboards are installed by a tool that calls Grafana's HTTP API, and
  the chart has only ever run it in-cluster, so the connection to Grafana is
  always opened from inside the cluster. Some networks don't permit that
  direction even where an operator elsewhere can reach the same Grafana, and
  neither existing mode covered it: `external` schedules exactly the call that
  can't complete, and `"off"` drops the pieces a manual run needs — the
  read-only `grafana_user` role and its password, the `grafana-db` secret, and
  the Hub's `GetGrafanaEndpoint` / `GetGrafanaConnectionString`.

  `external-manual` keeps all of that and omits only the Job. It takes the same
  `grafana.url` and `grafana.auth` as `external`, and the Hub still vends the
  Grafana endpoint and database connection, so the tool finds what it expects.
  `NOTES.txt` prints the command to run, filled in for your release.

  **Nothing re-applies the dashboards in this mode.** They're versioned against
  the Hub image, so re-run the tool after every Lunar upgrade. Re-running is the
  update mechanism — every step is idempotent.

- **`grafana.provisioning.skipPlugins`** (default `false`) — skip the
  plugin-install step.

  Installing a panel plugin makes *Grafana* fetch it from `grafana.com`. A
  Grafana without that egress has to pre-install the three plugins out of band
  (`GF_INSTALL_PLUGINS`, a vendored `.zip`, an internal catalog mirror); this
  stops the tool trying and failing. It's also the escape hatch when the
  credential can't install plugins at all — an org-scoped service-account token
  cannot hold `plugins:install`, which the tool otherwise fails fast on rather
  than pushing dashboards whose panels wouldn't render. Datasources and
  dashboards still deploy either way.

  The tool has honoured `SKIP_PLUGINS` all along; it just wasn't reachable from
  chart values.

  In `external-manual` mode there is no workload to set it on, so it adds
  `-e SKIP_PLUGINS=true` to the command `NOTES.txt` prints instead. Pass the
  variable yourself if you don't use that command.

### Upgrading

Nothing changes for an existing install. `external-manual` is a new mode nobody
is on yet, `skipPlugins` defaults to today's behaviour, and `chart`, `external`
and `"off"` each render byte-for-byte identically to 4.0.0 — verified by
diffing the rendered output of all three against the previous chart with
generated secrets pinned.

That is why `skipPlugins: false` renders no environment variable rather than an
explicit `"false"`: adding one would change the Grafana pod template, and a
changed pod template rolls the pod, so upgrading would restart Grafana over a
setting nobody chose. `deploy.sh` already defaults it to false.

### Fixed

- **README:** the Grafana server image row still described the retired
  `ghcr.io/earthly/lunar-grafana` at `2.1.1`. The chart has run stock
  `grafana/grafana` since 3.0.0 — currently `13.1.0`.
- **README:** `grafana.mode` was written as a bare `off` in three places. YAML
  reads that as the boolean `false`, and the chart then fails with a type error
  from a template rather than the intended mode, so the documented spelling
  didn't work. Now quoted, with the reason. (The templates still only accept the
  string; making them tolerate the boolean is tracked separately.)
- The values table gained the `grafana.provisioning.*` rows, which it had been
  missing since the block was introduced in 3.0.0 — including
  `grafana.provisioning.dbPassword`, which another row already pointed at.

## [3.22.0] - 2026-09-13

### Added

- **Host-wide GitLab token entries.** `hub.gitlab.tokens[*].group` is now
  optional. An entry without it is host-wide: the token serves every group on
  `host` that no `group` entry claims, which is how an **instance service
  account** on a self-managed or GitLab Dedicated instance is meant to be used
  — one account, made a Maintainer of every group Lunar serves, one token,
  and inviting the account to a new group onboards it with no chart change.
  `group` entries always take precedence over the host-wide one. Its token is
  looked up at `<host>.token` inside `hub.gitlab.tokensSecret` (`host`
  defaulting to `gitlab.com`).

- **`hub.gitlab.tokens[*].tokenFile`** — the data key inside
  `hub.gitlab.tokensSecret` holding this entry's token, overriding the derived
  `<group>.token` / `<host>.token`. The GitLab counterpart of
  `hub.github.apps[*].privateKeyFile`, and needed for the same reason: two
  entries on one scope (a **pool** the Hub spreads reads across) would
  otherwise derive the same filename. It also lets one token back several
  scopes — a host-wide entry and a `group` entry can name the same file —
  and, because the data key no longer derives from the group, an entry with
  `tokenFile` may bind a token to a **subgroup** path (`platform/checkout`),
  which the Hub has matched by longest prefix all along but the chart could not
  express.

### Changed

- **GitLab validation no longer rejects a repeated group.** It rejected any two
  entries naming the same group; a pool is exactly that, so the check now fails
  only on an entry that repeats an earlier one exactly (same `host`, same
  `group` or both host-wide, same token file). A repeated group with distinct
  `tokenFile`s is a pool and renders. The token file is also validated as a
  Secret data key. Values with `group` on every entry and no `tokenFile` render
  byte-for-byte as before.

### Upgrading

- **A host-wide entry needs a Hub image that understands it.** Support landed in
  earthly/lunar#2848, first shipped in the `3.21.0` images; this chart's default
  image tags (`3.21.2`) include it. On an older Hub (`hub.image.tag` pinned below
  `3.21.0`) a group-less entry fails configuration validation and the Hub refuses
  to start, so the mismatch is loud rather than silent — but it is still a failed
  rollout. Keep `group` on every entry until the Hub image is at `3.21.0` or later.

## [3.21.1] - 2026-09-08

### Fixed

- Setting `hub.replicaCount: 0` now renders the Hub Deployment with zero
  replicas instead of silently falling back to one. This supports
  GitOps-managed maintenance windows where the serving Hub must remain stopped.
  The `lunar-hub-migrate` pre-install/pre-upgrade Job is independent and still
  runs while the Deployment is suspended.

## [3.19.0] - 2026-08-27

### Added

- **`hub.db.sqlapiPassword`** — the chart now supplies the password for
  `sqlapi_user`, the read-only Postgres role behind `lunar sql connection-string`.

  There was no chart value for it before this release. The password came in
  through `hub.extraEnv`, and an install that never set one did not get an empty
  password: `01_sqlapi/user.sql` omits the `PASSWORD` clause entirely, so a fresh
  database got a role with a NULL verifier that could not authenticate by any
  means, while the Hub went on vending `postgres://sqlapi_user:@…`. Only
  greenfield installs were affected — an already-migrated database keeps the
  password it was first created with — which is why this went unnoticed.

  | `mode` | Behavior |
  |---|---|
  | `generate` (default) | The chart creates a random 32-character password and keeps it across upgrades |
  | `secret` | Read from a Secret you manage (`secretName` + `passwordKey`) |
  | `unmanaged` | No environment variable at all — you pre-created the role and own its credential |

  `unmanaged` is the shared-Postgres-cluster case, where the Hub's DB role has no
  `CREATEROLE` and you created `sqlapi_user` yourself. The other two modes render
  `ALTER ROLE … PASSWORD` during migration, which that role cannot execute, and
  the migrate Job is a pre-upgrade hook — so the failure would abort the upgrade
  rather than just skipping the statement.

  The generated password is alphanumeric because the Hub builds the connection
  string without percent-encoding; a symbol in it would produce a URL that
  clients cannot parse.

  **An install already broken by this repairs itself on upgrade.** A
  `sqlapi_user` left with no password gets one as soon as the chart supplies it:
  the SQL API code package is re-applied in full on every migrate run, so the
  role's password is reset to the chart's value. There is no manual `ALTER ROLE`
  to run and nothing to clean up. Verified against a real database by
  `TestSQLAPIPasswordHealsAPasswordlessRole` in the Lunar repo, which also pins
  the reverse: with `mode: unmanaged` a role you pre-created keeps the password
  you gave it.

### Upgrading

- **Shared-cluster installs must set `hub.db.sqlapiPassword.mode: unmanaged` before
  upgrading.** This is a required action rather than a mode you might choose, and it
  is the one change here that fails *after* the upgrade has started.

  The [self-hosted prerequisites](https://docs-lunar.earthly.dev/install/hub/self-hosted/prerequisites#step-3-provision-postgresql)
  tell operators who cannot grant cluster-wide `CREATEROLE` to pre-create
  `sqlapi_user` themselves and leave the password unset. Until now "unset"
  was simply what happened when you set nothing. It is now spelled `mode: unmanaged`,
  and the default is `generate` — which makes the migration issue
  `ALTER ROLE sqlapi_user PASSWORD …` against a role the Hub's DB role has no
  authority over. Postgres refuses with `permission denied to alter role`, the code
  package is applied in a single transaction, and the migrate Job is a `pre-upgrade`
  hook, so the release aborts.

  The chart cannot inspect the database role's privileges, so it cannot warn you.
  If you pre-created `sqlapi_user`, add this before taking 3.19.0:

  ```yaml
  hub:
    db:
      sqlapiPassword:
        mode: unmanaged
  ```

  That renders exactly what your install rendered before — no `HUB_SQLAPI_PASSWORD`
  in either the Deployment or the migrate Job, and no `ALTER ROLE`. Nothing about
  your install changes.

  **If you also run Grafana, `unmanaged` alone is not enough.** `grafana_user` is
  created by the same mechanism with the same unguarded `ALTER ROLE`, and its
  password is chart-generated whenever `grafana.mode` is not `off`, with no
  equivalent opt-out. A shared-cluster install with Grafana enabled cannot complete
  a migration today, independently of this release; `grafana.mode: off` is the way
  through until that is addressed separately.

- **`HUB_SQLAPI_PASSWORD` set in `hub.extraEnv` now fails the render**, naming the
  values to move it to. The chart owns the variable as of this release, and
  Kubernetes would otherwise accept both copies and let the last one win — working
  by template ordering rather than by intent. A GitOps install on server-side apply
  would fare worse still and reject the object outright on the duplicate key, the
  same way the 3.17.0 note on `HUB_RETENTION_*` describes.

  This one fails safely: the render aborts before Helm touches the cluster, so
  nothing is half-applied and there is nothing to roll back. Two ways forward, and
  neither requires deleting anything first.

  **Keep your existing password.** Point the new value at the same Secret your
  `extraEnv` entry referenced. Nothing rotates, and connection strings already in
  use keep working:

  ```yaml
  hub:
    db:
      sqlapiPassword:
        mode: secret
        secretName: lunar-sqlapi
        passwordKey: password
  ```

  If you supplied the password inline as `value:` rather than through a
  `secretKeyRef`, create a Secret holding it first — the chart takes credentials
  only by reference, never as a literal value.

  **Or hand the password to the chart.** Drop the `extraEnv` entry and let the
  default apply. The chart generates its own Secret under a different name, so your
  old one is simply left unreferenced and can be deleted afterwards as cleanup. The
  password rotates, so re-fetch it with `lunar sql connection-string` and update any
  client holding the old one.

  **Do not delete the old Secret first.** The render fails while the `extraEnv` entry
  is still present, so you never reach the cluster either way — but deleting the
  Secret destroys the only copy of the password, and with it the option of keeping
  it. Change the values first and clean up afterwards.

## [3.17.0] - 2026-08-25

### Added

- **`hub.migrateJobBackoffLimit`** (default `10`, up from a hardcoded `2`) — how
  many times the migrate Job may retry before the release fails.

  This is the retry for lock contention. Changing a foreign key takes
  `ACCESS EXCLUSIVE` on **both** tables involved, so against a database still
  serving traffic a migration can lose a lock race — a deadlock, or a
  `lock_timeout` where the migration bounds its own wait. Both are transient,
  and the next attempt usually gets the lock.

  **How cheap a losing attempt is depends on the migration, not on the Hub
  version alone.** The bound is set by the individual migrations that want it
  rather than across the migrator, and deliberately so: a migrator-wide bound
  would also reach the concurrent index builds beside them, where
  `lock_timeout` aborts a `CREATE INDEX CONCURRENTLY` partway and leaves the
  index invalid. A bounded migration declines in seconds and retrying it is
  cheap. An unbounded one still queues on `ACCESS EXCLUSIVE`, and a queued
  `ACCESS EXCLUSIVE` blocks every reader behind it — so there a larger budget
  buys a longer block rather than a cheaper retry. No released Hub carries the
  bounded migrations yet.

  Two attempts was not a budget for something contention-driven. Kubernetes
  backs off exponentially between attempts (10s, doubling, capped at 6m),
  landing them at roughly `t = 0, 12, 32, 72, 152, 312s`. Ten is therefore a
  ceiling rather than what an upgrade spends: the bound that bites first is
  your Helm timeout, not `migrateJobActiveDeadlineSeconds`, and at the `5m`
  default attempt 6 falls outside it — **so a default `helm upgrade` gets five
  attempts, and the real gain is three to five.** Raise `--timeout` for the
  tail. A migration that is genuinely broken rather than unlucky still fails on
  the first attempt and every one after, so this costs nothing in the case that
  matters.

- **`hub.retention`** — first-class values for Hub data retention, which
  previously had to be passed as raw `hub.extraEnv`.

  ```yaml
  hub:
    retention:
      enabled: false        # master switch for the run-history sweep
      window: 90d           # how far back a run stays visible
      configWindow: 90d     # how long superseded config generations are kept
      cascadeEnabled: false # also prune those generations, and the Git tables
      vacuumEnabled: false  # reclaim the freed disk with a nightly VACUUM FULL
  ```

  **Off by default.** An install that sets none of these keeps run history
  forever, exactly as before this block existed, so upgrading changes nothing on
  its own.

  **`window` sets `HUB_RETENTION_RUNS` and `HUB_RETENTION_DERIVED` to the same
  value from one key, deliberately.** The Hub does not merely default them
  equal — it refuses to boot when they differ, because two of the derived
  surfaces are rebuilt from the run tables and would silently truncate
  themselves back to the runs window within a day. Exposing two keys would be
  exposing a boot failure. A separate `derivedWindow` can be added later,
  without a breaking change, once divergence is supported.

  **Write windows in days.** The grammar is Go's durations extended with `d`
  (24h) and `w` (7d), so `m` is still Go's *minutes*: `12m` is a twelve-minute
  window that passes every validation and deletes essentially all run history on
  the first sweep. Twelve months is `365d`.

  Two of these delete more than run rows, which is why they are separate
  switches rather than folded into `enabled`. `cascadeEnabled` removes the
  *definitions* history points at, and is the only thing that deletes a
  component. `vacuumEnabled` runs `VACUUM FULL`, which takes ACCESS EXCLUSIVE on
  each table it rewrites — readers stall for the duration and then succeed — and
  needs free disk of roughly the surviving data size. It is threshold-gated, so
  it runs on schedule and should rarely act.

  Four further keys expose the pace rather than the policy.
  `interval` (`1h`), `batchSize` (`5000`) and `maxBatchesPerRun` (`100`) bound
  the sweep; `vacuumLockTimeout` (`5s`) bounds the compaction's wait for
  ACCESS EXCLUSIVE. These matter most on the **first** sweep: an install
  turning retention on has years of rows to remove, and `maxBatchesPerRun` is
  the rate limit on that backfill — a budget for the whole tick, shared across
  the six runs-tier tables rather than per-table, so `batchSize` ×
  `maxBatchesPerRun` is the rows-per-tick ceiling. Lower it if the first sweep
  hurts, but note that a tick spending its whole budget on the runs tier skips
  the config-generation prune and the Git tier. The three sweep keys are
  validated at boot even when `enabled` is false, and none may be zero.

  `vacuumEnabled` is **not** gated by `enabled`. The compaction pass has its own
  queue and its own flag and never consults the master switch, so
  `enabled: false` with `vacuumEnabled: true` still compacts nightly.

  Requires a Hub image with the retention workers; on older images the variables
  are simply unread.

### Upgrading

- **Drop any `HUB_RETENTION_*` entries from `hub.extraEnv` when you adopt
  `hub.retention`.** `extraEnv` renders after this block, so keeping both emits
  the same variable names twice in the Hub container. A plain `helm upgrade` is
  last-wins and survives it — your `extraEnv` value still takes effect, and the
  API server only warns `hides previous definition of "HUB_RETENTION_ENABLED",
  which may be dropped when using apply`. **Server-side apply rejects the object
  outright** (`duplicate entries for key [name="HUB_RETENTION_ENABLED"]`), so a
  GitOps install running `ServerSideApply=true` fails its next sync rather than
  degrading quietly. Installs that never set these through `extraEnv` are
  unaffected.

## [3.16.0] - 2026-08-24

### Changed

- **`hub.db.connectionOptions` is now a map** of Postgres connection
  parameters. Not every consumer separates options the same way, and the chart
  now renders the right syntax for each, so the separator is no longer yours to
  get right:

  ```yaml
  hub:
    db:
      # How Lunar reaches its own database.
      connectionOptions:
        sslmode: require
      # What the Hub hands to SQL API clients. Empty inherits the above.
      sqlapiConnectionOptions: {}
  ```

  Keys render in sorted order rather than the order written, so migrating an
  existing multi-option string may reorder it. Nothing reads connection options
  positionally, so this is cosmetic.

### Added

- **`hub.db.sqlapiConnectionOptions`** (optional) — the connection options the
  Hub hands to SQL API clients, surfaced by `lunar sql`. Empty, the default,
  inherits `hub.db.connectionOptions`, so nothing about an existing install
  changes.

  Set it when SQL API clients reach Postgres by a different route than the Hub
  does — through a connection pooler on a hostname of its own, say, which
  clients should verify:

  ```yaml
  hub:
    db:
      sqlapiConnectionOptions:
        sslmode: verify-full
        sslrootcert: system
  ```

  (`sslrootcert: system` needs libpq 16 or newer; older clients need an
  explicit CA path.) It moves `HUB_SQLAPI_CONNECTION_OPTIONS` and nothing else.

### Deprecated

- **A plain string is still accepted for either field** and reaches every
  consumer verbatim, so upgrading from 3.15.0 renders unchanged. Strings are
  removed in 4.0.0.

  While you pass one:

  - Helm logs `warning: cannot overwrite table with non table`. It is
    informational; your string is applied.
  - A string carrying more than one option is wrong for some consumers, since
    they do not share a separator. The install notes flag it. Switching that
    value to a map fixes it.


## [3.15.0] - 2026-08-24

### Added

- **`operator.scriptPodTopologySpreadConstraints`** — spread the script pods the
  operator creates at runtime across zones, nodes or subnets, instead of letting
  the scheduler pile them onto whichever node it likes best. Joins the existing
  `scriptPodNodeSelector`, `scriptPodTolerations`, `scriptPodPriorityClassName`,
  `scriptPodAnnotations` and `scriptPodSecurityContext`.

  Two conveniences worth knowing about:

  - `labelSelector` is optional. Kubernetes treats an omitted `labelSelector` as
    matching *no* pods, which makes the constraint a silent no-op, so the
    operator fills in its own script-pod selector
    (`app.kubernetes.io/managed-by: lunar-snippet-operator`) when one is not
    given. Set it explicitly only to narrow the spread — for example to a single
    script type via `lunar.earthly.dev/snippet-type`.
  - `maxSkew`, `topologyKey` and `whenUnsatisfiable` are validated when the
    operator starts, so a bad value fails the operator's boot with a clear
    message instead of having the API server reject every script pod it goes on
    to build.

  **Prefer `whenUnsatisfiable: ScheduleAnyway`.** Script pods are ephemeral,
  high-churn and single-shot: under `DoNotSchedule`, a cluster that cannot
  satisfy the constraint leaves them Pending until the operator's pending-pod
  timeout and script throughput silently drops.

  Note this is a *distribution* control, not a *supply* one — it helps when
  something like per-subnet IP pressure is lopsided, but it adds no capacity.

  Requires an operator image that reads
  `OPERATOR_SNIPPET_POD_TOPOLOGY_SPREAD_CONSTRAINTS` — pin `operator.image.tag`
  to a release that includes it. The empty default (`[]`) emits no env var, so
  an existing install's rendered operator Deployment is unchanged apart from the
  usual `helm.sh/chart` version label.

### Changed

- **`operator.topologySpreadConstraints`** — documented that it spreads the
  operator Deployment's own replicas only, and cross-referenced the new
  `scriptPodTopologySpreadConstraints` for script pods. Comment-only; no
  rendered output changes.

## [3.14.0] - 2026-08-19

### Added

- **`hub.github.apps[].privateKeyFile`** (optional) — the data key in
  `appsSecret` holding that entry's PEM. Defaults to
  `<lowercase-owner>.pem`, so existing values render byte-for-byte
  unchanged.

  It exists so one owner can carry more than one App. GitHub's REST rate
  limit applies per App *installation*, so installing a second App on a busy
  org gives the Hub a second, independent budget — but two `apps` entries
  with the same owner would otherwise derive the same PEM filename and share
  a key. Requires Lunar Hub 3.14.0 or newer, which pools an owner's Apps and
  spreads read traffic across them; commit statuses and PR comments stay on
  the owner's first entry, because GitHub only lets the App that created a
  check run or comment update it. The version requirement is repeated in
  `values.yaml` and the README, since those are what an operator configures
  from.

### Changed

- **`hub.github.apps` uniqueness is now `(host, owner, appId)`** instead of
  owner alone. This admits the same owner name on two hosts (a github.com
  `earthly` and a GHES `earthly`), which the Hub has always supported and
  the chart previously rejected.

  Paired with a new guard: two *different* Apps resolving to the same PEM
  file now fail template rendering. That covers the case the relaxation
  would otherwise have opened up — same owner on two hosts derives one
  default filename for two different Apps, which would have had the second
  signing its JWT with the first's key. One App installed across several
  orgs still shares a key, which is legitimate.

## [3.13.3] - 2026-08-19

### Added

- **`hub.migrateJobActiveDeadlineSeconds`** — how long the pre-install/pre-upgrade
  migrate Job may run before Kubernetes kills it. Previously hardcoded, with no
  way to change it short of forking the chart.

### Changed

- **The migrate Job's deadline is now `3600`, up from a hardcoded `600`.** The
  old value was sized as though it were a budget for how long migrations may
  take. It isn't: it's a backstop that reaps a wedged Job, needed because the
  migrator's advisory lock waits forever, so a pod blocked behind another
  session would otherwise never exit.

  Sized as a budget, it fired on migrations that were healthy, just slow. Builds
  using `CREATE INDEX CONCURRENTLY` scale with table size, and a 17 GB install
  upgrading 3.12.0 → 3.13.2 spent roughly eight minutes inside a single
  concurrent build on a 2.1M-row table — overrunning the ten minutes and failing
  the hook with `DeadlineExceeded`.

  Ten minutes was also the worst available number, for two reasons. It matched
  the usual Helm timeout exactly, so the Job was killed at the precise moment
  Helm stopped waiting — ruling out the recovery where the upgrade reports
  failure but the work finishes in the background and the retry is a clean
  no-op. And a concurrent build cut short leaves an **invalid** index behind,
  which the migration's `CREATE INDEX CONCURRENTLY IF NOT EXISTS` then *skips*
  on every later run, so the retry reports success while the index stays
  unusable until someone drops it by hand.

  **How long an upgrade waits is your Helm timeout, not this value.** Keep this
  comfortably above it.

## [3.9.1] - 2026-08-10

### Added

- **`grafana.anonymousViewer`** (default `false`) — serve the bundled Grafana
  with no login. Unauthenticated visitors get the `Viewer` role in the default
  org and land straight on the dashboards, which is what makes the kiosk
  sidecar useful without handing out the admin password. Renders
  `GF_AUTH_ANONYMOUS_ENABLED` plus `GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer` on the
  Grafana Deployment; the role is fixed by the template rather than read from
  values, so it can't be widened to Editor/Admin by a typo, and the admin login
  form stays enabled for real Editor/Admin access.

  `chart` mode only: `[auth.anonymous]` is a Grafana server setting read at
  boot, so the chart can only apply it to the pod it owns. Setting it under
  `external` or `off` now fails the install instead of silently doing nothing.

  **Only enable this when Grafana is not reachable from the internet.** A
  Grafana `Viewer` can issue arbitrary queries against every provisioned
  datasource — restricting that is a Grafana Enterprise feature — so anonymous
  Viewer grants anyone who can reach the Service read access to the whole Lunar
  database through the read-only datasource.

## [3.9.0] - 2026-08-07

### Added

- **First-class GitLab authentication** (`hub.gitlab.*`, ENG-1409). One
  `hub.gitlab.tokens` entry per top-level group (`{group, host?, baseUrl?}`),
  with the group access tokens in a single operator-created Secret
  (`hub.gitlab.tokensSecret.secretName`, one `<lowercase-group>.token` key
  per entry) mounted at `/secrets/gitlab`. The chart renders
  `HUB_GITLAB_TOKENS` with each entry's `token_path` derived into that
  mount, mirroring the multi-App GitHub pattern. Replaces the documented
  `hub.extraEnv` + `hub.volumes` passthrough workaround.
- **`hub.gitlab.webhookSecret`** — the GitLab webhook signing secret,
  chart-generated as `<release>-gitlab-webhook` (lookup + `resource-policy:
  keep`) when `secretName` is empty, BYO otherwise; delivered as
  `HUB_GITLAB_WEBHOOK_SECRET` (requires a hub image with the operator-level
  fallback). Unlike GitHub there is no paste-back: the Hub registers project
  hooks itself and stamps the secret on them. Per-entry
  `tokens[].webhookSecret` remains as an advanced inline override.

### Changed

- **GitLab-only installs now render.** The GitHub-required guard became an
  at-least-one-forge guard: GitHub-only, GitLab-only, and mixed-forge values
  all template, while a partial config for either forge still fails with a
  specific message (missing/duplicate/non-top-level GitLab groups included).
  GitHub-only output is byte-for-byte unchanged. The chart-managed GitHub
  webhook secret and the NOTES entries for GitHub secrets now render only
  when GitHub is configured.
- **Hub, operator, script-init, script-sidecar, and dashboards images bumped to
  `3.9.0`**, tracking the `lunar-hub` 3.9.0 release. The chart moves in lockstep
  with the hub so an upgrade picks up the matching images without overriding
  tags by hand.

## [3.6.1] - 2026-08-03

### Added

- **`grafana.replicaCount`** — scale the bundled Grafana Deployment beyond a
  single replica. Requires `grafana.db.host` (below) once > 1 — the chart
  fails fast otherwise, since Grafana's default per-pod SQLite backend can't
  be shared across replicas.
- **`grafana.db`** — points Grafana's own backend store (sessions, orgs,
  annotations — distinct from the read-only dashboard datasource under
  `grafana.provisioning.dbPassword`) at Postgres instead of the default
  per-pod SQLite. Wires `GF_DATABASE_*` on the Grafana container.
- **`grafana.kiosk`** — settings for the kiosk sidecar (the nginx proxy that
  injects `?kiosk` into dashboard URLs): `image.repository`/`image.tag`
  (previously hardcoded to `nginx:1-alpine`, now defaulting to the tighter
  `nginx:1.31.3-alpine` so it doesn't drift per-node), `resources`, and
  `securityContext` — all separate from the `grafana.*` knobs above since
  it's a different container with a different footprint and uid.
- **`grafana.topologySpreadConstraints`** — spread Grafana replicas across
  nodes. Defaults to a soft node-spread (`ScheduleAnyway`, no-op at
  `replicaCount: 1`), matching the `hub` default; set explicitly to override.
- Liveness/readiness probes on all three containers in the Grafana pod
  (`grafana`, `kiosk`, `provision-reconverge`) — previously none, so a wedged
  container wasn't detected by Kubernetes.
- The Grafana provisioning Job now honors `grafana.annotations` and
  `grafana.podAnnotations`, matching the existing hub/operator pattern.

### Changed

- **`grafana.securityContext` no longer applies to the kiosk sidecar.** It now
  scopes to the Grafana server container only; the kiosk container reads the
  new `grafana.kiosk.securityContext` (default `{}`). **If you set
  `grafana.securityContext`, copy the block to `grafana.kiosk.securityContext`
  when upgrading** — otherwise the kiosk container loses those settings
  silently (or, under an enforced Pod Security Standards namespace, the pod
  can be rejected outright).

## [3.6.0] - 2026-07-30

### Changed

- **Hub, operator, script-init, script-sidecar, and dashboards images bumped to
  `3.6.0`**, tracking the `lunar-hub` 3.6.0 release. No template or values
  changes in this release — the chart moves in lockstep with the hub so an
  upgrade picks up the matching images without overriding tags by hand.

## [3.4.1] - 2026-07-20

### Added

- **`operator.scriptInitContainerSpec` and `operator.scriptSidecarContainerSpec`** —
  set the container spec for the init and sidecar containers the operator injects
  into each script pod (one of each, shared across all script types). Same overlay
  rules as the `operator.scriptContainerSpec*` settings: you set `resources`, env,
  and so on, while the operator overlays the image, env, and volume mounts. Set
  `resources` here so the init and sidecar containers satisfy a namespace
  `ResourceQuota` or `LimitRange` that requires requests. Empty (`{}`) uses the
  operator's built-in defaults.

## [3.2.1] - 2026-07-14

### Added

- **Operator pods can be spread with `operator.topologySpreadConstraints`.**
  Opt-in — set it to spread the operator across nodes or zones when running more
  than one replica. Empty by default (no constraints applied).
- **The Hub migration job now honors `hub.annotations` and `hub.podAnnotations`.**
  Applied to the pre-install/pre-upgrade migration Job and its pod, matching the
  annotation controls already available on the long-running components.

## [3.1.0] - 2026-07-13

### Added

- **`operator.scriptPodAnnotations` and `operator.scriptPodSecurityContext`** — set
  pod annotations and a pod-level `securityContext` (`fsGroup`, `runAsUser`,
  `seccompProfile`, …) on the script pods the operator spawns at runtime. The
  pod-level `securityContext` is commonly required to run under a "restricted" Pod
  Security Standards namespace. These join the existing `scriptPodNodeSelector`,
  `scriptPodTolerations`, and `scriptPodPriorityClassName`; container-level
  securityContext is set separately via `operator.scriptContainerSpec*`. Requires an
  operator image that reads `OPERATOR_SNIPPET_POD_ANNOTATIONS` /
  `OPERATOR_SNIPPET_POD_SECURITY_CONTEXT` — pin `operator.image.tag` to a release
  that includes it.

## [3.0.0] - 2026-07-11

### Breaking

- **`grafana.enabled` + `grafana.provisioning.enabled` are replaced by a single
  `grafana.mode`** — `chart` (bundled Grafana pod + dashboards; the default),
  `external` (dashboards provisioned into your own Grafana), or `off` (neither).
  The chart fails fast if either removed key is still set.
- **`grafana.externalURL` → `grafana.url`; `grafana.admin` → `grafana.auth`.**
  `auth` keeps `secretName` / `userKey` / `passwordKey` and adds an optional
  `tokenKey` for a service-account token (Grafana Cloud/Enterprise). `external`
  mode requires `url` + `auth.secretName`.
- **Coordinated upgrade with the Hub.** Grafana provisioning now requires a
  matching Hub — pin `hub.image.tag` to this release and upgrade them together.
- **Manifests with duplicate snippet names are now rejected.** If a manifest
  imports the same policy or collector more than once and they resolve to the
  same name, loading now fails — give each import a unique `name:`. Manifests
  that previously loaded this way must be updated.

### Changed

- **Grafana is now stock upstream `grafana/grafana` (default `13.1.0`), not a
  Lunar-built image.** Dashboards, datasources and plugins are installed over the
  Grafana API instead of baked into the image.
- **`block-release` checks are no longer shown on pull requests.** PR comments and
  commit statuses now show only the checks that gate the PR (`block-pr` and
  `block-pr-and-release`).

### Added

- **Provision dashboards into a bring-your-own Grafana (`grafana.mode: external`),
  or disable Grafana entirely (`off`).**

### Fixed

- **Closed and merged pull requests no longer appear as "Active"** in dashboards
  and the SQL API.

- **Check dashboards and the SQL API `checks` views now show one row per applying
  import** — results are no longer duplicated when the same policy applies through
  multiple imports. Update any custom queries that relied on the previous grain.

### Security

- **The snippet execution base image was updated** to clear known curl CVEs.


## [2.17.0] - 2026-07-09

### Changed

- **images**: default image tags (hub, operator, init, sidecar, grafana) bumped
  to `2.8.0` — the lunar-hub 2.8.0 release. Highlights: operator Manager leader
  election (active-active snippet execution with single-leader pod GC at
  `operator.replicaCount >= 2`, completing the RBAC/`replicaCount` support added
  in 2.16.0), pre-merge `lunar-config.yml` validation (`hub pull --dry-run` +
  JSON Schema), and `LUNAR_COMPONENT_META` surfacing catalog component metadata
  to collectors and policies. Image-tag bump only — no chart template changes.

### Security

- Patches `golang.org/x/net` and OpenSSL CVEs across all published images (hub,
  grafana, operator, init, sidecar): `yq` bumped to 4.53.3 and the Alpine base
  to 3.23.5. Upgrading the chart pulls the patched images.

## [2.16.0] - 2026-07-08

### Added

- `operator.replicaCount` (default `1`) — run the snippet operator at N≥2. Safe
  at N>1 on an operator image with Manager leader election (lunar ENG-1136):
  snippet execution stays active-active (River workers) while exactly one replica
  runs the pod-GC reconciler via a leader-election `Lease`. On a pre-LE image, N>1
  is still safe but runs N duplicate (idempotent) GC passes.
- Leader-election RBAC on the operator `Role`: `coordination.k8s.io/leases` (the
  `events` grant already existed). Required when `operator.replicaCount > 1` on
  the leader-elected image.

## [2.15.0] - 2026-07-08

### Changed

- **images**: default image tags (hub, operator, init, sidecar, grafana) bumped
  to `2.7.0` — the lunar-hub 2.7.0 release. This is the multi-replica HA hub:
  `replicaCount >= 2` support with a PodDisruptionBudget, cross-replica secret-cache
  and doneness-cache invalidation, advisory-lock dedup of PR comments and check-runs,
  readiness-gated S3 bundle backfill at boot, and reduced GitHub API pressure at
  `N >= 2`. Image-tag bump only — no chart template changes.

## [2.13.0] - 2026-07-03

### Changed

- **hub**: added a `preStop` hook (`hub.preStopSleepSeconds`, default 10s) that
  sleeps before SIGTERM, giving k8s time to deregister the pod from the Service
  so new requests stop arriving before the hub drains (graceful shutdown, Hub HA
  R4, ENG-1120). `terminationGracePeriodSeconds` (60) covers this plus the hub's
  shutdown budget (`HUB_SHUTDOWN_TIMEOUT`, 45s).
- **hub**: the readiness probe now targets `/ready` (was `/health`) with
  `failureThreshold: 1`, so the pod reports not-ready as soon as the hub begins
  graceful shutdown and k8s deregisters it. Liveness still targets `/health`
  (process-only, so a draining or DB-blipped pod is never restarted). Requires a
  hub image that serves `/ready` (lunar-hub with ENG-1120).
- **images**: default image tags (hub, operator, init, sidecar, grafana) bumped
  to `2.6.0` — the first hub release that serves `/ready` — in lockstep with the
  readiness-probe change above, so the chart default never points at an image
  that 404s the probe.

## [2.12.0] - 2026-07-02

### Changed

- **Hub `/var/lib/lunar` is now an ephemeral `emptyDir`, not a PVC.** The hub
  holds no durable state on disk — only re-extracted runtimes and a rebuildable
  snippet-code cache (code is served from S3) — so the RWO `hub-data`
  PersistentVolumeClaim is removed in favour of an `emptyDir` with a configurable
  `hub.stateDir.sizeLimit` (default `2Gi`). This removes the last per-instance
  source of truth on the hub filesystem, so the hub `RollingUpdate`s at
  `replicaCount > 1` with no shared-volume contention. Supersedes the 2.11.0
  render-time guard that forced persistence off for HA — there is no longer a
  persistence toggle to conflict, so both the guard and `Recreate` strategy are
  gone.

### Removed

- **`hub.persistence`** (`.enabled`/`.storageClass`/`.size`/`.accessModes`) and
  the `hub-data` PVC template — replaced by the ephemeral `emptyDir` above.
- **`hub.rootDir`** / the `HUB_ROOT_DIR` env var — dead/legacy; no such hub
  config field.

> **Upgrade note.** The existing `<release>-hub-data` PVC carried
> `helm.sh/resource-policy: keep`, so upgrading will not delete it — it's simply
> orphaned; remove it manually to reclaim storage. **Sequencing:** deploy the B1
> S3-serve stack and trigger one manifest re-pull (so the current manifest has S3
> `bundle_key`s) *before* moving replicas onto cold-disk `emptyDir` pods.
>
> Note: version sequences after 2.11.0 — reconcile if another chart PR lands a
> 2.12.0 first.

## [2.11.0] - 2026-07-02

### Added

- **Multi-replica baseline for the hub.** New `hub.replicaCount` (default `1`,
  unchanged behavior), `hub.terminationGracePeriodSeconds` (default `60`),
  `hub.topologySpreadConstraints` (default none), and an optional
  `hub.podDisruptionBudget` (default **off** — a PDB on a single replica can
  block voluntary node drains; enable for HA). These let the hub run at
  `replicaCount > 1` healthily (spread across nodes/zones, drain-safe). HA also
  requires `hub.persistence.enabled=false` (hub state lives in Postgres) — the
  chart now **fails fast at render time** on `replicaCount > 1` with persistence
  still enabled, instead of leaving replicas stuck contending for one RWO PVC.
  A **soft node-spread is applied by default** (maxSkew 1 across
  `kubernetes.io/hostname`, `ScheduleAnyway`) so multi-replica deploys survive a
  node loss without extra config; override via `hub.topologySpreadConstraints`.
  The chart also **fails fast if the PDB sets both `minAvailable` and
  `maxUnavailable`** (the API server rejects that).

> Note: version sequences after 2.10.0 — reconcile if another chart PR lands a
> 2.11.0 first. The emptyDir change (charts#68) supersedes the persistence
> fail-fast guard here.

## [2.10.0] - 2026-07-02

### Added

- **Deployment-level `annotations`.** New `hub.annotations`, `grafana.annotations`,
  and `operator.annotations` render onto each workload's Deployment `metadata`
  (distinct from the existing `podAnnotations`, which apply to the pod template).
  `hub.annotations` and `grafana.annotations` already existed as chart values but
  were never wired into a template; `operator.annotations` is new. Empty by
  default — no behavior change for existing installs.

## [2.9.0] - 2026-07-01

### Added

- **Configurable Postgres connection budget (R9).** New `hub.db.maxOpenConns`,
  `hub.db.maxPoolConns`, and `hub.db.operatorPoolSize` render to
  `HUB_DB_MAX_OPEN_CONNS` / `HUB_DB_MAX_POOL_CONNS` / `HUB_MAX_OPERATOR_POOL_SIZE`.
  Defaults are the hub's existing values (`40 / 40 / 5`), so a single-replica
  install is **unchanged** — no pool regression. The total Postgres connection
  count is `replicaCount × (maxOpenConns + maxPoolConns + operatorPoolSize)`, so
  **multi-replica deploys should lower `maxOpenConns`/`maxPoolConns`** to fit
  `max_connections` (keep `maxPoolConns` ≥ peak concurrent River workers — the
  sum of `hub.maxWorkers.*` — to avoid store-query serialization), and consider a
  connection pooler for larger N. See the HA operations runbook.

## [2.8.1] - 2026-07-01

### Docs

- Correct the `hub.grpc.maxConnectionAgeGrace` guidance. The prior note claimed
  grace must exceed a 600s idle-stream timeout so streams finish inside the
  window — but `PullManifest` (the one long server-stream) is kept open by a 30s
  heartbeat and can outlast any idle timeout, so 600s was never the bound. It's a
  non-issue in practice: `PullManifest` is only invoked by the one-shot `lunar`
  CLI on a freshly-dialed connection (age 0 → full runway), and the long-lived
  fetch client uses unary calls. Comment-only; no behavior change. (charts#69 nit)

> Note: patch on 2.8.0 — reconcile if another chart PR lands a 2.8.1 first.

## [2.8.0] - 2026-07-01

### Added

- **gRPC connection cycling for HA (R7).** New `hub.grpc.maxConnectionAge` and
  `hub.grpc.maxConnectionAgeGrace` (defaults `30m` / `10m`) render to
  `HUB_GRPC_MAX_CONNECTION_AGE` / `HUB_GRPC_MAX_CONNECTION_AGE_GRACE`. Bounding
  connection age makes long-lived HTTP/2 clients periodically reconnect, so they
  redistribute across hub replicas as the fleet scales and drop off a draining
  replica during a rollout instead of pinning to the one they first reached. The
  grace default (`10m`) exceeds the hub's 600s idle-stream timeout so a normal
  stream (e.g. `PullManifest`) completes inside the grace window rather than
  being cut. Requires a hub image with the knobs (earthly/lunar#1967); older
  images ignore the env vars. Set both to `0` to disable (single-instance).

> Note: additive; enabling by default is safe (clients transparently re-resolve
> on GOAWAY).

## [2.7.0] - 2026-07-01

### Fixed

- **Migrate Job no longer sets `serviceAccountName`.** As a pre-install hook the
  Job runs *before* the chart's ServiceAccount is created, so referencing it made
  the Job unschedulable on a **fresh** install (`serviceaccount "…" not found` →
  the Job burns `activeDeadlineSeconds` → `DeadlineExceeded` → `helm install`
  fails). The migrator makes no Kubernetes API calls (it only talks to Postgres),
  so it now uses the namespace `default` SA. Only affected first/greenfield
  installs — an upgrade already had the SA from the prior release. Image pulls are
  unaffected (`imagePullSecrets` is on the pod spec).

> Note: version sequences after 2.6.0 — reconcile if another chart PR lands a
> 2.7.0 first.

## [2.6.0] - 2026-07-01

### Fixed

- **Migrate Job now renders `hub.extraEnv`** (parity with the hub Deployment). The
  chart supplies SQL-API credentials only through `hub.extraEnv` (there is no
  dedicated `HUB_SQLAPI_*` value), and the 2.5.0 migrate Job omitted it — so on a
  **fresh** database the `01_sqlapi/user.sql` migration created the `sqlapi_user`
  role **without** a password, leaving the SQL API unable to authenticate. This
  only affected first/greenfield installs (an already-migrated DB doesn't re-run
  the migration), which is why it wasn't caught by an in-place upgrade. Any env you
  already set in `hub.extraEnv` for the hub (e.g. `HUB_SQLAPI_PASSWORD`) now also
  reaches the migrator.

> Note: version sequences after 2.5.0 — reconcile if another chart PR lands a 2.6.0
> first.

## [2.5.0] - 2026-06-26

### Changed

- **Migrations now run as a pre-rollout hook Job**, not at hub boot. A
  `hub-migrate` Job runs `/bin/lunar-hub-migrate` once per release via a Helm
  `pre-install`/`pre-upgrade` hook — before the hub Deployment is updated — so
  migrations complete and gate the rollout. The hub server asserts the schema
  is current at boot and refuses to start if it's behind, which also makes
  scaled-up/restarted pods safe (they don't run the Job). This replaces the
  per-pod init-container approach and is a prerequisite for running the hub as
  multiple replicas.
- Bump the hub, snippet operator/init/sidecar, and grafana image tags
  `2.4.1 → 2.5.0` so a default install of this chart pulls a hub image that
  ships `/bin/lunar-hub-migrate`. **Publish this chart version only once the
  2.5.0 images exist** (released from lunar).

### Requires

- A hub image that ships `/bin/lunar-hub-migrate`, **no longer migrates at
  boot**, and **asserts the schema at boot** (lunar ≥ the build that removes
  boot migration and adds the schema assertion). Older hub images are
  incompatible with this chart version (the migrate binary is absent, and a
  matching hub image won't self-migrate).

## [2.4.1] - 2026-06-24

### Changed

- Bump the hub, snippet operator/init/sidecar, grafana, and agent images
  to `2.4.1`. Highlights carried by the new images:
  - **Buildkite**: PR builds are scoped to the components actually
    changed, and webhook authentication is now durable via
    `HUB_BUILDKITE_WEBHOOK_TOKEN`.
  - **Operator**: runner-pod OOM kills are reported together with the
    snippet identity that triggered them, for faster diagnosis.
  - **Performance**: dashboard UI materialization is coalesced through a
    dirty table and refreshed more efficiently, cutting load and update
    lag on busy hubs.
  - **Security**: high-severity Go dependency updates
    (`golang.org/x/crypto`, `golang.org/x/net`, `golang.org/x/sys`,
    `jackc/pgx`).

## [2.4.0] - 2026-06-17

### Added

- `hub.github.apps[].host` and `hub.github.apps[].baseUrl` (both
  optional) let one multi-App Hub serve GitHub Enterprise Server orgs
  alongside github.com / GitHub Enterprise Cloud. When set, they render
  into the matching `HUB_GITHUB_APPS` entry as `host` / `base_url`, so
  the Hub keys that org's components by `(host, owner, name)` and calls
  its GHES API endpoint. Both default to github.com behaviour and are
  omitted from the rendered JSON when empty, so existing github.com-only
  multi-App configs render byte-for-byte unchanged. The Hub-side support
  shipped earlier in `earthly/lunar` (ENG-720); this exposes it through
  the chart (ENG-720 Phase 11).

## [2.3.1] - 2026-06-17

### Changed

- Grafana: moved the static, image-coupled `GF_*` settings out of the
  Grafana Deployment `env` and into the `lunar-grafana` image
  (`GF_INSTALL_PLUGINS`, `GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS`,
  `GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH`, `GF_USERS_ALLOW_SIGN_UP`,
  `GF_USERS_DEFAULT_THEME`, `GF_FEATURE_TOGGLES_ENABLE`). They now version
  with the image and no longer shadow it; override per-deployment via
  `grafana.extraEnv`. Requires a `lunar-grafana` image with these baked in
  (built from the matching `grafana/Earthfile`).

## [2.3.0] - 2026-06-05

### Added

- `operator.scriptPodPriorityClassName` (default `""`) sets the
  `priorityClassName` on every script pod the operator creates
  (earthly/lunar#1784), rendered as `OPERATOR_SNIPPET_POD_PRIORITY_CLASS_NAME`.
  Empty leaves the field unset, so pods take the cluster's default
  priority. The referenced PriorityClass must already exist in the
  cluster. Foundational for forcing snippets to be terminated before
  service pods in single-namespace setups, or prioritizing workloads
  in shared scratch namespaces.

## [2.2.1] - 2026-05-27

### Fixed

- Grafana: three bugs in the cronos Runs dashboard
  (earthly/lunar#1710). The `[collectors]`/`[policies]` links
  from the component dashboard now land on populated rows;
  policy script names in the Queued tab render as clickable
  links; the `Created` column displays relative time. Ships
  in `lunar-grafana:2.2.1`.

### Changed

- Hub: new partial B-tree index on `snippet_runs (started_at
  DESC) WHERE started_at IS NOT NULL` (earthly/lunar#1708)
  speeds up narrow-window Runs queries (~300× on a
  `started_at`-only filter, ~6.5× on a 1-day panel render).
  Applied by the hub's migration runner on startup; fresh
  environments build the index inline with a brief
  `ShareLock` on `snippet_runs`.

## [2.2.0] - 2026-05-26

### Added

- Multi-App GitHub auth. New `hub.github.apps` list pairs each
  `{owner, appId, installId}` with a per-owner PEM in an
  operator-managed Secret referenced by `hub.github.appsSecret`.
  In multi-App mode the chart renders `HUB_GITHUB_APPS` JSON and
  mounts the Secret at `/secrets/github-apps`. The legacy
  `hub.github.app.*` single-App configuration is unchanged and
  remains supported; render-time validation enforces mutual
  exclusivity between the two modes.

## [2.1.0] - 2026-05-25

### Added

- `hub.secrets.<scope>.perKey` (default `false`) flips the script-secrets
  delivery shape for each scope from a single `HUB_<SCOPE>_SECRETS=KEY1:VAL1,...`
  env var (`secretKeyRef`) to a per-key `envFrom: secretRef + prefix:` mount,
  surfacing each data key as `HUB_<SCOPE>_SECRET_<KEY>=<value>`. Operators
  can now rotate or add a single key with `kubectl patch secret` without
  re-supplying all the others. Requires hub >= 2.2.0; the hub merges both
  shapes when both are configured (per-key wins on conflict) so callers
  can migrate one key at a time. See README "Script secrets (optional)"
  for the full migration walkthrough.

## [2.0.0] - 2026-05-20

### Breaking

- **Dual-ingress topology.** Webhooks can now be exposed on a separate
  ingress from the API. `hub.ingress` reshaped into `hub.ingress.api`
  and `hub.ingress.webhooks`. The previous single-host ingress
  configuration is no longer accepted.
- `publicBaseURL` removed in favor of the new ingress shape plus
  `hub.webhookURL` for BYO fallback. The chart computes per-component
  URLs from the right ingress.

### Changed

- `HUB_GRAFANA_URL_BASE` and Grafana's own `GF_SERVER_ROOT_URL` resolve
  from a trust-boundary-correct chain (api ingress → grafana ingress →
  explicit `hub.grafanaURLBase` → `hub.webhookURL` fallback), instead
  of always pointing at the public webhook ingress. Fixes OIDC
  redirect-URI breakage on split-host installs.

## [1.0.2] - 2026-05-18

### Added

- Worker concurrency values under `hub.maxWorkers.{collect,policy,cronCollect,cataloger}`
  surface the Hub's `HUB_MAX_WORKERS_*` env vars through the chart.
- Operator pool size and Hub operator-queue pool size are configurable;
  defaults are unlimited.

## [1.0.1] - 2026-05-17

### Fixed

- Image tag pin uses the release version `2.1.1` rather than the
  `v`-prefixed `v2.1.1`, which did not exist in the registry.

## [1.0.0] - 2026-05-17

### Breaking

- "Snippet" → "Script" rename throughout values and templates.
  `operator.snippet*` keys are gone; use the new `script*` equivalents.
- Default image pulls switched from Docker Hub (`earthly/lunar-*`) to
  GitHub Container Registry (`ghcr.io/earthly/lunar-*`). Set
  `image.registry` back to `docker.io` for tenants still pinning
  Docker-Hub-only dev-build SHAs.
- All images pinned to the release version `2.1.1` instead of floating
  `main`.

### Changed

- README rewritten: values reference, image rows, and inline mentions
  updated for the rename. "snippet" survives only in the image names
  themselves.

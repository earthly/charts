{{/*
Expand the name of the chart.
*/}}
{{- define "lunar.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "lunar.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "lunar.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "lunar.labels" -}}
helm.sh/chart: {{ include "lunar.chart" . }}
{{ include "lunar.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "lunar.selectorLabels" -}}
app.kubernetes.io/name: {{ include "lunar.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "lunar.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "lunar.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
Namespace where script pods run. Defaults to the release namespace.
*/}}
{{- define "lunar.scriptNamespace" -}}
{{- .Values.operator.scriptNamespace | default .Release.Namespace }}
{{- end }}

{{/*
"true" when any GitHub auth signal is present, "" otherwise. Gates the
GitHub env/secret rendering so GitLab-only installs don't reference GitHub
secrets that don't exist. app.owner counts as a signal deliberately: a
PARTIAL config (owner set, ids missing) must route into githubAuthCheck's
specific failure, not silently render a GitHub-less hub — the ids-and-owner
trio are the only usable signals (privateKey.secretName has a non-empty
default, so it can't distinguish configured from untouched).
*/}}
{{- define "lunar.githubConfigured" -}}
{{- if or (gt (len .Values.hub.github.apps) 0) (gt (int .Values.hub.github.app.id) 0) (gt (int .Values.hub.github.app.installId) 0) (.Values.hub.github.app.owner) -}}true{{- end -}}
{{- end }}

{{/*
Fail fast when no Git platform is configured at all, then validate each
configured forge. GitHub-only, GitLab-only, and mixed-forge all render; a
PARTIAL config for either forge still fails loudly (per-forge checks below).
*/}}
{{- define "lunar.forgeAuthCheck" -}}
{{- $hasGithub := include "lunar.githubConfigured" . -}}
{{- $hasGitlab := gt (len .Values.hub.gitlab.tokens) 0 -}}
{{- if and (not $hasGithub) (not $hasGitlab) -}}
{{- fail "no Git platform configured: set hub.github.app / hub.github.apps (GitHub) and/or hub.gitlab.tokens (GitLab) — at least one forge is required" -}}
{{- end -}}
{{- if $hasGithub -}}
{{- include "lunar.githubAuthCheck" . -}}
{{- end -}}
{{- if $hasGitlab -}}
{{- include "lunar.gitlabTokensCheck" . -}}
{{- end -}}
{{- end }}

{{/*
Fail fast when GitHub App auth is misconfigured. Called from
lunar.forgeAuthCheck only when GitHub is configured.
*/}}
{{- define "lunar.githubAuthCheck" -}}
{{- $hasApps := gt (len .Values.hub.github.apps) 0 -}}
{{- $hasLegacy := or (gt (int .Values.hub.github.app.id) 0) (gt (int .Values.hub.github.app.installId) 0) -}}
{{- if and $hasApps $hasLegacy -}}
{{- fail "hub.github.apps is mutually exclusive with hub.github.app.id / hub.github.app.installId. Use one mode or the other." -}}
{{- end -}}
{{- if $hasApps -}}
{{- include "lunar.githubAppsCheck" . -}}
{{- else -}}
{{- if not (gt (int .Values.hub.github.app.id) 0) -}}
{{- fail "hub.github.app.id is required (numeric, non-zero), or use hub.github.apps for multi-App routing. Run scripts/create-github-app.sh in the lunar repo to create one if you don't have it yet." -}}
{{- end -}}
{{- if not (gt (int .Values.hub.github.app.installId) 0) -}}
{{- fail "hub.github.app.installId is required (numeric, non-zero). It's the installation ID for the App on your org or repo." -}}
{{- end -}}
{{- if not .Values.hub.github.app.privateKey.secretName -}}
{{- fail "hub.github.app.privateKey.secretName is required. Create a Kubernetes secret holding the App's private-key PEM." -}}
{{- end -}}
{{- if not .Values.hub.github.app.owner -}}
{{- fail "hub.github.app.owner is required (chart >= 2.2.0). It's the GitHub org or user the App is installed on. Operators upgrading from chart < 2.2.0 must set this; the Hub now requires HUB_GITHUB_APP_OWNER to route webhooks." -}}
{{- end -}}
{{- end -}}
{{- end }}

{{/*
Validate the multi-App config (hub.github.apps + hub.github.appsSecret).
Called from lunar.githubAuthCheck when apps is non-empty.
*/}}
{{- define "lunar.githubAppsCheck" -}}
{{- if not .Values.hub.github.appsSecret.secretName -}}
{{- fail "hub.github.appsSecret.secretName is required when hub.github.apps is set. Create a Kubernetes secret with one PEM key per entry, named '<lowercase-owner>.pem' (or whatever that entry's privateKeyFile overrides it to)." -}}
{{- end -}}
{{- $seen := dict -}}
{{- $seenFiles := dict -}}
{{- range $i, $app := .Values.hub.github.apps -}}
{{- if not $app.owner -}}
{{- fail (printf "hub.github.apps[%d].owner is required" $i) -}}
{{- end -}}
{{- if not (gt (int $app.appId) 0) -}}
{{- fail (printf "hub.github.apps[%d] (%s): appId is required (numeric, non-zero)" $i $app.owner) -}}
{{- end -}}
{{- if not (gt (int $app.installId) 0) -}}
{{- fail (printf "hub.github.apps[%d] (%s): installId is required (numeric, non-zero)" $i $app.owner) -}}
{{- end -}}
{{/*
  Uniqueness is on (host, owner, appId), matching the Hub. Repeating an
  owner is how several Apps are pooled over one org's REST budget, and the
  same owner name may also exist on two hosts (github.com + GHES).
*/}}
{{- $host := lower (default "github.com" $app.host) -}}
{{- $key := printf "%s/%s/%v" $host (lower $app.owner) $app.appId -}}
{{- if hasKey $seen $key -}}
{{- fail (printf "hub.github.apps: App %v is listed twice for owner %q on host %q. Repeat an owner only to add a *different* App." $app.appId $app.owner $host) -}}
{{- end -}}
{{- $_ := set $seen $key true -}}
{{/*
  Two *different* Apps must not resolve to the same PEM, or the second would
  sign its JWT with the first's key. Keyed on the file and storing the App
  that claimed it, deliberately not scoped to the owner: the default name has
  no host component, so the same owner on github.com and on GHES derives one
  file for two genuinely different Apps -- a config the widened uniqueness
  check above newly admits, and which 3.13.0 used to reject outright.

  Storing the claiming App rather than a bare flag is what keeps the
  legitimate case working: one App installed across several orgs shares a
  key, and re-claiming a file for the same App is fine.
*/}}
{{- $keyFile := $app.privateKeyFile | default (printf "%s.pem" (lower $app.owner)) -}}
{{- $appKey := printf "%s/%v" $host $app.appId -}}
{{- if and (hasKey $seenFiles $keyFile) (ne (get $seenFiles $keyFile) $appKey) -}}
{{- fail (printf "hub.github.apps: %q is claimed by two different Apps. Set privateKeyFile so each App uses its own private key." $keyFile) -}}
{{- end -}}
{{- $_ := set $seenFiles $keyFile $appKey -}}
{{- end -}}
{{- end }}

{{/*
The data key (= mounted filename) of one hub.gitlab.tokens entry inside
hub.gitlab.tokensSecret. tokenFile wins when set; otherwise <group>.token
for a group entry and <host>.token for a host-wide one (host defaulting to
gitlab.com, the Hub's own default). Lowercased, so a group or host typed in
mixed case still meets the key the operator created.

Usage: {{ include "lunar.gitlabTokenFile" $entry }}
*/}}
{{- define "lunar.gitlabTokenFile" -}}
{{- if .tokenFile -}}
{{- .tokenFile -}}
{{- else if .group -}}
{{- printf "%s.token" (lower .group) -}}
{{- else -}}
{{- printf "%s.token" (lower (.host | default "gitlab.com")) -}}
{{- end -}}
{{- end }}

{{/*
Validate the GitLab config (hub.gitlab.tokens + hub.gitlab.tokensSecret).
Called from lunar.forgeAuthCheck when tokens is non-empty.

An entry is either a group entry (group set: that group and its subtree) or
host-wide (group unset: every group on host that no group entry claims — an
instance service account). A group without tokenFile must be top-level,
because it names the data key; with tokenFile it may be a subgroup path.
Two entries on the same scope form a pool the Hub spreads reads across, and
one token file may legitimately back several scopes, so the only shape
rejected here is the exact same (scope, file) listed twice.
*/}}
{{- define "lunar.gitlabTokensCheck" -}}
{{- if not .Values.hub.gitlab.tokensSecret.secretName -}}
{{- fail "hub.gitlab.tokensSecret.secretName is required when hub.gitlab.tokens is set. Create a Kubernetes secret with one token per entry, under a data key named '<lowercase-group>.token' (group entry), '<host>.token' (host-wide entry), or the entry's tokenFile." -}}
{{- end -}}
{{- $seen := dict -}}
{{- range $i, $t := .Values.hub.gitlab.tokens -}}
{{- if and $t.group $t.tokenFile -}}
{{- if not (regexMatch "^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*$" (lower $t.group)) -}}
{{- fail (printf "hub.gitlab.tokens[%d].group %q must be a group path (lowercase letters, digits, '.', '_', '-', with '/' between subgroup segments)" $i $t.group) -}}
{{- end -}}
{{- else if $t.group -}}
{{- if not (regexMatch "^[a-z0-9][a-z0-9._-]*$" (lower $t.group)) -}}
{{- fail (printf "hub.gitlab.tokens[%d].group %q must be a single top-level group path (lowercase letters, digits, '.', '_', '-'; no '/') — it names the token's data key and the Hub's longest-prefix match root. To bind a token to a subgroup, set tokenFile so the data key no longer derives from the group" $i $t.group) -}}
{{- end -}}
{{- end -}}
{{- $file := include "lunar.gitlabTokenFile" $t -}}
{{- if not (regexMatch "^[-._a-zA-Z0-9]+$" $file) -}}
{{- fail (printf "hub.gitlab.tokens[%d]: token file %q is not a valid Secret data key (letters, digits, '-', '_', '.'; no '/')" $i $file) -}}
{{- end -}}
{{- $scope := printf "%s|%s|%s" (lower ($t.host | default "gitlab.com")) (lower ($t.group | default "")) $file -}}
{{- if hasKey $seen $scope -}}
{{- fail (printf "hub.gitlab.tokens[%d] repeats an earlier entry exactly (host %q, group %q, token file %q) — a pool needs a distinct token file per entry" $i ($t.host | default "gitlab.com") ($t.group | default "<host-wide>") $file) -}}
{{- end -}}
{{- $_ := set $seen $scope true -}}
{{- end -}}
{{- end }}

{{/*
Render the HUB_GITLAB_TOKENS JSON env value from hub.gitlab.tokens. Each
entry's token_path is lunar.gitlabTokenFile under the Secret mountPath
/secrets/gitlab, the way githubAppsJSON derives <lowercase-owner>.pem.
group is emitted only when set (a group-less entry is host-wide to the
Hub); host / base_url / webhook_secret are emitted only when set. The
webhook secret normally arrives via the operator-level
HUB_GITLAB_WEBHOOK_SECRET fallback instead (hub-deployment.yaml), so
per-entry webhook_secret is the advanced multi-instance override only.
*/}}
{{- define "lunar.gitlabTokensJSON" -}}
{{- $entries := list -}}
{{- range .Values.hub.gitlab.tokens -}}
{{- $entry := dict
    "token_path" (printf "/secrets/gitlab/%s" (include "lunar.gitlabTokenFile" .))
-}}
{{- if .group -}}{{- $_ := set $entry "group" (lower .group) -}}{{- end -}}
{{- if .host -}}{{- $_ := set $entry "host" .host -}}{{- end -}}
{{- if .baseUrl -}}{{- $_ := set $entry "base_url" .baseUrl -}}{{- end -}}
{{- if .webhookSecret -}}{{- $_ := set $entry "webhook_secret" .webhookSecret -}}{{- end -}}
{{- $entries = append $entries $entry -}}
{{- end -}}
{{- $entries | toJson -}}
{{- end }}

{{/*
Render the HUB_GITHUB_APPS JSON env value from hub.github.apps. Each
entry's private_key_path defaults to <lowercase-owner>.pem under the
Secret mountPath /secrets/github-apps, and can be overridden per entry
with privateKeyFile. Used by hub-deployment.yaml.

privateKeyFile exists so one owner can carry more than one App. GitHub's
REST rate limit is per installation, so a second App on a busy org is a
second budget and the Hub spreads its reads across both -- but two
entries for one owner would otherwise derive the same PEM filename and
so share a key. Unset, entries render exactly as before.

host and base_url are emitted only when set on the entry, so existing
github.com / GHEC entries render byte-for-byte unchanged. Set both on a
GHES entry so the Hub keys its components by (host, owner, name) and
talks to that host's API endpoint.
*/}}
{{- define "lunar.githubAppsJSON" -}}
{{- $entries := list -}}
{{- range .Values.hub.github.apps -}}
{{- $keyFile := .privateKeyFile | default (printf "%s.pem" (lower .owner)) -}}
{{- $entry := dict
    "owner" .owner
    "app_id" (.appId | int64)
    "private_key_path" (printf "/secrets/github-apps/%s" $keyFile)
    "install_id" (.installId | int64)
-}}
{{- if .host -}}{{- $_ := set $entry "host" .host -}}{{- end -}}
{{- if .baseUrl -}}{{- $_ := set $entry "base_url" .baseUrl -}}{{- end -}}
{{- $entries = append $entries $entry -}}
{{- end -}}
{{- $entries | toJson -}}
{{- end }}

{{/*
Render Postgres connection options as libpq keyword/value pairs, "k=v"
joined by spaces. This is what a component wants when it MAKES the
connection itself: the hub's pool, the migrate Job, the operator.

Takes the options value directly. A map is rendered; a string is passed
through verbatim (the pre-3.16.0 shape, removed in 4.0.0).

Helm ranges a map in sorted key order, so a given map always renders the
same string -- the env value is stable across renders rather than
reshuffling on each one.

Usage:
  {{ include "lunar.libpqOptions" .Values.hub.db.connectionOptions | quote }}
*/}}
{{- define "lunar.libpqOptions" -}}
{{- if kindIs "string" . -}}
{{- . -}}
{{- else -}}
{{- $pairs := list -}}
{{- range $k, $v := . -}}
{{- $pairs = append $pairs (printf "%s=%v" $k $v) -}}
{{- end -}}
{{- join " " $pairs -}}
{{- end -}}
{{- end }}

{{/*
Render Postgres connection options as a URL query, "k=v" joined by "&".
This is what a consumer wants when the hub VENDS it a connection string:
the options land after the "?" of a postgres://user:pass@host:port/db URL,
where a space is not a separator. Used for the SQL API and the Grafana
datasource.

Same input contract and key ordering as lunar.libpqOptions.

Usage:
  {{ include "lunar.urlQueryOptions" .Values.hub.db.connectionOptions | quote }}
*/}}
{{- define "lunar.urlQueryOptions" -}}
{{- if kindIs "string" . -}}
{{- . -}}
{{- else -}}
{{- $pairs := list -}}
{{- range $k, $v := . -}}
{{- $pairs = append $pairs (printf "%s=%v" $k $v) -}}
{{- end -}}
{{- join "&" $pairs -}}
{{- end -}}
{{- end }}

{{/*
Fail fast when licence mount configuration is invalid.
*/}}
{{- define "lunar.hubLicenceCheck" -}}
{{- if not .Values.hub.licence.secretName -}}
{{- fail "hub.licence.secretName is required. Create a Kubernetes secret containing the signed hub licence JWT." -}}
{{- end -}}
{{- if not .Values.hub.licence.secretKey -}}
{{- fail "hub.licence.secretKey is required." -}}
{{- end -}}
{{- if not .Values.hub.licence.filePath -}}
{{- fail "hub.licence.filePath is required." -}}
{{- end -}}
{{- end }}

{{/*
Resolved name for the chart-managed Hub auth-token secret.
Honors hub.auth.secretName when set; otherwise derives from the release.
*/}}
{{- define "lunar.hubAuthSecretName" -}}
{{- .Values.hub.auth.secretName | default (printf "%s-auth-token" (include "lunar.fullname" .)) -}}
{{- end }}

{{/*
Resolved name for the chart-managed GitHub webhook secret.
*/}}
{{- define "lunar.hubWebhookSecretName" -}}
{{- .Values.hub.github.webhookSecret.secretName | default (printf "%s-github-webhook" (include "lunar.fullname" .)) -}}
{{- end }}

{{/*
Resolved name for the GitLab webhook-signing secret (chart-generated as
<fullname>-gitlab-webhook when hub.gitlab.webhookSecret.secretName is empty).
*/}}
{{- define "lunar.hubGitlabWebhookSecretName" -}}
{{- .Values.hub.gitlab.webhookSecret.secretName | default (printf "%s-gitlab-webhook" (include "lunar.fullname" .)) -}}
{{- end }}

{{/*
Resolved name for the Grafana auth secret. In chart mode this is the chart-managed
admin secret (generated as <release>-grafana-admin when grafana.auth.secretName is
empty); in external mode it's the operator-supplied secret. Name kept as
"-grafana-admin" for continuity.
*/}}
{{- define "lunar.grafanaAuthSecretName" -}}
{{- .Values.grafana.auth.secretName | default (printf "%s-grafana-admin" (include "lunar.fullname" .)) -}}
{{- end }}

{{/*
Resolved name for the chart-managed read-only Grafana DB-role (grafana_user)
password secret, used by the lunar-dashboards provisioning tool's datasource.
*/}}
{{- define "lunar.grafanaDBSecretName" -}}
{{- .Values.grafana.provisioning.dbPassword.secretName | default (printf "%s-grafana-db" (include "lunar.fullname" .)) -}}
{{- end }}

{{/*
Resolved name for the sqlapi_user password secret — the read-only DB role behind
`lunar sql connection-string`. Honors hub.db.sqlapiPassword.secretName (mode
secret); otherwise derives the chart-managed name (mode generate). Unused in
mode unmanaged, where no env var is rendered at all.
*/}}
{{- define "lunar.sqlapiDBSecretName" -}}
{{- .Values.hub.db.sqlapiPassword.secretName | default (printf "%s-sqlapi-db" (include "lunar.fullname" .)) -}}
{{- end }}

{{/*
Resolved name for the secret Grafana presents to the Hub when signing people in
through it (grafana.sso). Honors grafana.sso.clientSecret.secretName; otherwise
the chart-managed name.
*/}}
{{- define "lunar.grafanaSSOSecretName" -}}
{{- .Values.grafana.sso.clientSecret.secretName | default (printf "%s-grafana-sso" (include "lunar.fullname" .)) -}}
{{- end }}

{{/*
The Hub's side of grafana.sso: the settings that make it Grafana's OAuth
provider. Rendered into the hub Deployment's env when sso is enabled, in every
Grafana mode but off — in external modes the Grafana half is the operator's.
The client id is fixed: it names nothing outside this release, and a value
would only be one more thing to keep equal on both sides.
*/}}
{{- define "lunar.hubSSOEnv" -}}
{{- $sso := .Values.grafana.sso -}}
{{- $grafanaURL := include "lunar.grafanaURL" . | trimSuffix "/" -}}
- name: HUB_UI_OAUTH_ENABLED
  value: "true"
- name: HUB_UI_OAUTH_PUBLIC_URL
  value: {{ $grafanaURL | quote }}
- name: HUB_UI_OAUTH_CLIENT_ID
  value: "lunar-grafana"
- name: HUB_UI_OAUTH_CLIENT_SECRET_PATH
  value: {{ printf "/secrets/grafana-sso/%s" $sso.clientSecret.secretKey | quote }}
{{- $redirects := prepend ($sso.extraRedirectURIs | default list) (printf "%s/login/generic_oauth" $grafanaURL) }}
{{- range $sso.extraRedirectURIs | default list }}
{{- if not (regexMatch "^https?://[^,[:space:]]+$" .) }}
{{- fail (printf "grafana.sso.extraRedirectURIs: %q must be an absolute http(s) URL without commas or spaces" .) }}
{{- end }}
{{- end }}
- name: HUB_UI_OAUTH_REDIRECT_URIS
  value: {{ join "," $redirects | quote }}
{{- with $sso.provider }}
- name: HUB_UI_OAUTH_PROVIDER
  value: {{ . | quote }}
{{- end }}
{{- with $sso.forgeApp.clientId }}
- name: HUB_UI_OAUTH_FORGE_CLIENT_ID
  value: {{ . | quote }}
- name: HUB_UI_OAUTH_FORGE_CLIENT_SECRET_PATH
  value: {{ printf "/secrets/grafana-sso-forge/%s" $sso.forgeApp.secretKey | quote }}
{{- end }}
{{- end }}

{{/*
Grafana's side of grafana.sso: stock generic OAuth pointed at the Hub. The
browser legs (authorize, and the sign-out that ends at the Hub) go through the
public Grafana URL, which the kiosk sidecar routes to the Hub under /oauth; the
server-to-server legs (token, userinfo) go pod to pod. Grafana takes the login,
email, name and role the Hub's userinfo returns, and the role is always Viewer.
The login form is off unless loginForm asks for it: with the Hub deciding who
gets in, a password form on the same page is a second door, one only whoever
holds the admin secret can use — a break-glass for an operator reaching Grafana
by port-forward, where the sign-in cannot complete because it ends on the public
URL. Auto-login still sends everyone to the forge; the form shows only on
/login?disableAutoLogin. Seven days is the Hub's own bound on a sign-in; Grafana
is told the same so its session cannot outlive it.
*/}}
{{- define "lunar.grafanaSSOEnv" -}}
{{- $grafanaURL := include "lunar.grafanaURL" . | trimSuffix "/" -}}
{{- $hub := printf "http://%s-hub:%v" (include "lunar.fullname" .) .Values.hub.service.ports.http -}}
- name: GF_AUTH_GENERIC_OAUTH_ENABLED
  value: "true"
- name: GF_AUTH_GENERIC_OAUTH_NAME
  value: "Lunar"
- name: GF_AUTH_GENERIC_OAUTH_CLIENT_ID
  value: "lunar-grafana"
- name: GF_AUTH_GENERIC_OAUTH_CLIENT_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ include "lunar.grafanaSSOSecretName" . }}
      key: {{ .Values.grafana.sso.clientSecret.secretKey }}
- name: GF_AUTH_GENERIC_OAUTH_SCOPES
  value: "openid profile email"
- name: GF_AUTH_GENERIC_OAUTH_AUTH_URL
  value: {{ printf "%s/oauth/authorize" $grafanaURL | quote }}
- name: GF_AUTH_GENERIC_OAUTH_TOKEN_URL
  value: {{ printf "%s/oauth/token" $hub | quote }}
- name: GF_AUTH_GENERIC_OAUTH_API_URL
  value: {{ printf "%s/oauth/userinfo" $hub | quote }}
- name: GF_AUTH_GENERIC_OAUTH_SIGNOUT_REDIRECT_URL
  value: {{ printf "%s/oauth/signout" $grafanaURL | quote }}
- name: GF_AUTH_GENERIC_OAUTH_USE_PKCE
  value: "true"
- name: GF_AUTH_GENERIC_OAUTH_USE_REFRESH_TOKEN
  value: "true"
- name: GF_AUTH_GENERIC_OAUTH_AUTO_LOGIN
  value: "true"
- name: GF_AUTH_GENERIC_OAUTH_ALLOW_SIGN_UP
  value: "true"
- name: GF_AUTH_GENERIC_OAUTH_LOGIN_ATTRIBUTE_PATH
  value: "login"
- name: GF_AUTH_GENERIC_OAUTH_EMAIL_ATTRIBUTE_PATH
  value: "email"
- name: GF_AUTH_GENERIC_OAUTH_NAME_ATTRIBUTE_PATH
  value: "name"
- name: GF_AUTH_GENERIC_OAUTH_ROLE_ATTRIBUTE_PATH
  value: "role"
- name: GF_AUTH_GENERIC_OAUTH_ROLE_ATTRIBUTE_STRICT
  value: "true"
- name: GF_AUTH_DISABLE_LOGIN_FORM
  value: {{ not .Values.grafana.sso.loginForm | quote }}
- name: GF_AUTH_LOGIN_MAXIMUM_LIFETIME_DURATION
  value: "7d"
{{- end }}

{{/*
Validate grafana.sso:
  - It needs a Grafana (mode != off) with a URL, which the mode checks in
    lunar.validateGrafana already guarantee; and it cannot share a Grafana with
    anonymousViewer, whose whole point is that nobody signs in.
  - A forge application needs both halves: the id alone would mount nothing,
    and the Hub refuses an id without a secret anyway (a dedicated application
    is a confidential one).
  - The Hub cannot sign anyone in without the session key, and a hub pod that
    refuses to boot is a worse place to learn that than here.
  - The env names the chart now owns are reserved in extraEnv: Kubernetes
    permits a duplicate name and the last one wins, and extraEnv renders last.
*/}}
{{- define "lunar.validateGrafanaSSO" -}}
{{- $sso := .Values.grafana.sso -}}
{{- if $sso.enabled -}}
  {{- if eq .Values.grafana.mode "off" -}}
    {{- fail "grafana.sso.enabled needs a Grafana to sign people in to; grafana.mode is \"off\"." -}}
  {{- end -}}
  {{- if .Values.grafana.anonymousViewer -}}
    {{- fail "grafana.sso and grafana.anonymousViewer cannot both be set: one signs every visitor in through the Hub, the other lets everyone in without signing in. Pick one." -}}
  {{- end -}}
  {{- if and $sso.forgeApp.clientId (not $sso.forgeApp.secretName) -}}
    {{- fail "grafana.sso.forgeApp.secretName is required with grafana.sso.forgeApp.clientId: an application of the UI's own is a confidential one, and the Hub presents its secret to the Git platform. Create a secret holding the application secret and name it here." -}}
  {{- end -}}
  {{- if and $sso.forgeApp.secretName (not $sso.forgeApp.clientId) -}}
    {{- fail "grafana.sso.forgeApp.clientId is required with grafana.sso.forgeApp.secretName: the application the secret belongs to." -}}
  {{- end -}}
  {{- $hasSessionKey := false -}}
  {{- range .Values.hub.extraEnv -}}
    {{- if eq .name "HUB_AUTH_SESSION_KEY_PATH" -}}{{- $hasSessionKey = true -}}{{- end -}}
    {{- if hasPrefix "HUB_UI_OAUTH_" .name -}}
      {{- fail (printf "%s is set in hub.extraEnv, but grafana.sso renders it. Drop it from hub.extraEnv and use grafana.sso.* instead." .name) -}}
    {{- end -}}
  {{- end -}}
  {{- if not $hasSessionKey -}}
    {{- fail "grafana.sso.enabled needs HUB_AUTH_SESSION_KEY_PATH in hub.extraEnv: the Hub seals its sign-ins under keys derived from it (the same key `lunar login` sessions use). Mount the key file via hub.volumes/hub.volumeMounts and point HUB_AUTH_SESSION_KEY_PATH at it — see the README, \"Signing in to Grafana through the Hub\"." -}}
  {{- end -}}
  {{- range .Values.grafana.extraEnv -}}
    {{- if or (hasPrefix "GF_AUTH_GENERIC_OAUTH_" .name) (eq .name "GF_AUTH_DISABLE_LOGIN_FORM") (eq .name "GF_AUTH_LOGIN_MAXIMUM_LIFETIME_DURATION") -}}
      {{- fail (printf "%s is set in grafana.extraEnv, but grafana.sso renders it. Drop it from grafana.extraEnv." .name) -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- end }}

{{/*
lunar-dashboards provisioning image ref (repository:tag). The tag defaults to the
hub image tag so dashboards match the running Hub's schema. Shared by the
provisioning Job and the reconverge sidecar.
*/}}
{{- define "lunar.provisioningImage" -}}
{{- printf "%s:%s" .Values.grafana.provisioning.image.repository (.Values.grafana.provisioning.image.tag | default .Values.hub.image.tag) -}}
{{- end }}

{{/*
Shell snippet: block until the Hub's gRPC answers (reflection `list`). deploy.sh
makes a single Hub gRPC call with no internal retry, so both the provisioning Job's
init container and the reconverge sidecar wait for the Hub before invoking it.
*/}}
{{- define "lunar.waitForHub" -}}
until grpcurl -plaintext -connect-timeout 5 -H "Authorization: Bearer $LUNAR_HUB_TOKEN" "$LUNAR_HUB_HOST:$LUNAR_HUB_GRPC_PORT" list >/dev/null 2>&1; do
  echo "waiting for hub..."; sleep 2;
done
{{- end }}

{{/*
Shell snippet: block until Grafana's API answers at $GRAFANA_URL. Shared by the
provisioning Job's init container (chart pod) and the reconverge sidecar.
*/}}
{{- define "lunar.waitForGrafana" -}}
until curl -fsS "$GRAFANA_URL/api/health" >/dev/null 2>&1; do
  echo "waiting for grafana..."; sleep 2;
done
{{- end }}

{{/*
grafana.resourceSuffix, validated. Namespaces the Grafana objects a release owns
so several Hubs can share one Grafana. Validated here — once, wherever it is
consumed — so a typo fails at template time rather than after the deploy tool has
already started writing to a live Grafana. Mirrors the checks in deploy.sh and
in the Hub's config.
*/}}
{{- define "lunar.grafanaResourceSuffix" -}}
{{- $suffix := .Values.grafana.resourceSuffix | default "" -}}
{{- if $suffix -}}
{{- if not (regexMatch "^[A-Za-z0-9_-]+$" $suffix) -}}
{{- fail (printf "grafana.resourceSuffix may only contain letters, digits, '-' and '_' (got %q)" $suffix) -}}
{{- end -}}
{{- if gt (len $suffix) 24 -}}
{{- fail (printf "grafana.resourceSuffix is %d characters; max is 24 (Grafana caps UIDs at 40)" (len $suffix)) -}}
{{- end -}}
{{- end -}}
{{- $suffix -}}
{{- end }}

{{/*
LUNAR_HUB_* env for the lunar-dashboards provisioning tool (the provisioning hook
Job and the reconverge sidecar). deploy.sh uses it to resolve the Grafana endpoint
+ a read-only DB connection from the Hub over gRPC. Only LUNAR_HUB_TOKEN is sensitive.
GRAFANA_RESOURCE_SUFFIX rides along so both callers namespace identically.
*/}}
{{- define "lunar.grafanaProvisionHubEnv" -}}
- name: LUNAR_HUB_HOST
  value: {{ include "lunar.hubHost" . | quote }}
- name: LUNAR_HUB_GRPC_PORT
  value: {{ .Values.hub.service.ports.server | quote }}
- name: LUNAR_HUB_HTTP_PORT
  value: {{ .Values.hub.service.ports.http | quote }}
- name: LUNAR_HUB_INSECURE
  value: "true"
- name: LUNAR_HUB_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ include "lunar.hubAuthSecretName" . }}
      key: {{ .Values.hub.auth.secretKey }}
{{- /* Trailing, not leading: a leading `with` emits a newline when the suffix
       is unset, which the callers' `nindent` then pads into a stray blank line. */}}
{{- with include "lunar.grafanaResourceSuffix" . }}
- name: GRAFANA_RESOURCE_SUFFIX
  value: {{ . | quote }}
{{- end }}
{{- end }}

{{/*
SKIP_PLUGINS env for the lunar-dashboards provisioning tool. Emitted on the
containers that actually run deploy.sh — the provisioning Job's `provision`
container and the reconverge sidecar — not the init containers, which only wait
on dependencies.

Callers guard the include on the value rather than this rendering "false", so an
install that never sets it renders exactly as it did before this value existed.
Emitting the default would add an env var to the Grafana pod template, and a
changed pod template rolls the pod — an upgrade would restart Grafana over a
setting nobody chose. deploy.sh defaults SKIP_PLUGINS to false itself, so the
absent case already means the same thing.
*/}}
{{- define "lunar.grafanaProvisionSkipPlugins" -}}
- name: SKIP_PLUGINS
  value: "true"
{{- end }}

{{/*
In-cluster DNS name for the Hub service, in `<svc>.<ns>.svc.<clusterDomain>`
form so it resolves from any namespace (the operator's scriptNamespace, in
particular). Callers that need to honor a per-component override should do
`default (include "lunar.hubHost" .) .Values.<component>.hubHost`.
*/}}
{{- define "lunar.hubHost" -}}
{{- printf "%s-hub.%s.svc.%s" (include "lunar.fullname" .) .Release.Namespace .Values.clusterDomain -}}
{{- end }}

{{/*
In-cluster FQDN of the git cache, which resolves from the script namespace too.
*/}}
{{- define "lunar.gitCacheHost" -}}
{{- printf "%s-git-cache.%s.svc.%s" (include "lunar.fullname" .) .Release.Namespace .Values.clusterDomain -}}
{{- end }}

{{/* Minimum, maximum and cache environment suffix. First pack runs only in init. */}}
{{- define "lunar.gitCacheLimits" -}}
retryFirstSeconds: [1, 300, "RETRY_FIRST"]
retryMaxSeconds: [1, 3600, "RETRY_MAX"]
retryTooBigSeconds: [300, 604800, "RETRY_TOO_BIG"]
retryLongMaxSeconds: [300, 604800, "RETRY_LONG_MAX"]
keepWaitingSeconds: [60, 3600, "KEEP_WAITING"]
accessReuseSeconds: [2, 900, "ACCESS_REUSE"]
accessCheckSeconds: [1, 300, "ACCESS_CHECK_TIMEOUT"]
upstreamSlots: [1, 256, "UPSTREAM_SLOTS"]
servingSlots: [32, 256, "SERVING_SLOTS"]
shallowSeconds: [60, 600, "SHALLOW_TIMEOUT"]
fullSeconds: [60, 900, "FULL_TIMEOUT"]
firstPackSeconds: [16, 600, ""]
{{- end -}}

{{/* One set of deadlines for the Hub, Operator and init. */}}
{{- define "lunar.gitCacheTimeouts" -}}
{{- $cache := .Values.gitCache | default dict -}}
{{- if and $cache.enabled (kindIs "map" $cache.tuning) -}}
{{- $t := $cache.tuning -}}
{{- printf "%ds,%ds,%ds" (int $t.shallowSeconds) (int $t.fullSeconds) (int $t.firstPackSeconds) -}}
{{- end -}}
{{- end -}}

{{/* The downward API rounds the memory limit up to whole bytes. */}}
{{- define "lunar.validateGitCacheMemory" -}}
{{- $scale := dict "n" 1e-9 "u" 1e-6 "m" 1e-3 "k" 1e3 "M" 1e6 "G" 1e9 "T" 1e12 "P" 1e15 "E" 1e18
                   "Ki" 1024 "Mi" 1048576 "Gi" 1073741824 "Ti" 1099511627776 "Pi" 1125899906842624 "Ei" 1152921504606846976 -}}
{{- $suffix := regexFind "[A-Za-z]+$" . -}}
{{- $number := trimSuffix $suffix . -}}
{{- if or (not (regexMatch "^[+]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]+|[numkMGTPE]|[KMGTPE]i)?$" .)) (lt (ceil (mulf (float64 $number) (get $scale $suffix | default 1))) 33554432.0) -}}
{{- fail (printf "gitCache.resources.limits.memory must be a Kubernetes quantity of at least 32Mi (got %q)" .) -}}
{{- end -}}
{{- end -}}

{{/* Empty destinations or ports in a NetworkPolicy match everything. */}}
{{- define "lunar.validateGitCacheNetworkPolicy" -}}
{{- if or (not (kindIs "map" .)) (not (kindIs "bool" .enabled)) -}}
{{- fail "gitCache.networkPolicy.enabled must be true or false, without quotes" -}}
{{- end -}}
{{- if or (not (kindIs "map" .egress)) (not (kindIs "bool" .egress.enabled)) -}}
{{- fail "gitCache.networkPolicy.egress.enabled must be true or false, without quotes" -}}
{{- end -}}
{{- if and .egress.enabled (not .enabled) -}}
{{- fail "gitCache.networkPolicy.egress.enabled needs gitCache.networkPolicy.enabled" -}}
{{- end -}}
{{- if not (kindIs "slice" .metricsFrom) -}}
{{- fail "gitCache.networkPolicy.metricsFrom must be a list of NetworkPolicy peers" -}}
{{- end -}}
{{- range $field := list "dns" "to" "ports" -}}
{{- $items := index $.egress $field -}}
{{- if or (not (kindIs "slice" $items)) (not $items) -}}
{{- fail (printf "gitCache.networkPolicy.egress.%s must be a non-empty list" $field) -}}
{{- end -}}
{{- end -}}
{{- range .egress.ports -}}
{{- if or (not (regexMatch "^[1-9][0-9]{0,4}$" (toJson .))) (gt (int .) 65535) -}}
{{- fail "gitCache.networkPolicy.egress.ports must contain whole numbers from 1 to 65535" -}}
{{- end -}}
{{- end -}}
{{- range concat .metricsFrom .egress.dns .egress.to -}}
{{- with .ipBlock -}}
{{- include "lunar.validateGitCacheIPBlock" . -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/*
Fail fast when gitCache is misconfigured.
*/}}
{{- define "lunar.validateGitCache" -}}
{{- $cache := .Values.gitCache | default dict -}}
{{- $keys := list "enabled" "routeClones" "networkPolicy" "waitSeconds" "upstreamStallSeconds" "coldDownloadsPerHost"
                 "tuning" "allowedHosts" "expireCommits" "storage" "image" "resources" "nodeSelector" "tolerations" "priorityClassName" -}}
{{- range $key, $_ := $cache -}}
{{- if not (has $key $keys) -}}{{ fail (printf "unknown gitCache.%s" $key) }}{{- end -}}
{{- end -}}
{{- $limits := include "lunar.gitCacheLimits" . | fromYaml -}}
{{- if kindIs "map" $cache.tuning -}}
{{- range $key, $_ := $cache.tuning -}}
{{- if not (hasKey $limits $key) -}}{{ fail (printf "unknown gitCache.tuning.%s" $key) }}{{- end -}}
{{- end -}}
{{- end -}}
{{- range $switch := list "enabled" "routeClones" -}}
{{- $value := index $cache $switch -}}
{{- if and $cache (not (kindIs "bool" $value)) -}}
{{- fail (printf "gitCache.%s must be true or false, without quotes (got %q)" $switch (toString $value)) -}}
{{- end -}}
{{- end -}}
{{- range .Values.hub.extraEnv -}}
{{- if has .name (list "HUB_GIT_CACHE_TIMEOUTS" "HUB_HUB_GIT_CACHE_TIMEOUTS") -}}
{{- fail (printf "hub.extraEnv cannot set %s. Use gitCache.tuning" .name) -}}
{{- end -}}
{{- end -}}
{{- range .Values.operator.extraEnv -}}
{{- if has .name (list "OPERATOR_GIT_CACHE_URL" "OPERATOR_GIT_CACHE_TIMEOUTS" "OPERATOR_GIT_CACHE_WAIT_TIMEOUT") -}}
{{- fail (printf "operator.extraEnv cannot set %s. Use gitCache.routeClones, gitCache.tuning and gitCache.waitSeconds" .name) -}}
{{- end -}}
{{- end -}}
{{- if and $cache.routeClones (not $cache.enabled) -}}
{{- fail "gitCache.routeClones needs gitCache.enabled: there is no cache to send clones to." -}}
{{- end -}}
{{- $tag := get ($cache.image | default dict) "tag" -}}
{{- if not (typeIs "string" $tag) -}}
{{- fail "gitCache.image.tag must be a string. Quote the tag in YAML or use --set-string." -}}
{{- end -}}
{{- if and $cache.enabled (not (trim $tag)) -}}
{{- fail "gitCache.image.tag is required when gitCache.enabled is set. The cache has its own versions, so it does not follow the Lunar image tags." -}}
{{- end -}}
{{- if and $tag (not (regexMatch "^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}(@sha256:[a-f0-9]{64})?$" $tag)) -}}
{{- fail "gitCache.image.tag must be an image tag without whitespace, optionally followed by @sha256: and 64 lowercase hexadecimal digits" -}}
{{- end -}}
{{- if $cache.enabled -}}
{{- if gt (len (printf "%s-git-cache" (include "lunar.fullname" .))) 63 -}}
{{- fail "The Git cache Service name exceeds 63 characters. Please shorten the release name or set fullnameOverride to at most 53 characters." -}}
{{- end -}}
{{- if or (not $cache.storage) (not $cache.storage.size) (not (trim (toString $cache.storage.size))) -}}
{{- fail "gitCache.storage.size is required when gitCache.enabled is set" -}}
{{- end -}}
{{- $memory := dig "limits" "memory" "" ($cache.resources | default dict) -}}
{{- if not $memory -}}
{{- fail "gitCache.resources.limits.memory is required when gitCache.enabled is set. Use at least 2Gi in operation." -}}
{{- end -}}
{{- include "lunar.validateGitCacheMemory" (toString $memory) -}}
{{- $labelPattern := "^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$" -}}
{{- if $cache.routeClones -}}
{{- if or (not (kindIs "string" .Values.clusterDomain)) (gt (len (include "lunar.gitCacheHost" .)) 253) -}}
{{- fail "clusterDomain must be a DNS name that keeps the Git cache hostname within 253 bytes" -}}
{{- end -}}
{{- range $label := splitList "." .Values.clusterDomain -}}
{{- if not (regexMatch $labelPattern $label) -}}
{{- fail "clusterDomain must be a DNS name without a scheme, path or port when gitCache.routeClones is enabled" -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- if or (not $cache.allowedHosts) (not (kindIs "slice" $cache.allowedHosts)) -}}
{{- fail "gitCache.allowedHosts is required when gitCache.enabled is set: a list of the Git servers the cache may contact, such as github.com." -}}
{{- end -}}
{{- range $cache.allowedHosts -}}
{{- $parts := splitList ":" . -}}
{{- $host := first $parts -}}
{{- if gt (len $host) 253 -}}
{{- fail (printf "gitCache.allowedHosts: %q exceeds 253 bytes without the port" $host) -}}
{{- end -}}
{{- range $label := splitList "." $host -}}
{{- if not (regexMatch $labelPattern $label) -}}
{{- fail (printf "gitCache.allowedHosts: %q must be a hostname with labels of 1 to 63 letters, digits or hyphens, without leading or trailing hyphens" $host) -}}
{{- end -}}
{{- end -}}
{{- if gt (len $parts) 1 -}}
{{- $port := last $parts -}}
{{- if or (gt (len $parts) 2) (not (regexMatch "^[1-9][0-9]{0,4}$" $port)) (gt (atoi $port) 65535) -}}
{{- fail (printf "gitCache.allowedHosts: %q must have a port from 1 to 65535 without leading zeros" (toString .)) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- $level := get .Values.logging "level" | toString | lower -}}
{{- if not (has $level (list "" "trace" "debug" "info" "warn" "error")) -}}
{{- fail "logging.level must be trace, debug, info, warn or error when gitCache.enabled is set." -}}
{{- end -}}
{{- if not (regexMatch "^([1-9]|[1-3][0-9]|4[0-5])$" (toString $cache.waitSeconds)) -}}
{{- fail (printf "gitCache.waitSeconds must be a whole number from 1 to 45 (got %q)" (toString $cache.waitSeconds)) -}}
{{- end -}}
{{- $stall := toString $cache.upstreamStallSeconds -}}
{{- if or (not (regexMatch "^[1-9][0-9]{1,2}$" $stall)) (lt (atoi $stall) 30) (gt (atoi $stall) 300) -}}
{{- fail (printf "gitCache.upstreamStallSeconds must be a whole number from 30 to 300 (got %q)" $stall) -}}
{{- end -}}
{{- $t := $cache.tuning -}}
{{- if not (kindIs "map" $t) -}}
{{- fail "gitCache.tuning must be a map" -}}
{{- end -}}
{{- range $key, $bounds := $limits -}}
{{- $v := index $t $key | toString -}}
{{- $min := int (index $bounds 0) -}}
{{- $max := int (index $bounds 1) -}}
{{- if or (not (regexMatch "^[1-9][0-9]{0,5}$" $v)) (lt (atoi $v) $min) (gt (atoi $v) $max) -}}
{{- fail (printf "gitCache.tuning.%s must be a whole number from %d to %d" $key $min $max) -}}
{{- end -}}
{{- end -}}
{{- if gt (int $t.retryFirstSeconds) (int $t.retryMaxSeconds) -}}
{{- fail "gitCache.tuning.retryFirstSeconds must not exceed retryMaxSeconds" -}}
{{- end -}}
{{- if gt (int $t.retryMaxSeconds) (int $t.retryTooBigSeconds) -}}
{{- fail "gitCache.tuning.retryMaxSeconds must not exceed retryTooBigSeconds" -}}
{{- end -}}
{{- if gt (int $t.retryTooBigSeconds) (int $t.retryLongMaxSeconds) -}}
{{- fail "gitCache.tuning.retryTooBigSeconds must not exceed retryLongMaxSeconds" -}}
{{- end -}}
{{- $waitingLimit := mul 10 $t.retryMaxSeconds -}}
{{- if gt (int64 $t.keepWaitingSeconds) $waitingLimit -}}
{{- fail (printf "gitCache.tuning.keepWaitingSeconds=%ds exceeds 10 times retryMaxSeconds=%ds (limit %ds)" (int $t.keepWaitingSeconds) (int $t.retryMaxSeconds) $waitingLimit) -}}
{{- end -}}
{{- if gt (mul 2 $t.accessCheckSeconds) (int64 $t.accessReuseSeconds) -}}
{{- fail "gitCache.tuning.accessCheckSeconds must not exceed half of accessReuseSeconds" -}}
{{- end -}}
{{- if gt (int $t.accessCheckSeconds) (int $stall) -}}
{{- fail "gitCache.tuning.accessCheckSeconds must not exceed gitCache.upstreamStallSeconds" -}}
{{- end -}}
{{- if lt (int64 $t.firstPackSeconds) (add $cache.waitSeconds 15) -}}
{{- fail "gitCache.tuning.firstPackSeconds must be at least gitCache.waitSeconds + 15" -}}
{{- end -}}
{{- range $attempt := list "shallowSeconds" "fullSeconds" -}}
{{- if gt (int $t.firstPackSeconds) (int (index $t $attempt)) -}}
{{- fail (printf "gitCache.tuning.firstPackSeconds must not exceed %s" $attempt) -}}
{{- end -}}
{{- end -}}
{{- if hasKey $cache.storage "className" -}}
{{- $class := $cache.storage.className -}}
{{- if or (not (typeIs "string" $class)) (gt (len $class) 253) (and $class (not (regexMatch "^[a-z0-9]([-a-z0-9]*[a-z0-9])?([.][a-z0-9]([-a-z0-9]*[a-z0-9])?)*$" $class))) -}}
{{- fail "gitCache.storage.className must be a valid StorageClass name or empty" -}}
{{- end -}}
{{- end -}}
{{- /* JSON keeps whole numbers in decimal even when Helm reads them as floats. */ -}}
{{- $cold := $cache.coldDownloadsPerHost | toJson | trimAll "\"" -}}
{{- if or (not (regexMatch "^[1-9][0-9]*$" $cold)) (le (int64 $cold) 0) -}}
{{- fail (printf "gitCache.coldDownloadsPerHost must be a positive whole number (got %q)" $cold) -}}
{{- end -}}
{{- if and (not (kindIs "string" $cache.coldDownloadsPerHost)) (ge (int64 $cold) (int64 9007199254740992)) -}}
{{- fail "quote gitCache.coldDownloadsPerHost above 9007199254740991 to avoid rounding" -}}
{{- end -}}
{{- $expire := $cache.expireCommits | default dict -}}
{{- if not (kindIs "bool" $expire.enabled) -}}
{{- fail (printf "gitCache.expireCommits.enabled must be true or false, without quotes (got %q)" (toString $expire.enabled)) -}}
{{- end -}}
{{- if and $expire.enabled (not (regexMatch "^[1-9][0-9]{0,3}$" (toString $expire.afterDays))) -}}
{{- fail (printf "gitCache.expireCommits.afterDays must be a whole number from 1 to 9999 (got %q). To disable age-based expiry, set gitCache.expireCommits.enabled to false." (toString $expire.afterDays)) -}}
{{- end -}}
{{- end -}}
{{- end }}

{{/*
Reject chart 1.x ingress shape early with a migration message. Anyone
upgrading from 1.x with their old values intact would otherwise get a
cryptic render error or, worse, silently end up with no ingress at all.
*/}}
{{- define "lunar.rejectLegacyIngressShape" -}}
{{- $h := .Values.hub -}}
{{- if hasKey $h "publicBaseURL" -}}
{{- fail "hub.publicBaseURL was renamed to hub.webhookURL in chart 2.0.0 (and is now optional — defaults to https://<hub.ingress.webhooks.host>). See README \"Migrating from chart 1.x\"." -}}
{{- end -}}
{{- if hasKey $h "grafanaURLBase" -}}
{{- fail "hub.grafanaURLBase was renamed (grafana.externalURL in chart 2.0.0, now grafana.url in 3.0.0 — the value is a Grafana property; the hub consumes it, doesn't own it). See README \"Migrating from chart 1.x\"." -}}
{{- end -}}
{{- if or (hasKey $h.ingress "host") (hasKey $h.ingress "grpcAnnotations") (hasKey $h.ingress "httpAnnotations") -}}
{{- fail "hub.ingress shape changed in chart 2.0.0. Move 'host' under api.host AND webhooks.host. Move 'grpcAnnotations'/'httpAnnotations' under api.grpcAnnotations/api.httpAnnotations. See README \"Migrating from chart 1.x\"." -}}
{{- end -}}
{{- if hasKey $h.ingress.api "annotations" -}}
{{- fail "hub.ingress.api.annotations is not a chart value. Per-Ingress annotations go in hub.ingress.api.grpcAnnotations and hub.ingress.api.httpAnnotations (the chart collapsed the middle layer to keep the merge contract simple). Annotations shared with the webhooks Ingress go in hub.ingress.annotations." -}}
{{- end -}}
{{- end }}

{{/*
Effective external URL where GitHub posts webhooks. hub.webhookURL when
set; otherwise derived from hub.ingress.webhooks.host ONLY when chart-
managed ingress is enabled (the chart only derives a URL when it
actually routes traffic at that host). Empty otherwise — BYO-ingress
installs must set hub.webhookURL explicitly.

Consumed by hub-deployment.yaml as HUB_PUBLIC_BASE_URL.
*/}}
{{- define "lunar.webhookURL" -}}
{{- $hub := .Values.hub -}}
{{- if $hub.webhookURL -}}
{{- $hub.webhookURL -}}
{{- else if and $hub.ingress.enabled $hub.ingress.webhooks.host -}}
{{- printf "https://%s" $hub.ingress.webhooks.host -}}
{{- end -}}
{{- end }}

{{/*
Effective base URL for Grafana. Resolution chain (highest priority first):

  1. grafana.url                              explicit override
  2. https://<grafana.ingress.hosts[0].host>  chart-managed Grafana ingress

Empty otherwise — the chart only derives a URL when it actually controls
the routing. Deliberately does NOT guess based on hub.ingress.api.host
(chart doesn't route Grafana traffic there) or hub.webhookURL (wrong
trust boundary). Installs that expose Grafana via external routing
MUST set grafana.url explicitly, especially when Grafana fronts
OIDC (otherwise redirect_uri is wrong or empty).

Consumed by hub-deployment.yaml as HUB_GRAFANA_URL_BASE and by
grafana-deployment.yaml as GF_SERVER_ROOT_URL.
*/}}
{{- define "lunar.grafanaURL" -}}
{{- $grafana := .Values.grafana -}}
{{- $grafanaIng := $grafana.ingress -}}
{{- $grafanaHost := "" -}}
{{- if and $grafanaIng.enabled $grafanaIng.hosts -}}
{{- $grafanaHost = (index $grafanaIng.hosts 0).host -}}
{{- end -}}
{{- if $grafana.url -}}{{ $grafana.url }}
{{- else if $grafanaHost -}}{{ printf "https://%s" $grafanaHost }}
{{- end -}}
{{- end }}

{{/*
"true" when Grafana is operated outside the chart, for either external mode.
The two differ only in who provisions the dashboards, so every check about the
Grafana itself — its URL, its credentials, how the Hub authenticates to it —
must accept both, and goes through here so external-manual can't drift from
external.
*/}}
{{- define "lunar.grafanaIsExternal" -}}
{{- if has .Values.grafana.mode (list "external" "external-manual") -}}true{{- end -}}
{{- end }}

{{/*
Validate the Grafana configuration:
  - Reject the pre-3.0.0 keys replaced in the mode/url/auth rework
    (grafana.enabled, grafana.provisioning.enabled, grafana.externalURL,
    grafana.admin). A stale value would otherwise be silently ignored, so fail
    fast with migration guidance.
  - grafana.mode must be one of chart | external | external-manual | off.
  - chart mode needs a resolvable Grafana URL (grafana.url or chart-managed
    ingress) for GF_SERVER_ROOT_URL, and auth.tokenKey must be unset (the bundled
    pod uses basic admin auth).
  - external mode needs grafana.url and grafana.auth.secretName (the chart can't
    generate credentials for a Grafana it doesn't own).
  - anonymousViewer is chart-mode only — it renders a server setting onto the
    bundled pod, so elsewhere it would be a silent no-op.
  - external-manual takes the same Grafana checks as external (via
    lunar.grafanaIsExternal); it differs only in rendering no provisioning Job.
*/}}
{{- define "lunar.validateGrafana" -}}
{{- if hasKey .Values.grafana "enabled" -}}
{{- fail "grafana.enabled was replaced by grafana.mode in chart 3.0.0. Set grafana.mode to one of:\n  - chart     (bundled Grafana pod + dashboards; was grafana.enabled=true)\n  - external  (bring-your-own Grafana + dashboards; was grafana.enabled=false + provisioning)\n  - off       (no Grafana, no dashboards)" -}}
{{- end -}}
{{- if hasKey .Values.grafana.provisioning "enabled" -}}
{{- fail "grafana.provisioning.enabled was removed in chart 3.0.0 — dashboard provisioning is now implied by grafana.mode (chart and external provision; off does not). Drop grafana.provisioning.enabled and set grafana.mode." -}}
{{- end -}}
{{- if hasKey .Values.grafana "externalURL" -}}
{{- fail "grafana.externalURL was renamed to grafana.url in chart 3.0.0 (it now applies to both chart and external modes). Rename grafana.externalURL -> grafana.url." -}}
{{- end -}}
{{- if hasKey .Values.grafana "admin" -}}
{{- fail "grafana.admin was renamed to grafana.auth in chart 3.0.0 (same secretName/userKey/passwordKey, plus an optional tokenKey for external Grafana). Rename grafana.admin -> grafana.auth." -}}
{{- end -}}
{{- $mode := .Values.grafana.mode -}}
{{- $contentOwner := .Values.grafana.provisioning.contentOwner -}}
{{- if not (has $contentOwner (list "pod" "release")) -}}
{{- fail "grafana.provisioning.contentOwner must be pod | release" -}}
{{- end -}}
{{- if and (eq $contentOwner "release") (or (ne $mode "chart") (not .Values.grafana.db.host)) -}}
{{- fail "grafana.provisioning.contentOwner=release requires grafana.mode=chart and grafana.db.host (a durable Postgres backend); keep pod ownership for SQLite and external Grafana" -}}
{{- end -}}
{{- if not (has $mode (list "chart" "external" "external-manual" "off")) -}}
{{- fail (printf "grafana.mode must be one of chart | external | external-manual | off (got %q). external-manual is external with the dashboard provisioning left to you — see the chart README." $mode) -}}
{{- end -}}
{{- if and .Values.grafana.anonymousViewer (ne $mode "chart") -}}
{{- fail (printf "grafana.anonymousViewer is only valid in grafana.mode=chart (got %q) — it renders [auth.anonymous] onto the Grafana pod the chart owns, and a Grafana reads that setting at boot. Configure anonymous access on your own Grafana instead, or switch to grafana.mode=chart." $mode) -}}
{{- end -}}
{{- if eq $mode "chart" -}}
  {{- if .Values.grafana.auth.tokenKey -}}
    {{- fail "grafana.auth.tokenKey is only valid in grafana.mode=external — the bundled Grafana pod uses basic admin auth. Unset auth.tokenKey, or switch to grafana.mode=external." -}}
  {{- end -}}
  {{- $url := include "lunar.grafanaURL" . -}}
  {{- if not $url -}}
    {{- fail "grafana.url is required when grafana.mode is \"chart\" and the chart doesn't manage Grafana's ingress (the chart doesn't derive Grafana URLs it doesn't route to — see README \"Migrating from chart 1.x\" for the Caddy / content-routing case). Pick one:\n  - grafana.url = \"<your Grafana URL>\"       (BYO ingress / Caddy / external routing)\n  - grafana.ingress.enabled = true          (chart-managed Grafana ingress)\n  - grafana.mode = \"external\" or \"off\"" -}}
  {{- end -}}
  {{- if and (gt (int .Values.grafana.replicaCount) 1) (not .Values.grafana.db.host) -}}
    {{- fail "grafana.db.host is required when grafana.replicaCount > 1 — Grafana's default per-pod SQLite backend can't be shared across replicas (sessions/orgs would silently split per-pod). Point grafana.db at a Postgres instance, or set grafana.replicaCount to 1." -}}
  {{- end -}}
{{- else if include "lunar.grafanaIsExternal" . -}}
  {{- if not .Values.grafana.url -}}
    {{- fail (printf "grafana.url is required when grafana.mode is %q — it's the base URL of your Grafana that the Hub vends to the provisioning tool (and uses for [More Details] links)." $mode) -}}
  {{- end -}}
  {{- if not .Values.grafana.auth.secretName -}}
    {{- fail (printf "grafana.auth.secretName is required when grafana.mode is %q — the chart can't generate credentials for a Grafana it doesn't own. Provide a secret with basic creds (auth.userKey + auth.passwordKey) or a service-account token (set auth.tokenKey to the token's key)." $mode) -}}
  {{- end -}}
{{- end -}}
{{- end }}

{{/*
Validate hub.db.sqlapiPassword, and reserve HUB_SQLAPI_PASSWORD in hub.extraEnv.

extraEnv was the ONLY way to supply the SQL API credential before chart 3.19.0,
so a values file still carrying it there is the old shape rather than a mistake —
the message names its replacement instead of just rejecting it.

Failing beats quietly preferring one source. Kubernetes permits a duplicate env
name and the last one wins, and extraEnv renders last in both the Deployment and
the migrate Job, so an unhandled collision would keep working by ordering alone —
until someone reordered the template and rotated a live credential by accident.
Same reasoning as the reserved-name check over grafana.volumes.
*/}}
{{- define "lunar.validateSQLAPIPassword" -}}
{{- $mode := .Values.hub.db.sqlapiPassword.mode -}}
{{- if not (has $mode (list "generate" "secret" "unmanaged")) -}}
{{- fail (printf "hub.db.sqlapiPassword.mode must be one of generate | secret | unmanaged (got %q).\n  - generate   the chart creates and keeps a random password (default)\n  - secret     read it from a Secret you manage (secretName + passwordKey)\n  - unmanaged  set nothing; you pre-created sqlapi_user and own its credential" $mode) -}}
{{- end -}}
{{- if and (eq $mode "secret") (not .Values.hub.db.sqlapiPassword.secretName) -}}
{{- fail "hub.db.sqlapiPassword.secretName is required when mode is \"secret\". Create a Kubernetes secret holding the sqlapi_user password, or use mode=generate to let the chart manage it." -}}
{{- end -}}
{{- range .Values.hub.extraEnv -}}
{{- if eq .name "HUB_SQLAPI_PASSWORD" -}}
{{- fail "HUB_SQLAPI_PASSWORD is set in hub.extraEnv, but the chart owns it as of 3.19.0. Move it to:\n\n  hub:\n    db:\n      sqlapiPassword:\n        mode: secret\n        secretName: <the secret you already reference>\n        passwordKey: <its key>\n\nPointing secretName at the SAME secret keeps the existing password, so nothing rotates and existing connection strings keep working. Use mode=unmanaged instead if you pre-created the sqlapi_user role and manage its credential outside Lunar." -}}
{{- end -}}
{{- end -}}
{{- end }}

{{/*
Validate grafana.provisioning.dbPassword. Unlike sqlapiPassword, unmanaged still
needs a secretName: the Hub vends grafana_user's password to the provisioning
tool's datasource, so it has to know the credential the operator set.
*/}}
{{- define "lunar.validateGrafanaDBPassword" -}}
{{- range .Values.hub.extraEnv -}}
{{- if eq .name "HUB_GRAFANA_DB_PASSWORD" -}}
{{- fail "HUB_GRAFANA_DB_PASSWORD is set in hub.extraEnv, but the chart owns it. Move it to grafana.provisioning.dbPassword: set mode=secret, secretName and passwordKey to reference the SAME Secret and preserve the existing password. Use mode=unmanaged with that Secret if you pre-created grafana_user and manage its password outside Lunar; only the Hub receives the password in that mode." -}}
{{- end -}}
{{- end -}}
{{- if ne .Values.grafana.mode "off" -}}
{{- $mode := .Values.grafana.provisioning.dbPassword.mode -}}
{{- if not (has $mode (list "generate" "secret" "unmanaged")) -}}
{{- fail (printf "grafana.provisioning.dbPassword.mode must be one of generate | secret | unmanaged (got %q).\n  - generate   the chart creates and keeps a random password (default)\n  - secret     read it from a Secret you manage (secretName + passwordKey)\n  - unmanaged  you pre-created grafana_user; secretName holds its password, and the migration never changes it" $mode) -}}
{{- end -}}
{{- if and (ne $mode "generate") (not .Values.grafana.provisioning.dbPassword.secretName) -}}
{{- fail (printf "grafana.provisioning.dbPassword.secretName is required when mode is %q. Create a Kubernetes secret holding the grafana_user password: the Hub hands it to the dashboards' datasource. Or use mode=generate to let the chart manage it." $mode) -}}
{{- end -}}
{{- end -}}
{{- end }}

{{/*
Fail fast on ingress misconfiguration:
  - hub.webhookURL (whenever set) must be a full URL with scheme. This
    fires for BYO ingress too, where it matters most — a bare hostname
    in HUB_PUBLIC_BASE_URL silently breaks webhook registration.
  - When chart-managed ingress is enabled, api.host and webhooks.host
    are required.
  - When both webhookURL and webhooks.host are set, host portions must
    match — otherwise GitHub POSTs into the void.
*/}}
{{- define "lunar.validateIngress" -}}
{{- $hub := .Values.hub -}}
{{- if $hub.webhookURL -}}
  {{- $parsed := urlParse $hub.webhookURL -}}
  {{- if not $parsed.host -}}
    {{- fail (printf "hub.webhookURL %q must be a full URL including scheme (e.g. https://webhooks.example.com)." $hub.webhookURL) -}}
  {{- end -}}
  {{- if not (has $parsed.scheme (list "http" "https")) -}}
    {{- fail (printf "hub.webhookURL %q has unsupported scheme %q. GitHub webhook URLs must be http or https." $hub.webhookURL $parsed.scheme) -}}
  {{- end -}}
{{- end -}}
{{- if $hub.ingress.enabled -}}
  {{- if not $hub.ingress.api.host -}}
    {{- fail "hub.ingress.api.host is required when hub.ingress.enabled is true." -}}
  {{- end -}}
  {{- if not $hub.ingress.webhooks.host -}}
    {{- fail "hub.ingress.webhooks.host is required when hub.ingress.enabled is true." -}}
  {{- end -}}
  {{- if $hub.webhookURL -}}
    {{- $parsed := urlParse $hub.webhookURL -}}
    {{- $publicHost := lower (regexReplaceAll ":\\d+$" $parsed.host "") -}}
    {{- $webhookHost := lower $hub.ingress.webhooks.host -}}
    {{- if ne $publicHost $webhookHost -}}
      {{- fail (printf "hub.webhookURL host (%q) must equal hub.ingress.webhooks.host (%q). GitHub POSTs to webhookURL/webhooks/github and must reach the webhooks ingress." $publicHost $webhookHost) -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- end }}

{{/*
Resolve per-ingress annotations by merging the per-Ingress map on top
of the shared ingress.annotations default. Per-Ingress wins on key
collision.

Usage:
  {{ include "lunar.ingress.annotations" (dict "shared" .Values.hub.ingress.annotations "specific" .Values.hub.ingress.api.grpcAnnotations) }}
*/}}
{{- define "lunar.ingress.annotations" -}}
{{- $specific := default (dict) .specific -}}
{{- $shared := default (dict) .shared -}}
{{- $merged := merge (deepCopy $specific) $shared -}}
{{- if $merged -}}
{{- toYaml $merged -}}
{{- end -}}
{{- end }}

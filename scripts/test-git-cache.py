#!/usr/bin/env python3
"""Render the git cache's settings and failure messages.

Requires helm and PyYAML. Run: python3 scripts/test-git-cache.py
"""

from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

CHART = Path(__file__).resolve().parents[1] / "charts/lunar"
# Every generated secret is named, so two renders of the same values are equal.
BASE = {
    "grafana": {"mode": "off"},
    "hub": {
        "auth": {"secretName": "auth"},
        "db": {"sqlapiPassword": {"mode": "secret", "secretName": "sqlapi"}},
        "github": {"app": {"owner": "test", "id": 1, "installId": 1}, "webhookSecret": {"secretName": "webhook"}},
    },
}
ON = {
    "enabled": True,
    "allowedHosts": ["github.com"],
    "image": {"tag": "1.2.3"},
    "tls": {"secretName": "cache-tls"},
}
NAME = "lunar-git-cache"
KINDS = ["Deployment", "NetworkPolicy", "Service", "ServiceAccount"]
ROUTING_ENV = {
    "OPERATOR_GIT_CACHE_URL": "https://lunar-git-cache.tenant.svc.cluster.local",
    "OPERATOR_GIT_CACHE_WAIT_TIMEOUT": "30s",
    "OPERATOR_GIT_CACHE_CA_PATH": "/secrets/git-cache/ca.crt",
}


def render(cache=None, **values):
    values = {**BASE, **values}
    if cache is not None:
        values["gitCache"] = cache
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as file:
        yaml.safe_dump(values, file)
        file.flush()
        return subprocess.run(["helm", "template", "lunar", str(CHART), "-n", "tenant", "-f", file.name],
                              capture_output=True, text=True, timeout=30)


class GitCacheTest(unittest.TestCase):
    def docs(self, cache=None, **values):
        result = render(cache, **values)
        self.assertEqual(result.returncode, 0, result.stderr)
        docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
        return {(doc["kind"], doc["metadata"]["name"]): doc for doc in docs}

    def pod(self, cache=None, **values):
        docs = self.docs({**ON, **(cache or {})}, **values)
        return docs["Deployment", NAME]["spec"]["template"]["spec"]

    def env(self, cache=None, **values):
        entries = self.pod(cache, **values)["containers"][0]["env"]
        self.assertCountEqual([e["name"] for e in entries], [
            "GIT_CACHE_LOG_LEVEL", "GIT_CACHE_HEALTH_ADDR", "GIT_CACHE_LISTEN_ADDR",
            "GIT_CACHE_TLS_CERT_PATH", "GIT_CACHE_TLS_KEY_PATH", "GIT_CACHE_DIR",
            "GIT_CACHE_ALLOWED_HOSTS", "GIT_CACHE_COLD_DOWNLOADS_PER_HOST",
            "GIT_CACHE_EXPIRE_COMMITS_AFTER", "GIT_CACHE_MEMORY_BYTES",
        ])
        return {e["name"]: e.get("value", e.get("valueFrom")) for e in entries}

    def routing_env(self, container):
        entries = [e for e in container["env"] if e["name"].startswith("OPERATOR_GIT_CACHE_")]
        self.assertCountEqual([e["name"] for e in entries], ROUTING_ENV.keys())
        return {e["name"]: e.get("value") for e in entries}

    def operator_env(self, cache=None, **values):
        operator = self.docs({**ON, "routeClones": True, **(cache or {})}, **values)["Deployment", "lunar-operator"]
        return self.routing_env(operator["spec"]["template"]["spec"]["containers"][0])

    def claim(self, cache=None):
        volume = next(v for v in self.pod(cache)["volumes"] if v["name"] == "cache")
        return volume["ephemeral"]["volumeClaimTemplate"]

    def assert_fails(self, message, cache, **values):
        result = render(cache, **values)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)

    def test_off_by_default(self):
        docs = self.docs()
        self.assertFalse([key for key in docs if "git-cache" in key[1]])
        self.assertNotIn("git-cache", yaml.safe_dump_all(docs.values()))
        self.assertNotIn("GIT_CACHE", yaml.safe_dump_all(docs.values()))

    def test_settings_without_enabled_change_nothing(self):
        self.assertEqual(self.docs({**ON, "enabled": False}), self.docs())

    def test_switches_require_booleans(self):
        for switch in ("enabled", "routeClones"):
            for value in ("false", "true", "", 0, 1, None):
                with self.subTest(switch=switch, value=value):
                    self.assert_fails(f"gitCache.{switch} must be true or false", {**ON, switch: value})

    def test_enabled_only_adds_the_cache(self):
        docs = self.docs(ON)
        added = {key: docs.pop(key) for key in [(kind, NAME) for kind in KINDS]}
        self.assertEqual(docs, self.docs())
        for doc in added.values():
            self.assertEqual(doc["metadata"]["labels"]["app.kubernetes.io/component"], "git-cache")

    def test_route_clones_configures_only_the_operator(self):
        off, on = self.docs(ON), self.docs({**ON, "routeClones": True})
        operator = on.pop(("Deployment", "lunar-operator"))["spec"]["template"]["spec"]
        off.pop(("Deployment", "lunar-operator"))
        self.assertEqual(on, off)
        container = operator["containers"][0]
        self.assertEqual(self.routing_env(container), ROUTING_ENV)
        self.assertEqual(container["volumeMounts"],
                         [{"name": "git-cache-ca", "mountPath": "/secrets/git-cache", "readOnly": True}])
        # Only the CA, never the private key, and the operator starts without it.
        self.assertEqual(operator["volumes"], [{"name": "git-cache-ca", "secret": {
            "secretName": "cache-tls", "optional": True, "items": [{"key": "ca.crt", "path": "ca.crt"}]}}])

    def test_first_fetch_wait(self):
        # The init container turns this duration into git fetch -o wait_ms=...
        for seconds in (1, 17, 45):
            with self.subTest(seconds=seconds):
                env = self.operator_env({"waitSeconds": seconds})
                self.assertEqual(env["OPERATOR_GIT_CACHE_WAIT_TIMEOUT"], f"{seconds}s")

    def test_cluster_domain(self):
        self.assertEqual(self.operator_env(clusterDomain="corp.local")["OPERATOR_GIT_CACHE_URL"],
                         "https://lunar-git-cache.tenant.svc.corp.local")

    def test_rollout_adds_no_extra_pod(self):
        spec = self.docs(ON)["Deployment", NAME]["spec"]
        self.assertEqual(spec["replicas"], 1)
        self.assertEqual(spec["strategy"], {
            "type": "RollingUpdate", "rollingUpdate": {"maxSurge": 0, "maxUnavailable": 1}})

    def test_values_reused_from_a_chart_without_the_cache(self):
        # Null removes the chart's defaults, as --reuse-values does.
        result = render(gitCache=None)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, render().stdout)

    def test_chart_version_is_not_on_the_pod(self):
        labels = self.docs(ON)["Deployment", NAME]["spec"]["template"]["metadata"]["labels"]
        self.assertNotIn("helm.sh/chart", labels)

    def test_pod_has_no_privileges_or_kubernetes_access(self):
        pod = self.pod()
        self.assertIs(pod["automountServiceAccountToken"], False)
        self.assertEqual(pod["securityContext"], {
            "runAsNonRoot": True, "runAsUser": 65532, "runAsGroup": 65532, "fsGroup": 65532,
            "seccompProfile": {"type": "RuntimeDefault"}})
        self.assertEqual(pod["containers"][0]["securityContext"], {
            "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}})

    def test_pod_uses_its_own_service_account(self):
        # Settings for the Hub's account, which the cache must not pick up.
        hub = {"name": "shared", "annotations": {"role": "hub"}, "automount": True}
        docs = self.docs(ON, serviceAccount=hub, imagePullSecrets=[{"name": "pull"}])
        self.assertEqual(docs["Deployment", NAME]["spec"]["template"]["spec"]["serviceAccountName"], NAME)
        account = docs["ServiceAccount", NAME]
        self.assertNotIn("annotations", account["metadata"])
        self.assertNotIn("imagePullSecrets", account)
        self.assertIs(account["automountServiceAccountToken"], False)

    def test_service_and_probes_reach_the_configured_ports(self):
        docs, container = self.docs(ON), self.pod()["containers"][0]
        ports = {p["name"]: p["containerPort"] for p in container["ports"]}
        env = self.env()
        self.assertEqual(env["GIT_CACHE_LISTEN_ADDR"], f":{ports['https']}")
        self.assertEqual(env["GIT_CACHE_HEALTH_ADDR"], f":{ports['health']}")
        service = docs["Service", NAME]["spec"]
        self.assertEqual(service["type"], "ClusterIP")
        self.assertEqual(service["ports"], [{"name": "https", "port": 443, "targetPort": "https", "protocol": "TCP"}])
        self.assertEqual(service["selector"], docs["Deployment", NAME]["spec"]["selector"]["matchLabels"])
        for probe, path in (("livenessProbe", "/health"), ("readinessProbe", "/ready")):
            self.assertEqual(container[probe]["httpGet"], {"path": path, "port": "health"})
            # The service's own check may take 3 seconds.
            self.assertGreater(container[probe]["timeoutSeconds"], 3)
        self.assertEqual(container["readinessProbe"]["periodSeconds"], 5)

    def test_prometheus_can_find_the_pod(self):
        # Scrape configs outside the chart depend on these names.
        template = self.docs(ON)["Deployment", NAME]["spec"]["template"]
        self.assertEqual(template["metadata"]["labels"], {
            "app.kubernetes.io/name": "lunar", "app.kubernetes.io/instance": "lunar",
            "app.kubernetes.io/component": "git-cache"})
        self.assertIn({"name": "health", "containerPort": 8081}, template["spec"]["containers"][0]["ports"])

    def test_network_policy_allows_the_script_namespace(self):
        for operator, namespace in (({}, "tenant"), ({"scriptNamespace": "scripts"}, "scripts")):
            with self.subTest(namespace=namespace):
                docs = self.docs(ON, operator=operator)
                spec = docs["NetworkPolicy", NAME]["spec"]
                self.assertEqual(spec["podSelector"], docs["Deployment", NAME]["spec"]["selector"])
                self.assertEqual(spec["policyTypes"], ["Ingress"])
                clients, health = spec["ingress"]
                self.assertEqual(clients["from"], [
                    {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": namespace}}}])
                container = docs["Deployment", NAME]["spec"]["template"]["spec"]["containers"][0]
                ports = {p["name"]: p["containerPort"] for p in container["ports"]}
                self.assertEqual(clients["ports"], [{"port": ports["https"], "protocol": "TCP"}])
                self.assertEqual(health, {"ports": [{"port": ports["health"], "protocol": "TCP"}]})

    def test_service_settings(self):
        env = self.env()
        self.assertEqual(env["GIT_CACHE_ALLOWED_HOSTS"], "github.com")
        self.assertEqual(env["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "72h")
        self.assertEqual(self.env({"expireCommits": {"afterDays": 7}})["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "168h")
        self.assertEqual(self.env({"expireCommits": {"afterDays": 9999}})["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "239976h")
        self.assertEqual(self.env({"expireCommits": {"enabled": False}})["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "0")

    def test_allowed_hosts(self):
        hosts = ["github.com", "git-1.example.com:1", "192.0.2.1:443", "GitLab.example.com:8443", "h:65535"]
        self.assertEqual(self.env({"allowedHosts": hosts})["GIT_CACHE_ALLOWED_HOSTS"], ",".join(hosts))
        for host in ("https://github.com", "github.com/org", "a.com,b.com", "a b", "", None,
                     ".example.com", "git..example.com", "git.example.com.", "git.example.com:",
                     "git.example.com:0", "git.example.com:01", "git.example.com:65536",
                     "git.example.com:99999999999999999999", "git.example.com:443:1"):
            with self.subTest(host=host):
                self.assert_fails("gitCache.allowedHosts:", {**ON, "allowedHosts": ["github.com", host]})

    def test_log_level(self):
        self.assertEqual(self.env()["GIT_CACHE_LOG_LEVEL"], "info")
        for level in ("trace", "debug", "info", "warn", "error", "WaRn", ""):
            with self.subTest(level=level):
                self.assertEqual(self.env(logging={"level": level})["GIT_CACHE_LOG_LEVEL"], level)
        for level in ("warning", " warn", "fatal", False):
            with self.subTest(level=level):
                self.assert_fails("logging.level", ON, logging={"level": level})
        self.docs(logging={"level": "warning"})

    def test_memory_limit_is_passed_to_the_service(self):
        for resources, limit in (({}, "2Gi"), ({"limits": {"memory": "4Gi"}}, "4Gi")):
            with self.subTest(limit=limit):
                container = self.pod({"resources": resources})["containers"][0]
                self.assertEqual(container["resources"]["limits"]["memory"], limit)
                self.assertEqual(self.env({"resources": resources})["GIT_CACHE_MEMORY_BYTES"],
                                 {"resourceFieldRef": {"resource": "limits.memory"}})

    def test_cold_downloads_per_host(self):
        name = "GIT_CACHE_COLD_DOWNLOADS_PER_HOST"
        self.assertEqual(self.env()[name], "8")
        for limit in (1, 12, 1_000_000):
            with self.subTest(limit=limit):
                self.assertEqual(self.env({"coldDownloadsPerHost": limit})[name], str(limit))

    def test_memory_limit_is_required(self):
        # Helm fills in the defaults for {}, but null removes them.
        self.assertEqual(self.pod({"resources": {}}), self.pod())
        for resources in (None, {"limits": None}, {"limits": {"memory": None}}, {"limits": {"memory": ""}}):
            with self.subTest(resources=resources):
                self.assert_fails("gitCache.resources.limits.memory is required", {**ON, "resources": resources})
        for resources in (None, {}, {"limits": None}):
            with self.subTest(off=resources):
                self.assertEqual(self.docs({"resources": resources}), self.docs())

    def test_certificate(self):
        pod = self.pod()
        volume = next(v for v in pod["volumes"] if v["name"] == "tls")["secret"]
        self.assertEqual(volume["secretName"], "cache-tls")
        self.assertEqual([item["path"] for item in volume["items"]], ["tls.crt", "tls.key"])
        self.assertEqual(volume["defaultMode"], 0o440)
        mount = next(m for m in pod["containers"][0]["volumeMounts"] if m["name"] == "tls")
        env = self.env()
        self.assertEqual(env["GIT_CACHE_TLS_CERT_PATH"], f"{mount['mountPath']}/tls.crt")
        self.assertEqual(env["GIT_CACHE_TLS_KEY_PATH"], f"{mount['mountPath']}/tls.key")

    def test_storage(self):
        # Backup tools can exclude the volume by this label.
        self.assertEqual(self.claim()["metadata"]["labels"]["app.kubernetes.io/component"], "git-cache")
        claim = self.claim()["spec"]
        self.assertEqual(claim["accessModes"], ["ReadWriteOnce"])
        self.assertEqual(claim["resources"]["requests"]["storage"], "30Gi")
        # An empty storageClassName would turn off the cluster's default.
        self.assertNotIn("storageClassName", claim)
        claim = self.claim({"storage": {"className": "gp3", "size": "50Gi"}})["spec"]
        self.assertEqual((claim["storageClassName"], claim["resources"]["requests"]["storage"]), ("gp3", "50Gi"))
        mount = next(m for m in self.pod()["containers"][0]["volumeMounts"] if m["name"] == "cache")
        self.assertEqual(mount["mountPath"], self.env()["GIT_CACHE_DIR"])

    def test_image_resources_and_scheduling(self):
        pod = self.pod({
            "image": {"repository": "registry.example.com/cache", "tag": "2.0.0", "pullPolicy": "Always"},
            "resources": {"requests": {"cpu": "2"}},
            "nodeSelector": {"role": "services"},
            "tolerations": [{"key": "role", "operator": "Exists"}],
            "priorityClassName": "low",
        }, imagePullSecrets=[{"name": "pull"}])
        container = pod["containers"][0]
        self.assertEqual((container["image"], container["imagePullPolicy"]), ("registry.example.com/cache:2.0.0", "Always"))
        self.assertEqual(container["resources"]["requests"], {"cpu": "2", "memory": "2Gi"})
        self.assertEqual(pod["nodeSelector"], {"role": "services"})
        self.assertEqual(pod["tolerations"], [{"key": "role", "operator": "Exists"}])
        self.assertEqual(pod["priorityClassName"], "low")
        self.assertNotIn("priorityClassName", self.pod())
        self.assertEqual(pod["imagePullSecrets"], [{"name": "pull"}])
        self.assertEqual(self.pod()["containers"][0]["image"], "ghcr.io/earthly/lunar-git-cache:1.2.3")

    def test_unusable_settings_are_rejected(self):
        for message, cache in (
            ("gitCache.routeClones needs gitCache.enabled", {"routeClones": True}),
            ("gitCache.routeClones needs gitCache.enabled", {**ON, "enabled": False, "routeClones": True}),
            ("gitCache.image.tag is required", {**ON, "image": {}}),
            ("gitCache.tls.secretName is required", {**ON, "tls": {}}),
            ("for the hostname lunar-git-cache.tenant.svc.cluster.local", {**ON, "tls": {}}),
            ("gitCache.allowedHosts is required", {**ON, "allowedHosts": []}),
            ("gitCache.allowedHosts is required", {**ON, "allowedHosts": "github.com"}),
            *(("gitCache.waitSeconds must be a whole number from 1 to 45", {**ON, "waitSeconds": value})
              for value in (0, -1, 1.5, 46, "30s", 99999999999999999999, "99999999999999999999")),
            *(("gitCache.coldDownloadsPerHost must be a positive whole number", {**ON, "coldDownloadsPerHost": value})
              for value in (0, -1, 1.5, True, None, "8s", "99999999999999999999")),
            ("gitCache.expireCommits.enabled must be true or false", {**ON, "expireCommits": None}),
            *(("gitCache.expireCommits.enabled must be true or false", {**ON, "expireCommits": {"enabled": value}})
              for value in (None, "", 0, "false")),
            *(("gitCache.expireCommits.afterDays must be a whole number from 1 to 9999",
               {**ON, "expireCommits": {"afterDays": value}})
              for value in (0, -1, 1.5, 10000, "3d", "99999999999999999999", None)),
        ):
            with self.subTest(message=message, cache=cache):
                self.assert_fails(message, cache)


if __name__ == "__main__":
    unittest.main()

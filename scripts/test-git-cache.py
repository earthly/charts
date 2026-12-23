#!/usr/bin/env python3
"""Render the git cache's settings and failure messages.

Requires helm and PyYAML. Run: python3 scripts/test-git-cache.py
"""

from contextlib import ExitStack
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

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
}
NAME = "lunar-git-cache"
KINDS = ["Deployment", "Service", "ServiceAccount"]
ROUTING_ENV = {
    "OPERATOR_GIT_CACHE_URL": "http://lunar-git-cache.tenant.svc.cluster.local:8010",
    "OPERATOR_GIT_CACHE_WAIT_TIMEOUT": "30s",
    "OPERATOR_GIT_CACHE_TIMEOUTS": "120s,300s,60s",
}
CACHE_LIMITS = {
    "GIT_CACHE_UPSTREAM_STALL_TIMEOUT": "60s",
    "GIT_CACHE_RETRY_FIRST": "5s",
    "GIT_CACHE_RETRY_MAX": "120s",
    "GIT_CACHE_RETRY_TOO_BIG": "3600s",
    "GIT_CACHE_RETRY_LONG_MAX": "86400s",
    "GIT_CACHE_KEEP_WAITING": "300s",
    "GIT_CACHE_ACCESS_REUSE": "300s",
    "GIT_CACHE_ACCESS_CHECK_TIMEOUT": "30s",
    "GIT_CACHE_UPSTREAM_SLOTS": "40",
    "GIT_CACHE_SERVING_SLOTS": "32",
    "GIT_CACHE_SHALLOW_TIMEOUT": "120s",
    "GIT_CACHE_FULL_TIMEOUT": "300s",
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
            "GIT_CACHE_DIR", "GIT_CACHE_ALLOWED_HOSTS", "GIT_CACHE_COLD_DOWNLOADS_PER_HOST",
            "GIT_CACHE_EXPIRE_COMMITS_AFTER", "GIT_CACHE_MEMORY_BYTES", *CACHE_LIMITS,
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

    def test_enabled_adds_the_cache_and_hub_budget(self):
        docs = self.docs(ON)
        added = {key: docs.pop(key) for key in [(kind, NAME) for kind in KINDS]}
        hub = docs["Deployment", "lunar-hub"]["spec"]["template"]["spec"]["containers"][0]
        hub["env"].remove({"name": "HUB_GIT_CACHE_TIMEOUTS", "value": "120s,300s,60s"})
        self.assertEqual(docs, self.docs())
        env = self.env()
        for key, value in CACHE_LIMITS.items():
            self.assertEqual(env[key], value, key)
        for doc in added.values():
            self.assertEqual(doc["metadata"]["labels"]["app.kubernetes.io/component"], "git-cache")

    def test_route_clones_configures_only_the_operator(self):
        off, on = self.docs(ON), self.docs({**ON, "routeClones": True})
        operator = on.pop(("Deployment", "lunar-operator"))["spec"]["template"]["spec"]
        off.pop(("Deployment", "lunar-operator"))
        self.assertEqual(on, off)
        container = operator["containers"][0]
        self.assertEqual(self.routing_env(container), ROUTING_ENV)
        self.assertNotIn("volumeMounts", container)
        self.assertNotIn("volumes", operator)

    def test_first_fetch_wait(self):
        # The init container turns this duration into git fetch -o wait_ms=...
        for seconds in (1, 17, 45):
            with self.subTest(seconds=seconds):
                env = self.operator_env({"waitSeconds": seconds})
                self.assertEqual(env["OPERATOR_GIT_CACHE_WAIT_TIMEOUT"], f"{seconds}s")

    def assert_env_changes(self, base, overrides, changes):
        expected = self.docs(base)
        for deployment, settings in changes.items():
            container = expected["Deployment", deployment]["spec"]["template"]["spec"]["containers"][0]
            entries = {entry["name"]: entry for entry in container["env"]}
            for name, value in settings.items():
                entries[name]["value"] = value
        self.assertEqual(self.docs({**base, **overrides}), expected)

    def test_upstream_stall(self):
        for seconds in (30, 90, 300):
            with self.subTest(seconds=seconds):
                self.assert_env_changes(ON, {"upstreamStallSeconds": seconds}, {
                    NAME: {"GIT_CACHE_UPSTREAM_STALL_TIMEOUT": f"{seconds}s"},
                })

    def test_tuning(self):
        tuned = {
            "retryFirstSeconds": 7,
            "retryMaxSeconds": 150,
            "retryTooBigSeconds": 4000,
            "retryLongMaxSeconds": 90000,
            "keepWaitingSeconds": 370,
            "accessReuseSeconds": 420,
            "accessCheckSeconds": 40,
            "upstreamSlots": 19,
            "servingSlots": 40,
            "shallowSeconds": 150,
            "fullSeconds": 390,
            "firstPackSeconds": 75,
        }
        for route in (False, True):
            base = {**ON, "routeClones": route}
            expected = {
                NAME: {
                    "GIT_CACHE_RETRY_FIRST": "7s",
                    "GIT_CACHE_RETRY_MAX": "150s",
                    "GIT_CACHE_RETRY_TOO_BIG": "4000s",
                    "GIT_CACHE_RETRY_LONG_MAX": "90000s",
                    "GIT_CACHE_KEEP_WAITING": "370s",
                    "GIT_CACHE_ACCESS_REUSE": "420s",
                    "GIT_CACHE_ACCESS_CHECK_TIMEOUT": "40s",
                    "GIT_CACHE_UPSTREAM_SLOTS": "19",
                    "GIT_CACHE_SERVING_SLOTS": "40",
                    "GIT_CACHE_SHALLOW_TIMEOUT": "150s",
                    "GIT_CACHE_FULL_TIMEOUT": "390s",
                },
                "lunar-hub": {"HUB_GIT_CACHE_TIMEOUTS": "150s,390s,75s"},
            }
            if route:
                expected["lunar-operator"] = {"OPERATOR_GIT_CACHE_TIMEOUTS": "150s,390s,75s"}
            self.assert_env_changes(base, {"tuning": tuned}, expected)

    def test_single_deadlines(self):
        for route in (False, True):
            for field, seconds, deadlines, cache in (
                ("shallowSeconds", 150, "150s,300s,60s", {"GIT_CACHE_SHALLOW_TIMEOUT": "150s"}),
                ("fullSeconds", 550, "120s,550s,60s", {"GIT_CACHE_FULL_TIMEOUT": "550s"}),
                ("firstPackSeconds", 90, "120s,300s,90s", {}),
            ):
                with self.subTest(field=field, route=route):
                    changes = {NAME: cache, "lunar-hub": {"HUB_GIT_CACHE_TIMEOUTS": deadlines}}
                    if route:
                        changes["lunar-operator"] = {"OPERATOR_GIT_CACHE_TIMEOUTS": deadlines}
                    self.assert_env_changes({**ON, "routeClones": route}, {"tuning": {field: seconds}}, changes)

    def test_tuning_limits(self):
        for key, low, high in (
            ("retryFirstSeconds", 1, 300),
            ("retryMaxSeconds", 1, 3600),
            ("retryTooBigSeconds", 300, 604800),
            ("retryLongMaxSeconds", 300, 604800),
            ("keepWaitingSeconds", 60, 3600),
            ("accessReuseSeconds", 2, 900),
            ("accessCheckSeconds", 1, 300),
            ("upstreamSlots", 1, 256),
            ("servingSlots", 32, 256),
            ("shallowSeconds", 60, 600),
            ("fullSeconds", 60, 900),
            ("firstPackSeconds", 16, 600),
        ):
            for invalid in (low - 1, high + 1, low + 0.5):
                with self.subTest(key=key, value=invalid):
                    self.assert_fails(f"gitCache.tuning.{key} must be a whole number",
                                      {**ON, "tuning": {key: invalid}})
        for values in (
            {"retryFirstSeconds": 121}, {"retryTooBigSeconds": 86401},
            {"retryMaxSeconds": 301, "retryTooBigSeconds": 300},
            {"accessCheckSeconds": 61}, {"accessReuseSeconds": 59},
            {"firstPackSeconds": 44}, {"firstPackSeconds": 121},
            {"fullSeconds": 60, "firstPackSeconds": 61}, {"misspelled": 42},
        ):
            with self.subTest(values=values):
                self.assert_fails("gitCache.tuning", {**ON, "tuning": values})
        for slots in (32, 256):
            env = self.env({"tuning": {"servingSlots": slots}})
            self.assertEqual(env["GIT_CACHE_SERVING_SLOTS"], str(slots))
        self.docs({**ON, "waitSeconds": 1, "tuning": {"firstPackSeconds": 16}})
        self.docs({**ON, "waitSeconds": 45, "tuning": {"firstPackSeconds": 60, "shallowSeconds": 60,
                                                    "fullSeconds": 60, "accessReuseSeconds": 900}})
        self.docs({**ON, "tuning": {"retryFirstSeconds": 300, "retryMaxSeconds": 300,
                                    "retryTooBigSeconds": 300, "retryLongMaxSeconds": 300,
                                    "accessReuseSeconds": 60}})
        self.assert_fails("firstPackSeconds", {**ON, "waitSeconds": 45, "tuning": {"firstPackSeconds": 59}})

    def test_keep_waiting_retry_limit(self):
        for tuning, waiting, retry in (
            ({"keepWaitingSeconds": 60, "retryMaxSeconds": 6}, 60, 6),
            ({"keepWaitingSeconds": 1200}, 1200, 120),
            ({"retryMaxSeconds": 30}, 300, 30),
            ({"keepWaitingSeconds": 3600, "retryMaxSeconds": 360}, 3600, 360),
        ):
            with self.subTest(tuning=tuning):
                env = self.env({"tuning": tuning})
                self.assertEqual(env["GIT_CACHE_KEEP_WAITING"], f"{waiting}s")
                self.assertEqual(env["GIT_CACHE_RETRY_MAX"], f"{retry}s")

        for tuning, waiting, retry in (
            ({"keepWaitingSeconds": 61, "retryMaxSeconds": 6}, 61, 6),
            ({"keepWaitingSeconds": 1201}, 1201, 120),
            ({"retryMaxSeconds": 29}, 300, 29),
        ):
            with self.subTest(tuning=tuning):
                self.assert_fails(
                    f"gitCache.tuning.keepWaitingSeconds={waiting}s exceeds 10 times retryMaxSeconds={retry}s "
                    f"(limit {10 * retry}s)", {**ON, "tuning": tuning})

    def test_reserved_environment(self):
        for component, name in (
            ("hub", "HUB_GIT_CACHE_TIMEOUTS"), ("hub", "HUB_HUB_GIT_CACHE_TIMEOUTS"),
            ("operator", "OPERATOR_GIT_CACHE_TIMEOUTS"), ("operator", "OPERATOR_GIT_CACHE_WAIT_TIMEOUT"),
            ("operator", "OPERATOR_GIT_CACHE_URL"),
        ):
            for cache in (None, {"enabled": False}, ON, {**ON, "routeClones": True}):
                with self.subTest(name=name, cache=cache):
                    override = {**BASE.get(component, {}), "extraEnv": [{"name": name, "value": "override"}]}
                    self.assert_fails(name, cache, **{component: override})

    def test_cluster_domain(self):
        self.assertEqual(self.operator_env(clusterDomain="corp.local")["OPERATOR_GIT_CACHE_URL"],
                         "http://lunar-git-cache.tenant.svc.corp.local:8010")
        for domain in ("cluster.local/", "https://cluster.local", "cluster.local:80", "", "a..b", "-bad",
                       "bad-", "a" * 64, ("a" * 63 + ".") * 3 + "b" * 61, 42):
            with self.subTest(domain=domain):
                self.assert_fails("clusterDomain", {**ON, "routeClones": True}, clusterDomain=domain)
        self.docs(ON, clusterDomain="cluster.local/")

    def test_unknown_cache_keys(self):
        self.assert_fails("unknown gitCache.servingSlots", {**ON, "servingSlots": 64})
        self.assert_fails("unknown gitCache.wait_seconds", {"wait_seconds": 10})
        for key, value in (
            ("storage", {"classNmae": "encrypted"}),
            ("image", {**ON["image"], "pullPolcy": "Always"}),
            ("expireCommits", {"enable": False}),
            ("tuning", {"servingSlot": 64}),
            ("networkPolicy", {"enable": True}),
            ("networkPolicy", {"egress": {"enable": True}}),
        ):
            for enabled in (True, False):
                with self.subTest(key=key, value=value, enabled=enabled):
                    self.assert_fails(key, {**ON, "enabled": enabled, key: value})

    def test_image_tag(self):
        digest = "0123456789abcdef" * 4
        for tag in ("20261223", f"1.0.0-rc.1@sha256:{digest}"):
            image = self.pod({"image": {"tag": tag}})["containers"][0]["image"]
            self.assertEqual(image, f"ghcr.io/earthly/lunar-git-cache:{tag}")
        for tag in (20261223, True):
            with self.subTest(tag=tag):
                self.assert_fails("Quote the tag", {**ON, "image": {"tag": tag}})
        for tag in (" 1.0.0 ", "1.0.0\t", "\n1.0.0", "release candidate", "release@sha256:bad",
                    f"v1@sha256:{digest}0", f"v1@sha256:{digest[:-1]}z", f"@sha256:{digest}",
                    f"v1@sha512:{digest}", f"v1@sha512:{digest * 2}"):
            with self.subTest(tag=tag):
                self.assert_fails("gitCache.image.tag must be an image tag", {**ON, "image": {"tag": tag}})

    def test_image_repository(self):
        for repository in ("cache", "registry:5000/path", "[2001:db8::1]:5000/team/cache"):
            with self.subTest(repository=repository):
                image = self.pod({"image": {**ON["image"], "repository": repository}})["containers"][0]["image"]
                self.assertEqual(image, f"{repository}:1.2.3")
        for repository in (None, "", " ", "repo:old", "registry:5000/path:old", "registry/path/",
                           " cache", "cache ", "registry/team name/cache", "registry/ca\tche"):
            with self.subTest(repository=repository):
                self.assert_fails("repository", {**ON, "image": {**ON["image"], "repository": repository}})

    def test_service_name_length(self):
        name = "a" * 53
        docs = self.docs({**ON, "routeClones": True}, fullnameOverride=name)
        service = docs["Service", name + "-git-cache"]["metadata"]["name"]
        self.assertEqual(len(service), 63)
        operator = docs["Deployment", name + "-operator"]["spec"]["template"]["spec"]
        url = self.routing_env(operator["containers"][0])["OPERATOR_GIT_CACHE_URL"]
        self.assertTrue(url.startswith(f"http://{service}."), url)

        self.assert_fails("shorten the release name or set fullnameOverride", ON, fullnameOverride=name + "a")
        self.docs(fullnameOverride=name + "a")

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
        self.assertEqual(ports, {"http": 8010, "health": 8011})
        self.assertEqual(env["GIT_CACHE_LISTEN_ADDR"], f":{ports['http']}")
        self.assertEqual(env["GIT_CACHE_HEALTH_ADDR"], f":{ports['health']}")
        service = docs["Service", NAME]["spec"]
        self.assertEqual(service["type"], "ClusterIP")
        self.assertEqual(service["ports"], [
            {"name": "http", "port": ports["http"], "targetPort": "http", "protocol": "TCP"}])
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
        self.assertIn({"name": "health", "containerPort": 8011}, template["spec"]["containers"][0]["ports"])

    def test_network_policy_is_opt_in(self):
        for cache in (ON, {**ON, "networkPolicy": {"enabled": False}}, {"networkPolicy": {"enabled": True}}):
            with self.subTest(cache=cache):
                self.assertNotIn(("NetworkPolicy", NAME), self.docs(cache))

    def test_network_policy_allows_the_script_namespace(self):
        for operator, namespace in (({}, "tenant"), ({"scriptNamespace": "scripts"}, "scripts"),
                                    ({"scriptNamespace": "123"}, "123")):
            with self.subTest(namespace=namespace):
                docs = self.docs({**ON, "networkPolicy": {"enabled": True}}, operator=operator)
                spec = docs["NetworkPolicy", NAME]["spec"]
                self.assertEqual(spec["podSelector"], docs["Deployment", NAME]["spec"]["selector"])
                self.assertEqual(spec["policyTypes"], ["Ingress"])
                self.assertNotIn("egress", spec)
                clients, health = spec["ingress"]
                self.assertEqual(clients["from"], [
                    {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": namespace}}}])
                self.assertEqual(clients["ports"], [{"port": "http", "protocol": "TCP"}])
                self.assertEqual(health, {"ports": [{"port": "health", "protocol": "TCP"}]})

    def policy(self, **settings):
        docs = self.docs({**ON, "networkPolicy": {"enabled": True, **settings}})
        return docs["NetworkPolicy", NAME]["spec"]

    def test_network_policy_restricts_only_the_health_port(self):
        peers = [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "monitoring"}},
                  "podSelector": {"matchExpressions": [{"key": "app", "operator": "In", "values": ["scraper"]}]}},
                 {"ipBlock": {"cidr": "192.0.2.0/24"}}]
        expected = self.policy()
        expected["ingress"][1]["from"] = peers
        self.assertEqual(self.policy(metricsFrom=peers), expected)

    def test_network_policy_egress(self):
        spec = self.policy(egress={"enabled": True})
        self.assertEqual(spec["policyTypes"], ["Ingress", "Egress"])
        self.assertEqual(spec["ingress"], self.policy()["ingress"])
        dns, git = spec["egress"]
        self.assertEqual(dns, {
            "to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}],
            "ports": [{"port": 53, "protocol": "UDP"}, {"port": 53, "protocol": "TCP"}],
        })
        self.assertEqual(git, {
            "to": [{"ipBlock": {"cidr": "0.0.0.0/0", "except": ["169.254.169.254/32"]}},
                   {"ipBlock": {"cidr": "::/0", "except": ["fd00:ec2::254/128"]}}],
            "ports": [{"port": 443, "protocol": "TCP"}],
        })

    def test_network_policy_custom_egress(self):
        resolver = [{"ipBlock": {"cidr": "192.0.2.53/32"}}]
        hosts = [{"ipBlock": {"cidr": "198.51.100.0/24", "except": ["198.51.100.1/32"]}}]
        spec = self.policy(egress={"enabled": True, "dns": resolver, "to": hosts, "ports": [443, 8443]})
        dns, git = spec["egress"]
        self.assertEqual(dns["to"], resolver)
        self.assertEqual(git, {"to": hosts, "ports": [{"port": 443, "protocol": "TCP"},
                                                       {"port": 8443, "protocol": "TCP"}]})

    def test_network_policy_subnets(self):
        peers = [
            {"ipBlock": {"cidr": "192.0.2.128/25", "except": ["192.0.2.192/26", "192.0.2.129/32"]}},
            {"ipBlock": {"cidr": "2001:db8:0:0:8000::/65", "except": ["2001:DB8:0:0:c000:0:0:0/66"]}},
            {"ipBlock": {"cidr": "::/0", "except": ["::1/128", "2001:db8::192.0.2.1/128"]}},
        ]
        self.assertEqual(self.policy(metricsFrom=peers)["ingress"][1]["from"], peers)

    def test_invalid_network_policy_networks(self):
        for network in ("1:2:3/64", "2001::db8::1/128", "2001:db8:::/64", "2001:12345::/64",
                        "1:2:3:4:5:6:7:8::/128", "::ffff:192.0.2.1/128", "2001:db8::1/64", "192.0.2.1/24"):
            with self.subTest(network=network):
                policy = {"enabled": True, "metricsFrom": [{"ipBlock": {"cidr": network}}]}
                self.assert_fails("networkPolicy", {**ON, "networkPolicy": policy})

    def test_network_policy_exceptions_must_be_strict_subnets(self):
        for network, exception in (
            ("10.0.0.0/8", "192.0.2.0/24"), ("10.0.0.0/8", "10.0.0.0/8"),
            ("10.0.0.0/8", "10.0.0.0/7"), ("0.0.0.0/0", "2001:db8::/32"), ("::/0", "192.0.2.0/24"),
            ("192.0.2.128/25", "192.0.2.64/26"), ("2001:db8:0:0:8000::/65", "2001:db8::/66"),
            ("2001:db8::/32", "2001:0db8:0:0:0:0:0:0/32"),
        ):
            with self.subTest(network=network, exception=exception):
                peers = [{"ipBlock": {"cidr": network, "except": [exception]}}]
                policy = {"enabled": True, "egress": {"enabled": True, "to": peers}}
                self.assert_fails("must be a strict subnet", {**ON, "networkPolicy": policy})
        peers = [{"ipBlock": {"cidr": "10.0.0.0/8", "except": ["192.0.2.0/24"]}}]
        for override in ({"metricsFrom": peers}, {"egress": {"enabled": True, "dns": peers}}):
            self.assert_fails("must be a strict subnet", {**ON, "networkPolicy": {"enabled": True, **override}})

    def test_invalid_network_policy(self):
        for policy in (
            {"enabled": "false"}, {"metricsFrom": {}}, {"metricsFrom": [{}]},
            {"metricsFrom": [{"namespaceSelector": {"matchLabel": {"app": "scraper"}}}]},
            {"metricsFrom": [{"ipBlock": {"cidr": "192.0.2.0/24"}, "podSelector": {}}]},
            {"metricsFrom": [{"ipBlock": {"cidr": "192.0.2.0/99"}}]},
            {"metricsFrom": [{"ipBlock": {"cidr": "::/0", "except": ["2001:db8::/129"]}}]},
            {"egress": {"enabled": True}}, {"egress": {"enabled": "true"}},
            {"egress": {"dns": []}}, {"egress": {"to": []}}, {"egress": {"to": [{"ipBlock": {}}]}},
            {"egress": {"to": [{"ipBlock": {"cidr": "192.0.2.0/33"}}]}},
            {"egress": {"to": [{"ipBlock": {"cidr": "::/129"}}]}},
            {"egress": {"dns": [{"unknown": {}}]}}, {"egress": {"ports": []}},
            *({"egress": {"ports": [port]}} for port in (0, 65536, 1.5, "443", True)),
        ):
            with self.subTest(policy=policy):
                self.assert_fails("networkPolicy", {**ON, "networkPolicy": policy})

    def test_service_settings(self):
        env = self.env()
        self.assertEqual(env["GIT_CACHE_ALLOWED_HOSTS"], "github.com")
        self.assertEqual(env["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "72h")
        self.assertEqual(self.env({"expireCommits": {"afterDays": 7}})["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "168h")
        self.assertEqual(self.env({"expireCommits": {"afterDays": 9999}})["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "239976h")
        self.assertEqual(self.env({"expireCommits": {"enabled": False}})["GIT_CACHE_EXPIRE_COMMITS_AFTER"], "0")

    def test_allowed_hosts(self):
        for host in (True, 123, None):
            with self.subTest(host=host):
                self.assert_fails("allowedHosts", {**ON, "allowedHosts": ["github.com", host]})
        longest = ("a" * 63 + ".") * 3 + "b" * 61
        hosts = ["github.com", "git-1.example.com:1", "192.0.2.1:443", "GitLab.example.com:8443", "h:65535",
                 longest + ":65535"]
        self.assertEqual(self.env({"allowedHosts": hosts})["GIT_CACHE_ALLOWED_HOSTS"], ",".join(hosts))
        for host in ("https://github.com", "github.com/org", "a.com,b.com", "a b", "",
                     ".example.com", "git..example.com", "git.example.com.", "git.example.com:",
                     "git.-invalid.test", "git-.example.test", "a" * 64 + ".test", longest + "b",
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
        self.assert_fails("quote gitCache.coldDownloadsPerHost", {**ON, "coldDownloadsPerHost": 9007199254740993})
        for limit in (1, 12, 1_000_000, 9007199254740991, "9007199254740993", "9223372036854775807"):
            with self.subTest(limit=limit):
                self.assertEqual(self.env({"coldDownloadsPerHost": limit})[name], str(limit))

    def test_memory_request_defaults_to_the_exact_limit(self):
        for limit in ("32Mi", "1G", "4Gi", "2147483647.9999999", "1.9999999999999999Gi"):
            with self.subTest(limit=limit):
                resources = {"limits": {"memory": limit}}
                rendered = self.pod({"resources": resources})["containers"][0]["resources"]
                self.assertEqual(rendered["requests"], {"cpu": "1", "memory": limit})
                self.assertEqual(rendered["limits"], {"cpu": "2", "memory": limit})
        for requests in (None, {"memory": None}):
            with self.subTest(requests=requests):
                resources = {"limits": {"memory": "1Gi"}, "requests": requests}
                rendered = self.pod({"resources": resources})["containers"][0]["resources"]
                self.assertEqual(rendered["requests"]["memory"], "1Gi")

    def test_explicit_memory_request_is_passed_to_kubernetes(self):
        for request in (0, "0", "1G", "2048Mi", "2147483649", "4Gi"):
            with self.subTest(request=request):
                resources = {"requests": {"memory": request}}
                rendered = self.pod({"resources": resources})["containers"][0]["resources"]
                self.assertEqual(rendered["requests"]["memory"], request)
                self.assertEqual(rendered["limits"]["memory"], "2Gi")

    def test_memory_minimum(self):
        for memory in ("32Mi", "32768Ki", ".03125Gi", "33554432", "33.554432M", "33554432e0", "3.36e7", "33554432000m"):
            with self.subTest(memory=memory):
                self.pod({"resources": {"limits": {"memory": memory}, "requests": {"memory": memory}}})
        for memory in ("16Mi", "32767Ki", "31.9Mi", "33554431", "33M", "3.3e7", "33554431m", "32MB", "bogus"):
            with self.subTest(memory=memory):
                self.assert_fails("gitCache.resources.limits.memory", {**ON, "resources": {"limits": {"memory": memory}}})

    def test_memory_limit_is_required(self):
        # Helm fills in the defaults for {}, but null removes them.
        self.assertEqual(self.pod({"resources": {}}), self.pod())
        for resources in (None, {"limits": None}, {"limits": {"memory": None}}, {"limits": {"memory": ""}}):
            with self.subTest(resources=resources):
                self.assert_fails("gitCache.resources.limits.memory is required", {**ON, "resources": resources})
        for resources in (None, {}, {"limits": None}):
            with self.subTest(off=resources):
                self.assertEqual(self.docs({"resources": resources}), self.docs())

    def test_only_cache_storage_is_mounted(self):
        pod = self.pod()
        self.assertEqual([v["name"] for v in pod["volumes"]], ["cache"])
        self.assertEqual(pod["containers"][0]["volumeMounts"],
                         [{"name": "cache", "mountPath": self.env()["GIT_CACHE_DIR"]}])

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

    def test_cache_storage_class(self):
        self.assertNotIn("storageClassName", self.claim({"storage": {"className": ""}})["spec"])
        name = "lunar-git-cache-gp3"
        self.assertEqual(self.claim({"storage": {"className": name}})["spec"]["storageClassName"], name)
        for invalid in ("a" * 254, "-class", "gp3.fast-", "gp3..fast", "a/b", True, False, 0):
            with self.subTest(name=invalid):
                self.assert_fails("gitCache.storage.className", {**ON, "storage": {"className": invalid}})

    def test_cache_storage_size_required(self):
        for storage in (None, {"size": None}, {"size": ""}, {"size": "  "}):
            with self.subTest(storage=storage):
                self.assert_fails("storage" if storage is None else "size", {**ON, "storage": storage})

    def test_cache_storage_size_must_be_positive(self):
        for size in ("30Gi", "3.2Gi", ".5Gi", "+1G", "1.0e+10", "33554432"):
            with self.subTest(size=size):
                claim = self.claim({"storage": {"size": size}})["spec"]
                self.assertEqual(claim["resources"]["requests"]["storage"], size)
        claim = self.claim({"storage": {"size": 33554432}})["spec"]
        self.assertEqual(float(claim["resources"]["requests"]["storage"]), 33554432)
        for size in (-1, 0, "0", "0Gi", "0.00Mi", "0.0e+10", "-1Gi", "1GB", "30Gi ", "1.2.3Gi", "1e"):
            with self.subTest(size=size):
                self.assert_fails("size", {**ON, "storage": {"size": size}})

    def test_unusable_storage_and_repository_are_ignored_when_disabled(self):
        self.assertEqual(self.docs({"image": {"repository": ""}, "storage": {"size": "0Gi"}}), self.docs())

    def test_image_resources_and_scheduling(self):
        pod = self.pod({
            "image": {"repository": "registry.example.com/cache", "tag": "2.0.0", "pullPolicy": "Always"},
            "resources": {"requests": {"cpu": "2"}, "limits": {"example.com/device": "1"}},
            "nodeSelector": {"example.com/role": "services"},
            "tolerations": [{"key": "role", "operator": "Exists"}],
            "priorityClassName": "low",
        }, imagePullSecrets=[{"name": "pull"}])
        container = pod["containers"][0]
        self.assertEqual((container["image"], container["imagePullPolicy"]), ("registry.example.com/cache:2.0.0", "Always"))
        self.assertEqual(container["resources"]["requests"], {"cpu": "2", "memory": "2Gi"})
        self.assertEqual(container["resources"]["limits"]["example.com/device"], "1")
        self.assertEqual(pod["nodeSelector"], {"example.com/role": "services"})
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
            ("gitCache.image.tag is required", {**ON, "image": {"tag": " \t "}}),
            ("gitCache.allowedHosts is required", {**ON, "allowedHosts": []}),
            ("gitCache.allowedHosts is required", {**ON, "allowedHosts": "github.com"}),
            *(("gitCache.waitSeconds must be a whole number from 1 to 45", {**ON, "waitSeconds": value})
              for value in (0, -1, 1.5, 46, "30s", 99999999999999999999, "99999999999999999999")),
            *(("gitCache.upstreamStallSeconds must be a whole number from 30 to 300", {**ON, "upstreamStallSeconds": value})
              for value in (0, 29, 301, 60.5, True, None, "1m", "60s", "99999999999999999999")),
            *(("gitCache.coldDownloadsPerHost must be a positive whole number", {**ON, "coldDownloadsPerHost": value})
              for value in (0, -1, 1.5, True, None, "8s", "9223372036854775808", "99999999999999999999")),
            ("gitCache.expireCommits.enabled must be true or false", {**ON, "expireCommits": None}),
            *(("gitCache.expireCommits.enabled must be true or false", {**ON, "expireCommits": {"enabled": value}})
              for value in (None, "", 0, "false")),
            *(("gitCache.expireCommits.afterDays must be a whole number from 1 to 9999",
               {**ON, "expireCommits": {"afterDays": value}})
              for value in (0, -1, 1.5, 10000, "3d", "99999999999999999999", None)),
        ):
            with self.subTest(message=message, cache=cache):
                self.assert_fails(message, cache)


class KindCleanupTest(unittest.TestCase):
    Kind = runpy.run_path(str(Path(__file__).with_name("test-git-cache-kind.py")))["Test"]

    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.run_command = self.stack.enter_context(patch("subprocess.run"))
        self.run_command.return_value = subprocess.CompletedProcess([], 0, "", "")

    def new_run(self):
        work = self.stack.enter_context(tempfile.TemporaryDirectory())
        return self.Kind(Path(work), "kindest/node:test")

    def commands(self):
        return [call.args[0] for call in self.run_command.call_args_list]

    @staticmethod
    def cleanup_commands(test):
        return [
            ("kind", "delete", "cluster", "--name", test.cluster, "--kubeconfig", test.kubeconfig),
            ("docker", "image", "rm", test.image),
        ]

    def test_setup_failures_clean_up_only_successful_steps(self):
        for failure in (("kind", "get"), ("docker", "image", "ls"), ("docker", "build"),
                        ("kind", "create"), ("kind", "load")):
            with self.subTest(failure=failure):
                test = self.new_run()
                self.run_command.reset_mock()

                def run(command, **kwargs):
                    return subprocess.CompletedProcess(command, int(command[:len(failure)] == failure), "", "failed")

                self.run_command.side_effect = run
                with self.assertRaisesRegex(RuntimeError, "failed"), ExitStack() as cleanup:
                    test.create_cluster(cleanup)
                commands = self.commands()
                failed = next(i for i, cmd in enumerate(commands) if cmd[:len(failure)] == failure)
                delete_cluster, remove_image = self.cleanup_commands(test)
                expected = {("kind", "create"): [remove_image], ("kind", "load"): [delete_cluster, remove_image]}
                self.assertEqual(commands[failed + 1:], expected.get(failure, []))

    def test_existing_resources_are_untouched(self):
        test = self.new_run()
        for output in ([test.cluster], ["", "image-id"]):
            with self.subTest(output=output):
                self.run_command.reset_mock()
                self.run_command.side_effect = [subprocess.CompletedProcess([], 0, value, "") for value in output]
                with self.assertRaisesRegex(RuntimeError, "already exists"), ExitStack() as cleanup:
                    test.create_cluster(cleanup)
                self.assertEqual(self.commands(), [("kind", "get", "clusters"),
                                                   ("docker", "image", "ls", "--quiet", test.image)][:len(output)])

    def test_overlapping_runs_have_separate_clusters_and_images(self):
        first, second = self.new_run(), self.new_run()
        self.assertNotEqual(first.cluster, second.cluster)
        self.assertNotEqual(first.image, second.image)
        with ExitStack() as outer:
            first.create_cluster(outer)
            with ExitStack() as inner:
                second.create_cluster(inner)
                for test in (first, second):
                    image = test.values["gitCache"]["image"]
                    self.assertEqual(test.image, f"{image['repository']}:{image['tag']}")
                    self.assertIn(("kind", "load", "docker-image", test.image, "--name", test.cluster), self.commands())
                self.run_command.reset_mock()
            self.assertEqual(self.commands(), self.cleanup_commands(second))
            self.run_command.reset_mock()
        self.assertEqual(self.commands(), self.cleanup_commands(first))


if __name__ == "__main__":
    unittest.main()

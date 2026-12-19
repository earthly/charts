#!/usr/bin/env python3
"""Install the chart's git cache in a throwaway kind cluster and check how it behaves.

Requires docker, helm, kind, kubectl and openssl. Run: python3 scripts/test-git-cache-kind.py

Only the cache is installed, and a small stand-in runs in its place. The cluster
has its own name and kubeconfig, and is deleted at the end.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CLUSTER = "lunar-git-cache-test"
NODE_IMAGE = "kindest/node:v1.31.0"
STANDIN = "lunar-git-cache-standin:test"
DOCKERFILE = """FROM python:3.13-alpine
COPY git-cache-standin.py /standin.py
ENTRYPOINT ["python3", "-u", "/standin.py"]
CMD ["serve"]
"""
KIND_CONFIG = """kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
- role: control-plane
- role: worker
  labels: {role: services}
- role: worker
  labels: {role: snippet}
"""
NAMESPACE, SCRIPTS, OTHER = "lunar", "lunar-scripts", "other"
HOST = f"lunar-git-cache.{NAMESPACE}.svc.cluster.local"
VALUES = {
    "grafana": {"mode": "off"},
    "hub": {"github": {"app": {"owner": "test", "id": 1, "installId": 1}}},
    "operator": {"scriptNamespace": SCRIPTS},
    "gitCache": {
        "enabled": True,
        "routeClones": True,
        "allowedHosts": ["git.example.com"],
        "image": {"repository": "lunar-git-cache-standin", "tag": "test"},
        "storage": {"size": "1Gi"},
        "resources": {"requests": {"cpu": "100m", "memory": "64Mi"}, "limits": {"memory": "256Mi"}},
        "nodeSelector": {"role": "services"},
        "tls": {"secretName": "git-cache-tls"},
    },
}
TEMPLATES = ["deployment", "networkpolicy", "service", "serviceaccount"]
COMPONENT = "app.kubernetes.io/component=git-cache"


class Test:
    def __init__(self, work, node_image):
        self.work = work
        self.kubeconfig = str(work / "kubeconfig")
        self.node_image = node_image
        self.failures = 0

    def run(self, *command, check=True, **kwargs):
        result = subprocess.run(command, capture_output=True, text=True, **kwargs)
        if check and result.returncode:
            raise RuntimeError(f"{' '.join(command)}\n{result.stdout}{result.stderr}")
        return result

    def kubectl(self, *args, **kwargs):
        return self.run("kubectl", "--kubeconfig", self.kubeconfig, *args, **kwargs)

    def get(self, *args):
        return json.loads(self.kubectl("get", *args, "-o", "json").stdout)

    def check(self, name, passed, detail=""):
        self.failures += not passed
        print(f"{'ok  ' if passed else 'FAIL'}  {name}" + (f": {detail}" if detail else ""), flush=True)

    # Setup

    def create(self):
        build = self.work / "image"
        build.mkdir()
        (build / "Dockerfile").write_text(DOCKERFILE)
        (build / "git-cache-standin.py").write_bytes((ROOT / "scripts/git-cache-standin.py").read_bytes())
        self.run("docker", "build", "--provenance=false", "-t", STANDIN, str(build))
        self.run("kind", "create", "cluster", "--name", CLUSTER, "--image", self.node_image, "--config", "-",
                 "--kubeconfig", self.kubeconfig, "--wait", "120s", input=KIND_CONFIG)
        self.run("kind", "load", "docker-image", STANDIN, "--name", CLUSTER)
        for namespace in (NAMESPACE, SCRIPTS, OTHER):
            self.kubectl("create", "namespace", namespace)
        self.kubectl("config", "set-context", "--current", f"--namespace={NAMESPACE}")
        manifest = self.render("--show-only", "templates/operator-deployment.yaml")
        operator = json.loads(self.kubectl("create", "--dry-run=client", "-f", "-", "-o", "json", input=manifest).stdout)
        env = operator["spec"]["template"]["spec"]["containers"][0]["env"]
        self.origin = next(e["value"] for e in env if e["name"] == "OPERATOR_GIT_CACHE_URL")
        self.certificate()
        for namespace in (SCRIPTS, OTHER):
            self.client(namespace)

    def certificate(self):
        ca, key, csr, crt, ext = (str(self.work / n) for n in ("ca.crt", "tls.key", "tls.csr", "tls.crt", "san"))
        ca_key = str(self.work / "ca.key")
        Path(ext).write_text(f"subjectAltName=DNS:{HOST}\nauthorityKeyIdentifier=keyid\n")
        self.run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=test-ca",
                 "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign",
                 "-keyout", ca_key, "-out", ca)
        self.run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=git-cache", "-keyout", key, "-out", csr)
        self.run("openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key, "-CAcreateserial", "-days", "1",
                 "-extfile", ext, "-out", crt)
        self.kubectl("-n", NAMESPACE, "create", "secret", "generic", "git-cache-tls", "--type=kubernetes.io/tls",
                     f"--from-file=tls.crt={crt}", f"--from-file=tls.key={key}", f"--from-file=ca.crt={ca}")
        for namespace in (SCRIPTS, OTHER):
            self.kubectl("-n", namespace, "create", "configmap", "ca", f"--from-file=ca.crt={ca}")

    def client(self, namespace):
        """A pod to probe from, on the node the cache does not run on."""
        pod = {
            "apiVersion": "v1", "kind": "Pod", "metadata": {"name": "client", "namespace": namespace},
            "spec": {
                "nodeSelector": {"role": "snippet"},
                "terminationGracePeriodSeconds": 0,
                "containers": [{"name": "client", "image": STANDIN, "command": ["sleep", "infinity"],
                                "volumeMounts": [{"name": "ca", "mountPath": "/ca"}]}],
                "volumes": [{"name": "ca", "configMap": {"name": "ca"}}],
            },
        }
        self.kubectl("apply", "-f", "-", input=json.dumps(pod))
        self.kubectl("-n", namespace, "wait", "--for=condition=Ready", "pod/client", "--timeout=120s")

    def render(self, *args):
        path = self.work / "values.json"
        path.write_text(json.dumps(VALUES))
        return self.run("helm", "template", "lunar", str(ROOT / "charts/lunar"), "-n", NAMESPACE,
                        "-f", str(path), *args).stdout

    # Helpers

    def probe(self, namespace=SCRIPTS, url=None, folder="requested"):
        if url is None:
            url = f"{self.origin}/v2/{folder}/git.example.com/group/repo.git/info/refs?service=git-upload-pack"
        return json.loads(self.kubectl("-n", namespace, "exec", "client", "--", "python3", "/standin.py", "probe", url,
                                       "--ca", "/ca/ca.crt").stdout)

    def pod(self):
        pods = [p for p in self.get("-n", NAMESPACE, "pods", "-l", COMPONENT)["items"]
                if "deletionTimestamp" not in p["metadata"]]
        return pods[0]

    def ready(self):
        self.kubectl("-n", NAMESPACE, "rollout", "status", "deployment/lunar-git-cache", "--timeout=180s")
        return self.pod()

    def eventually(self, what, condition, timeout):
        """Checks that a condition becomes true in time."""
        start = time.time()
        while not (passed := condition()) and time.time() - start < timeout:
            time.sleep(0.2)
        self.check(what, passed, f"{'after' if passed else 'not within'} {time.time() - start:.0f}s")

    def sh(self, script):
        return self.kubectl("-n", NAMESPACE, "exec", "deployment/lunar-git-cache", "--", "sh", "-c", script, check=False)

    def claims(self):
        return self.get("-n", NAMESPACE, "pvc")["items"]

    # Checks

    def test_manifests(self):
        result = self.kubectl("apply", "--dry-run=server", "--validate=strict", "-f", "-", input=self.render(), check=False)
        self.check("the API server accepts the whole chart with the cache on", result.returncode == 0, result.stderr.strip())

    def test_becomes_ready(self):
        only = [arg for t in TEMPLATES for arg in ("--show-only", f"templates/git-cache-{t}.yaml")]
        start = time.time()
        self.kubectl("apply", "--validate=strict", "-f", "-", input=self.render(*only))
        self.ready()
        self.check("the pod becomes ready", True, f"{time.time() - start:.0f}s")

    def test_permissions(self):
        self.check("runs as non-root", self.sh("id -u").stdout.strip() == "65532")
        result = self.sh("touch /probe")
        self.check("root filesystem is read-only", "Read-only file system" in result.stderr, result.stderr.splitlines()[0])
        status = self.sh("grep -E 'CapEff|CapBnd|NoNewPrivs|Seccomp:' /proc/1/status").stdout.split()
        self.check("no capabilities or added privileges, and a seccomp filter",
                   status == ["CapEff:", "0" * 16, "CapBnd:", "0" * 16, "NoNewPrivs:", "1", "Seccomp:", "2"],
                   " ".join(status))
        self.check("no Kubernetes token in the pod", self.sh("test ! -e /var/run/secrets/kubernetes.io").returncode == 0)
        self.check("the private key is readable only by the pod's user and group",
                   self.sh("stat -L -c '%a' /secrets/tls/tls.key").stdout.strip() == "440")

    def test_memory(self):
        value = self.sh('echo "$GIT_CACHE_MEMORY_BYTES"').stdout.strip()
        self.check("the service gets its memory limit in bytes", value == str(256 * 2**20), value)

    def test_volume(self):
        owners = [o["uid"] for c in self.claims() for o in c["metadata"].get("ownerReferences", [])]
        self.check("one volume, owned by the pod", owners == [self.pod()["metadata"]["uid"]])
        self.check("the pod can write to it", self.sh('touch "$GIT_CACHE_DIR/old"').returncode == 0)

    def test_reachable(self):
        for folder in ("requested", "full"):
            self.eventually(f"script pods can reach /v2/{folder} at the operator's cache URL over TLS",
                            lambda: self.probe(folder=folder)["result"] == "ok", 30)

    def test_network_policy(self):
        attempt = self.probe(namespace=OTHER)
        self.check("the network policy blocks another namespace", (attempt["result"], attempt["step"]) == ("timeout", "connect"),
                   str(attempt))
        health = f"http://{self.pod()['status']['podIP']}:8081"
        for path in ("/health", "/ready", "/metrics"):
            self.check(f"and leaves {path} open on the health port",
                       self.probe(namespace=OTHER, url=health + path)["result"] == "ok")

    def test_rollout(self):
        before, disks = self.pod(), {c["spec"]["volumeName"] for c in self.claims()}
        # A file, because kubectl stops when a pipe that nobody reads is full.
        path = self.work / "pods.json"
        with path.open("w") as file:
            watch = subprocess.Popen(["kubectl", "--kubeconfig", self.kubeconfig, "-n", NAMESPACE, "get", "pods",
                                      "-l", COMPONENT, "--watch", "-o", "json"], stdout=file)
        try:
            self.kubectl("-n", NAMESPACE, "rollout", "restart", "deployment/lunar-git-cache")
            after = self.ready()
            self.eventually("the cache answers again after a rollout", lambda: self.probe()["result"] == "ok", 30)
        finally:
            watch.terminate()
            watch.wait()
        ready, most = {}, 0
        for pod in self.documents(path.read_text()):
            conditions = {c["type"]: c["status"] for c in pod["status"].get("conditions", [])}
            # The old pod may stay ready while it shuts down.
            ready[pod["metadata"]["uid"]] = "deletionTimestamp" not in pod["metadata"] and conditions.get("Ready") == "True"
            most = max(most, sum(ready.values()))
        self.check("the rollout replaces the pod, and never has two ready ones",
                   before["metadata"]["uid"] != after["metadata"]["uid"] and most == 1, f"at most {most} ready at once")
        self.eventually("the old volume and its disk are deleted with the pod",
                        lambda: not disks & {v["metadata"]["name"] for v in self.get("pv")["items"]}, 60)
        listing = self.sh('ls -A "$GIT_CACHE_DIR"')
        self.check("the new pod has an empty one", listing.returncode == 0 and not listing.stdout.strip(),
                   (listing.stdout + listing.stderr).strip())

    @staticmethod
    def documents(text):
        decoder, at = json.JSONDecoder(), 0
        while text[at:].strip():
            at += len(text[at:]) - len(text[at:].lstrip())
            document, at = decoder.raw_decode(text, at)
            yield document

    def test_broken_cache(self):
        """Installs the chart with no Secret for the cache, and nothing else running."""
        namespace = "broken"
        self.kubectl("create", "namespace", namespace)
        values = {**VALUES, "operator": {"replicaCount": 0}, "hub": {**VALUES["hub"], "replicaCount": 0}}
        path = self.work / "broken.json"
        path.write_text(json.dumps(values))
        result = self.run("helm", "--kubeconfig", self.kubeconfig, "install", "lunar", str(ROOT / "charts/lunar"),
                          "-n", namespace, "-f", str(path), "--no-hooks", self.wait_flag(), "--timeout", "60s", check=False)
        pods = self.get("-n", namespace, "pods", "-l", COMPONENT)["items"]
        self.check("Helm 3's --wait (--wait=legacy in Helm 4) succeeds with a cache that can't start",
                   result.returncode == 0 and len(pods) == 1 and pods[0]["status"]["phase"] == "Pending", result.stderr.strip())
        self.kubectl("delete", "namespace", namespace)

    def wait_flag(self):
        """Helm 4 calls Helm 3's way of waiting legacy."""
        version = self.run("helm", "version", "--template", "{{.Version}}").stdout
        return "--wait" if version.startswith("v3.") else "--wait=legacy"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--node-image", default=NODE_IMAGE, help="the kind node image, which sets the Kubernetes version "
                        "(default: %(default)s)")
    args = parser.parse_args()
    if CLUSTER in subprocess.run(["kind", "get", "clusters"], capture_output=True, text=True).stdout.split():
        sys.exit(f"cluster {CLUSTER} already exists; delete it with: kind delete cluster --name {CLUSTER}")
    work = Path(tempfile.mkdtemp(prefix="git-cache-kind-"))
    test = Test(work, args.node_image)
    try:
        test.create()
        for name in ("manifests", "becomes_ready", "permissions", "memory", "volume", "reachable", "network_policy",
                     "rollout", "broken_cache"):
            getattr(test, f"test_{name}")()
    finally:
        deleted = test.run("kind", "delete", "cluster", "--name", CLUSTER, "--kubeconfig", test.kubeconfig, check=False)
        if deleted.returncode:
            print(f"could not delete cluster {CLUSTER}: {deleted.stderr.strip()}")
        test.run("docker", "image", "rm", STANDIN, check=False)
        for path in sorted(work.rglob("*"), reverse=True):
            path.rmdir() if path.is_dir() else path.unlink()
        work.rmdir()
    print(f"{test.failures} failed" if test.failures else "all passed")
    sys.exit(bool(test.failures))


if __name__ == "__main__":
    main()

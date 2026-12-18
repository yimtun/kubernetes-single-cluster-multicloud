"""Exercise the OpenStack dataplane from the controller, using Kubernetes and the external VM."""
import json
import subprocess
import tempfile
from collections import Counter

from cluster import NODES, SERVER, connect

NS = "cni-test-openstack"


def run(directory):
    nodes, external, remote, command, kubectl = connect(directory, NS)
    ext = external["fixed_ip"]
    addresses = {i: nodes[name]["fixed_ip"] for i, name in enumerate(NODES, 1)}

    def objects(resource):
        items = json.loads(kubectl("get", resource, "-o", "json"))["items"]
        return {item["metadata"]["name"]: item for item in items}

    pods = objects("pods")
    ips = {p: obj["status"]["podIP"] for p, obj in pods.items()}
    services = objects("services")
    pools = objects("ciliumnodes")
    results = Counter()

    def record(ok, description):
        label = "PASS" if ok else "FAIL"
        results[label] += 1
        print(label, description, flush=True)

    def np(i, name):
        return f"{addresses[i]}:{services[name]['spec']['ports'][0]['nodePort']}"

    def request(client, target, backends, source=None, deny=False):
        args = ["curl", "-fsS", "--noproxy", "*", "--max-time", "4", "http://" + target]
        try:
            if client == "external":
                response = command(remote(external, *args))
            else:
                response = kubectl("exec", client, "--", *args)
        except subprocess.CalledProcessError as error:
            # Only a refused connection or timeout counts, never a failed SSH session.
            record(deny and error.returncode in (7, 28),
                   f"{client} -> {target} rc={error.returncode} deny={deny}")
            return None
        parts = response.split()
        ok = (not deny and len(parts) == 2 and parts[0] in backends
              and (source is None or parts[1] == source))
        record(ok, f"{client} -> {target} got={response} expected={backends} src={source or '*'}")
        return parts[0] if ok else None

    web = {"web-1", "web-2"}
    for i, node in enumerate(NODES, 1):
        for role in ("client", "web"):
            pod = f"{role}-{i}"
            ip = ips[pod]
            record(pods[pod]["spec"]["nodeName"] == node and ip != addresses[i]
                   and ip in pools[node]["spec"]["ipam"]["pool"], f"{pod} {ip} in {node} IPAM")

    listener = remote(external, "timeout", "300", "python3", "-c", SERVER, ext)
    with subprocess.Popen(listener, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as proc:
        port = int(proc.stdout.readline())
        for i in addresses:
            client = f"client-{i}"
            request(client, f"{ext}:{port}", {"external"}, ips[client])
            request("external", ips[f"web-{i}"] + ":8080", {f"web-{i}"}, ext)
            request("external", np(i, f"local-{i}"), {f"web-{i}"}, ext)
            request("external", np(i, f"local-{3-i}"), set(), deny=True)
            request("external", np(i, "web"), web)
            request("external", np(i, "pinned"), {"web-1"})
            request("external", np(i, "host-web"), {"host-web-1"})

    cip = services["web"]["spec"]["clusterIP"]
    request("external", cip, set(), deny=True)
    for i in addresses:
        for client in (f"client-{i}", f"host-client-{i}"):
            request(client, cip, web)
            request(client, f"web.{NS}.svc.cluster.local", web)
            for j in addresses:
                target = f"web-{j}"
                request(client, ips[target] + ":8080", {target}, ips[client])
                request(client, np(j, f"local-{j}"), {target})
                request(client, np(j, "web"), web)
                request(client, np(j, "pinned"), {"web-1"})
                request(client, np(j, "host-web"), {"host-web-1"})

    # Separate curl processes avoid HTTP connection reuse.
    samples = kubectl("exec", "client-1", "--", "sh", "-ec",
                      'for i in $(seq 20); do curl -fsS --max-time 4 --noproxy "*" "$1"; echo; done',
                      "sh", "http://" + np(1, "web")).splitlines()
    counts = Counter(line.split()[0] for line in samples if line.strip())
    record(sum(counts.values()) == 20 and set(counts) == web, f"NodePort LB {dict(counts)}")
    print(f"PASS={results['PASS']} FAIL={results['FAIL']}")
    if results["FAIL"]:
        raise SystemExit(1)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        run(directory)

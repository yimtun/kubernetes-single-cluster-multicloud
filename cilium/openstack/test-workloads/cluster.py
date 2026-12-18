import json
import os
import shlex
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
NODES = ["k8s-master", "k8s-worker"]
SERVER = """
from http.server import BaseHTTPRequestHandler, HTTPServer
import sys, threading
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(('external ' + self.client_address[0]).encode())
    def log_message(self, *args):
        pass
server = HTTPServer((sys.argv[1], 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
print(server.server_port, flush=True)
sys.stdin.read()
"""


def output(key):
    directory = ROOT / "terraform"
    env = dict(os.environ, TF_CLI_CONFIG_FILE=str(directory / "terraform.rc"))
    return json.loads(subprocess.check_output(
        ["terraform", "output", "-json", key], cwd=directory, env=env))


def connect(directory, namespace):
    nodes = output("nodes")
    external = output("external")
    master = nodes[NODES[0]]
    lab = yaml.safe_load((ROOT / "config.local.yaml").read_text())["lab"]
    ssh = ["ssh", "-J", lab["devstack_cloud_eip"], "-i", str(Path(lab["ssh_private_key"]).expanduser()),
           "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
           "-o", "ConnectTimeout=30", "-o", "ControlMaster=auto",
           "-o", "ControlPersist=10", "-S", directory + "/%C"]

    def remote(host, *args):
        return ssh + ["ubuntu@" + host["floating_ip"], shlex.join(args)]

    def command(args, data=None):
        return subprocess.check_output(args, text=True, input=data, timeout=160).strip()

    def kubectl(*args, data=None):
        return command(remote(master, "kubectl", "-n", namespace, *args), data)

    for host in (master, external):
        metadata = command(remote(host, "curl", "-fsS", "--max-time", "5",
                                  "http://169.254.169.254/openstack/latest/meta_data.json"))
        if json.loads(metadata)["uuid"] != host["server_id"]:
            raise RuntimeError("Terraform instance mismatch")
    live = json.loads(kubectl("get", "nodes", "-o", "json"))["items"]
    addresses = {n["metadata"]["name"]: a["address"] for n in live
                 for a in n["status"]["addresses"] if a["type"] == "InternalIP"}
    if addresses != {n: nodes[n]["fixed_ip"] for n in NODES}:
        raise RuntimeError("Unexpected cluster nodes")

    return nodes, external, remote, command, kubectl

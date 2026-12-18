locals {
  lab           = yamldecode(file("${path.module}/../config.local.yaml")).lab
  nodes         = local.lab.nodes
  cluster_nodes = { for name, node in local.nodes : name => node if name != "k8s-external" }
  external      = local.nodes["k8s-external"]
}

data "openstack_networking_network_v2" "public" {
  name     = local.lab.network
  external = true

  lifecycle {
    precondition {
      condition     = !fileexists("${path.module}/inventory.local.json")
      error_message = "This directory uses an existing lab inventory. Use the owning Terraform state for infrastructure changes."
    }
  }
}

data "openstack_compute_flavor_v2" "node" {
  name = local.lab.flavor
}

resource "openstack_compute_keypair_v2" "node" {
  name       = "k8s-key"
  public_key = trimspace(file(pathexpand("${local.lab.ssh_private_key}.pub")))
}

# The lab owns the Glance image independently of these instances.
data "openstack_images_image_v2" "ubuntu" {
  name             = local.lab.image
  container_format = "bare"
  disk_format      = "qcow2"
  size_min         = 1
  most_recent      = false
}

resource "openstack_networking_network_v2" "nodes" {
  name = "k8s-net"
}

resource "openstack_networking_subnet_v2" "nodes" {
  name            = "k8s-subnet"
  network_id      = openstack_networking_network_v2.nodes.id
  cidr            = local.lab.cidr
  gateway_ip      = local.lab.gateway
  dns_nameservers = [local.lab.dns]
  ip_version      = 4
}

resource "openstack_networking_floatingip_v2" "node" {
  for_each    = local.nodes
  pool        = data.openstack_networking_network_v2.public.name
  address     = each.value.floating
  description = "${each.key}-fip"
}

resource "openstack_networking_router_v2" "nodes" {
  name                = "k8s-router"
  external_network_id = data.openstack_networking_network_v2.public.id
  depends_on          = [openstack_networking_floatingip_v2.node]
}

resource "openstack_networking_router_interface_v2" "nodes" {
  router_id = openstack_networking_router_v2.nodes.id
  subnet_id = openstack_networking_subnet_v2.nodes.id
}

resource "openstack_networking_secgroup_v2" "nodes" {
  name = "k8s-sg"
}

resource "openstack_networking_secgroup_rule_v2" "internal" {
  direction         = "ingress"
  ethertype         = "IPv4"
  remote_ip_prefix  = openstack_networking_subnet_v2.nodes.cidr
  security_group_id = openstack_networking_secgroup_v2.nodes.id
}

resource "openstack_networking_secgroup_rule_v2" "jump" {
  direction         = "ingress"
  ethertype         = "IPv4"
  remote_ip_prefix  = "${local.lab.devstack_bridge_ip}/32"
  protocol          = "tcp"
  port_range_min    = 22
  port_range_max    = 22
  security_group_id = openstack_networking_secgroup_v2.nodes.id
}

resource "openstack_networking_port_v2" "node" {
  for_each           = local.nodes
  name               = "${each.key}-port"
  network_id         = openstack_networking_network_v2.nodes.id
  security_group_ids = [openstack_networking_secgroup_v2.nodes.id]
  fixed_ip {
    subnet_id  = openstack_networking_subnet_v2.nodes.id
    ip_address = each.value.ip
  }

  # Cilium manages additional fixed IPs and the node address tag after boot.
  lifecycle {
    ignore_changes = [fixed_ip, tags]
    postcondition {
      condition     = contains(self.all_fixed_ips, each.value.ip)
      error_message = "The node IP is missing from the Neutron port."
    }
  }
}

resource "openstack_networking_floatingip_associate_v2" "node" {
  for_each    = local.nodes
  floating_ip = openstack_networking_floatingip_v2.node[each.key].address
  port_id     = openstack_networking_port_v2.node[each.key].id
  depends_on  = [openstack_networking_router_interface_v2.nodes]
}

resource "openstack_compute_instance_v2" "node" {
  for_each  = local.nodes
  name      = each.key
  image_id  = data.openstack_images_image_v2.ubuntu.id
  flavor_id = data.openstack_compute_flavor_v2.node.id
  key_pair  = openstack_compute_keypair_v2.node.name
  network {
    port = openstack_networking_port_v2.node[each.key].id
  }
  depends_on = [openstack_networking_floatingip_associate_v2.node]
}

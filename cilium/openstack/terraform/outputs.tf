output "ubuntu_image_id" {
  value = data.openstack_images_image_v2.ubuntu.id
}

output "nodes" {
  value = { for name, node in local.cluster_nodes : name => {
    fixed_ip    = node.ip
    floating_ip = node.floating
    port_id     = openstack_networking_port_v2.node[name].id
    server_id   = openstack_compute_instance_v2.node[name].id
  } }
}

output "external" {
  value = {
    fixed_ip    = local.external.ip
    floating_ip = openstack_networking_floatingip_v2.node["k8s-external"].address
    port_id     = openstack_networking_port_v2.node["k8s-external"].id
    server_id   = openstack_compute_instance_v2.node["k8s-external"].id
    ssh         = "ssh -J ${local.lab.devstack_cloud_eip} -i ${local.lab.ssh_private_key} ubuntu@${local.external.floating}"
  }
}

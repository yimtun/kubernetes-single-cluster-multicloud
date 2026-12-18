# Optional overrides for the DevStack API port mappings.
variable "api_base" {
  type    = string
  default = null
}
variable "neutron_base" {
  type    = string
  default = null
}
locals {
  api_base     = coalesce(var.api_base, "http://${local.lab.devstack_cloud_eip}:18080")
  neutron_base = coalesce(var.neutron_base, "http://${local.lab.devstack_cloud_eip}:19696")
}

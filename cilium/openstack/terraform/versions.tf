terraform {
  required_version = ">= 1.5"
  required_providers {
    openstack = {
      source  = "terraform-provider-openstack/openstack"
      version = "~> 2.1"
    }
  }
}

provider "openstack" {
  region            = local.lab.region
  auth_url          = "${local.api_base}/identity/v3"
  user_name         = local.lab.username
  tenant_name       = local.lab.project
  user_domain_id    = local.lab.domain_id
  project_domain_id = local.lab.domain_id
  endpoint_overrides = {
    compute = "${local.api_base}/compute/v2.1/"
    image   = "${local.api_base}/image/v2/"
    network = "${local.neutron_base}/networking/v2.0/"
  }
}

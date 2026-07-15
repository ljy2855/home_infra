output "vpc" {
  value = {
    vpc_no = data.ncloud_vpc.main.vpc_no
    name   = data.ncloud_vpc.main.name
    cidr   = data.ncloud_vpc.main.ipv4_cidr_block
  }
}

output "worker_public_ip" {
  value = ncloud_public_ip.k8s_worker.public_ip
}

output "worker_private_ip" {
  value = ncloud_network_interface.k8s_worker.private_ip
}

output "server_image_number" {
  value = local.ubuntu_base_image_number
}

output "server_spec" {
  value = data.ncloud_server_specs.worker.server_spec_list[0].server_spec_code
}

output "root_password" {
  value     = data.ncloud_root_password.worker.root_password
  sensitive = true
}

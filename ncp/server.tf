data "ncloud_server_image_numbers" "ubuntu2404" {
  server_image_name = "ubuntu-24.04"

  filter {
    name   = "hypervisor_type"
    values = ["KVM"]
  }
}

# filter 블록은 결과를 합집합으로 반환하므로 이름 매칭은 locals에서 처리
locals {
  ubuntu_base_image_number = [
    for i in data.ncloud_server_image_numbers.ubuntu2404.image_number_list :
    i.server_image_number if i.name == "ubuntu-24.04-base"
  ][0]
}

# 2vCPU / 8GB (기존 서버와 동일 스펙)
data "ncloud_server_specs" "worker" {
  filter {
    name   = "server_spec_code"
    values = ["s2-g3.*"]
    regex  = true
  }
}

resource "ncloud_login_key" "k8s_worker" {
  key_name = "k8s-ncp-worker-key"
}

resource "ncloud_server" "k8s_worker" {
  subnet_no           = ncloud_subnet.k8s_worker.id
  name                = var.server_name
  server_image_number = local.ubuntu_base_image_number
  server_spec_code    = data.ncloud_server_specs.worker.server_spec_list[0].server_spec_code
  login_key_name      = ncloud_login_key.k8s_worker.key_name
  fee_system_type_code = "MTRAT"

  network_interface {
    network_interface_no = ncloud_network_interface.k8s_worker.id
    order                = 0
  }
}

resource "ncloud_public_ip" "k8s_worker" {
  server_instance_no = ncloud_server.k8s_worker.id
}

resource "local_sensitive_file" "login_key_pem" {
  content         = ncloud_login_key.k8s_worker.private_key
  filename        = "${path.module}/k8s-ncp-worker-key.pem"
  file_permission = "0600"
}

data "ncloud_root_password" "worker" {
  server_instance_no = ncloud_server.k8s_worker.id
  private_key        = ncloud_login_key.k8s_worker.private_key
}

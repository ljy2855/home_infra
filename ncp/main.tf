# 기존 VPC를 조회해서 사용한다 (VPC 자체는 TF 관리 대상 아님)
data "ncloud_vpcs" "all" {}

data "ncloud_vpc" "main" {
  id = data.ncloud_vpcs.all.vpcs[0].vpc_no
}

# k8s 워커 전용 서브넷 — 기존 10.0.1.0/24는 홈 클러스터 파드 대역과 충돌해서 새로 만든다
resource "ncloud_subnet" "k8s_worker" {
  vpc_no         = data.ncloud_vpc.main.vpc_no
  subnet         = var.subnet_cidr
  zone           = var.zone
  network_acl_no = data.ncloud_vpc.main.default_network_acl_no
  subnet_type    = "PUBLIC"
  name           = "k8s-worker"
  usage_type     = "GEN"
}

resource "ncloud_access_control_group" "k8s_worker" {
  vpc_no      = data.ncloud_vpc.main.vpc_no
  name        = "k8s-worker-acg"
  description = "home k8s hybrid worker: SSH + WireGuard from home only"
}

resource "ncloud_access_control_group_rule" "k8s_worker" {
  access_control_group_no = ncloud_access_control_group.k8s_worker.id

  inbound {
    protocol    = "TCP"
    ip_block    = "${var.home_public_ip}/32"
    port_range  = "22"
    description = "SSH from home"
  }

  inbound {
    protocol    = "UDP"
    ip_block    = "${var.home_public_ip}/32"
    port_range  = "51820"
    description = "WireGuard from soyo"
  }

  outbound {
    protocol    = "TCP"
    ip_block    = "0.0.0.0/0"
    port_range  = "1-65535"
    description = "allow all TCP out"
  }

  outbound {
    protocol    = "UDP"
    ip_block    = "0.0.0.0/0"
    port_range  = "1-65535"
    description = "allow all UDP out"
  }

  outbound {
    protocol    = "ICMP"
    ip_block    = "0.0.0.0/0"
    description = "allow ICMP out"
  }
}

resource "ncloud_network_interface" "k8s_worker" {
  name                  = "k8s-worker-nic"
  subnet_no             = ncloud_subnet.k8s_worker.id
  access_control_groups = [ncloud_access_control_group.k8s_worker.id]
}

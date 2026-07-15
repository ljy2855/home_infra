variable "home_public_ip" {
  description = "집 공인 IP (WireGuard/SSH 소스 제한용). 공개 레포라 값은 gitignore된 terraform.tfvars에 둔다"
  type        = string
}

variable "subnet_cidr" {
  description = "k8s 워커용 신규 서브넷. 홈 클러스터 Cilium 파드 대역(10.0.0.0/24, 10.0.1.0/24, 10.0.2.0/24)과 겹치면 안 된다"
  type        = string
  default     = "10.0.200.0/24"
}

variable "zone" {
  description = "서브넷/서버 존"
  type        = string
  default     = "KR-1"
}

variable "server_name" {
  description = "워커 서버 이름"
  type        = string
  default     = "k8s-ncp-worker"
}

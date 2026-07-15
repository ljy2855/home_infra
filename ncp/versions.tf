terraform {
  required_version = ">= 1.5"

  required_providers {
    ncloud = {
      source  = "NaverCloudPlatform/ncloud"
      version = ">= 3.3.0"
    }
  }
}

# 인증키는 환경변수로 주입한다:
#   export NCLOUD_ACCESS_KEY=...
#   export NCLOUD_SECRET_KEY=...
provider "ncloud" {
  support_vpc = true
  region      = "KR"
}

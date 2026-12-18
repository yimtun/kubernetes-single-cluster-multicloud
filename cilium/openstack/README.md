# OpenStack 单云 Cilium 验证

在单网卡 Ubuntu 22.04 amd64 节点上部署 Kubernetes 1.28.2 与支持 OpenStack 的 Cilium multicloud IPAM。节点地址与 Pod 辅助地址在同一 Neutron 子网。默认使用 kube-proxy-free。两台节点加入集群，第三台 VM 仅作为外部客户端。

以下命令从本目录执行。控制端需要 Bash、Python 3、PyYAML、Ansible、OpenSSH 和 Terraform 1.5 以上。请先准备 DevStack、可分配的固定浮动 IP、已有的 Glance QCOW2 镜像和 SSH 跳板机。

## 配置

首次使用执行 `cp -n config.example.yaml config.local.yaml`，将示例值改为实际环境。Terraform、Ansible 和测试共用同一份配置。密码、私钥、状态、计划文件和真实配置都留在本地。

- `devstack_cloud_eip` 是宿主机 EIP，也是 SSH 跳板地址。控制端默认使用该地址的 HTTP 18080 端口访问 Keystone、Nova 和 Glance，19696 端口访问 Neutron。可用 `TF_VAR_api_base` 和 `TF_VAR_neutron_base` 覆盖基址。明文 HTTP 仅适用于受控实验网络。
- `devstack_cloud_ip` 是宿主机内网地址，节点使用 `http://<devstack_cloud_ip>/identity/v3` 访问 Keystone。
- `devstack_bridge_ip` 是 br-ex 地址，用于 SSH 来源规则和本地 Registry 的 5000 端口。
- `devstack_ssh_user` 用于登录宿主机安装 Registry。跳板登录沿用控制端 SSH 配置。`ssh_private_key` 指向 VM 登录私钥，Terraform 读取同名 .pub 文件。
- 请确认三个浮动 IP 可用，且节点子网与 Service 网段不重叠。
- `cilium_repo` 形如 registry.example.org/team，需同时提供 cilium 和 operator-multicloud 两个镜像，标签为 `cilium_tag`。使用支持 multicloud 的构建。
- 仅通过环境变量 `OS_PASSWORD` 提供 OpenStack 密码。Terraform 和 Ansible 共用该变量，无需读取 DevStack 工程的文件。使用具备所需权限的专用实验账号。

在 Bash 中执行 `source .env` 会检查并导出密码、设置本项目的 Terraform 配置文件，并将 API 主机加入代理例外。请勿提交包含密码的 .env 文件。

## 创建基础设施

```bash
# 首次使用，保留已有的本地配置
cp -n .env.example .env
chmod 600 .env
# 编辑 .env 设置 OS_PASSWORD，或先在终端交互输入
# read -rsp 'OpenStack password ' OS_PASSWORD && export OS_PASSWORD && echo
source .env
terraform -chdir=terraform init
terraform -chdir=terraform plan
terraform -chdir=terraform apply
```

已有环境请先确认 Terraform 状态和预览，避免重复创建。Glance 镜像由数据源查询，不随本项目销毁。

## 安装和镜像

```bash
source .env
ansible-playbook -i localhost, install.yaml
```

首次可用远端镜像安装。节点已安装 containerd 且 master 有所需镜像缓存时，可执行 `ansible-playbook -i localhost, install_registry.yaml -e push_images=true` 安装实验仓库并从 master 同步镜像。先核对 master 的缓存，缺失的镜像需另行准备，尤其是未安装 kube-proxy 的集群。仓库使用匿名明文 HTTP，仅限隔离实验环境。请核对 systemd 来源限制，避免对外开放。

本地仓库已备好时，用以下命令替代上面的安装命令。软件包与 Helm chart 仍需下载源。

```bash
ansible-playbook -i localhost, install.yaml -e use_local_registry=true
```

已有 kube-proxy 集群可用 `ansible-playbook -i localhost, migrate.yaml` 预检，显式传入 `-e migrate=true` 才会切换。切换可能中断连接。新装默认不需要迁移。

## 网络验证

先在本地仓库准备 `test_image` 指定的工具镜像，需包含 nginx、curl、sh、seq 和 sleep。两台节点需要已配置本地 HTTP 仓库，master 的 TCP 18081 端口应空闲。

```bash
ansible-playbook -i localhost, test.yaml -t verify
ansible-playbook -i localhost, test.yaml -t teardown
```

不带标签仅部署。verify 会部署或复用 7 个 Pod 和 5 个 Service，检查 Cilium 地址池、Pod 直连、DNS、ClusterIP、NodePort、hostNetwork、外部访问与源 IP。Cluster 策略允许跨节点 SNAT。teardown 删除整个 cni-test-openstack 专用命名空间。测试不会将外部 VM 加入集群。

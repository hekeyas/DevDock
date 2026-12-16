# DevDock 项目介绍页

`public/` 包含介绍页、图标和功能图谱示例。图谱数据位于 `public/site.js`。网站只提供静态资源，和本地工作台、仓库、模型与数据库相互独立。请勿把私有数据或配置放入 `public/`。

## 滚动演示

- 首页的叠层窗口会随滚动收拢。README 的 `?feature=agent#graph` 等链接会直接定位到指定功能，保留节点切换和返回操作。
- `#highlights` 展示滚动揭幕和逐句高亮。`#features` 演示从 `main` 切到 `dev` 后文件列表未更新的问题。在「对比结果」中，修复前两个分支均显示 2 个文件，修复后只有 `dev` 多出 `search.ts`。演示使用本地模拟数据，不访问仓库。
- 顶栏的动效开关默认跟随系统设置。用户可以随时切换。窗口高度不足时，对应段落按正常文档顺序排列，演示步骤仍可点选。

## 安装入口

首页的「让 AI 安装」链接跳转到 `#install`。默认显示给本机编程助手的提示词，也可切换到 macOS / Linux 或 Windows 的安装命令。网页只复制文字，实际安装由用户的本机工具执行。三段内容和[根目录 README](../README.md) 保持一致。发布前先确认 GitHub 默认分支已经包含 [INSTALL.md](../INSTALL.md) 以及对应安装脚本。

## 本地预览与测试

在仓库根目录进入 `site/`，使用 Go 1.26 或更高版本。正式发布时建议使用仍受支持的最新补丁版本。

```sh
cd site
go mod verify
go test ./...
go run .
```

打开 [本地介绍页](http://127.0.0.1:4310/)。如需更换端口，使用 `go run . -listen 127.0.0.1:4311`。本地预览不会申请证书。Go 在编译时嵌入资源，修改页面后需重启预览。也可以用 `python3 -m http.server 4310 --bind 127.0.0.1 --directory public` 直接预览静态文件。

测试会短暂使用本机回环地址。站点只接受 GET 和 HEAD，仅提供首页、样式表、脚本及两个 SVG 文件。新增资源时请同步更新 `main.go` 中的嵌入清单、请求路径、内容类型以及测试。

## 构建并发布

目标环境为 Oracle Linux 9、systemd、x86_64。Arm 服务器将 `GOARCH` 改为 `arm64`。在开发机的 `site/` 目录执行以下命令，将 `HOST` 改为实际 SSH 目标。

```sh
HOST=opc@your-server
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /tmp/devdock-site .
ssh "$HOST" 'mkdir -p "$HOME/devdock-site-release"'
scp /tmp/devdock-site devdock-site.service "$HOST:devdock-site-release/"
```

确认服务器上的 TCP 80 和 443 可用于介绍页。首次部署时，按下一节配置网络和 HTTPS。安装和更新时在服务器执行以下命令。

```sh
cd ~/devdock-site-release
sudo install -m 0755 devdock-site /usr/local/bin/devdock-site.new
sudo mv /usr/local/bin/devdock-site.new /usr/local/bin/devdock-site
sudo install -m 0644 devdock-site.service /etc/systemd/system/devdock-site.service
sudo restorecon /usr/local/bin/devdock-site /etc/systemd/system/devdock-site.service
sudo systemctl daemon-reload
sudo systemctl enable devdock-site
sudo systemctl restart devdock-site
sudo systemctl is-active devdock-site
```

## 首次配置公网 HTTPS

在 Oracle Cloud 为实例主网卡绑定[专用网络安全组](https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/networksecuritygroups.htm)，允许来自 `0.0.0.0/0` 的两条有状态 TCP 入站规则。源端口不限，目标端口分别为 80 和 443。服务需要通过 80 完成 HTTP-01 验证及续期，443 提供 HTTPS。保持两条规则有效。

如使用 firewalld，先用 `sudo firewall-cmd --get-active-zones` 确认网卡所属区域。以下示例适用于 `public` 区域。

```sh
sudo firewall-cmd --zone=public --add-service=http
sudo firewall-cmd --permanent --zone=public --add-service=http
sudo firewall-cmd --zone=public --add-port=443/tcp
sudo firewall-cmd --permanent --zone=public --add-port=443/tcp
```

在服务器上使用 `sudoedit /etc/devdock-site.conf`。将示例地址替换为实例实际公网 IPv4。仅在已阅读并接受 [Let’s Encrypt 订户协议](https://letsencrypt.org/repository/) 后设置确认项。

```ini
DEVDOCK_PUBLIC_IP=203.0.113.10
DEVDOCK_AGREE_LE_TOS=yes
```

未设置公网 IP 时服务仅提供 HTTP。如需在首次签发期间临时保留原 HTTP 站点，可加一行 `DEVDOCK_HTTP_PREVIEW=yes`。HTTPS 验证通过后移除这一行，执行 `sudo systemctl restart devdock-site`。正常情况下，除证书验证请求外，HTTP 页面使用 308 跳转到配置中的固定 HTTPS 地址，并保留请求路径及查询参数。

## 验证与维护

在服务器外执行以下命令，将地址替换为实际公网 IP。预期 HTTP 返回 308，HTTPS 返回 200，并通过系统信任链及 IP 校验。

```sh
IP=203.0.113.10
curl -I "http://$IP/"
curl -fsSI "https://$IP/"
openssl s_client -connect "$IP:443" -verify_ip "$IP" -verify_return_error </dev/null 2>/dev/null | openssl x509 -noout -issuer -dates -ext subjectAltName
```

[Let’s Encrypt IP 证书](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability/) 使用短期签发配置。站点使用 [CertMagic](https://pkg.go.dev/github.com/caddyserver/certmagic) 在进程内维护证书并自动续期。systemd 使用动态用户运行服务，内存上限为 64 MiB。证书与账户密钥存放于权限为 0700 的 `/var/lib/devdock-site`，更新二进制时请保留该目录。无需另设定时任务。

- 查看服务状态和内存占用可用 `systemctl status devdock-site`。
- 通过 `sudo journalctl -u devdock-site -n 50 --no-pager` 查看签发、续期与错误日志。如续期失败，先确认 IP、TCP 80 入站和到证书机构的 HTTPS 出站访问。
- 公网 IP 变更后，请立即更新配置并重启服务，确认新证书与 IP 匹配。
- 停用站点并取消开机启动可用 `sudo systemctl disable --now devdock-site`。

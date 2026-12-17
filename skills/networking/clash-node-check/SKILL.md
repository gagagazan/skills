---
name: clash-node-check
description: 手动逐节点实测 macOS Clash Verge 当前订阅的单路下载速度、ChatGPT Dot 入口和 WebSocket 可达性。
---

# Clash 节点实测

仅在用户手动引用本技能时运行。默认测试 macOS Clash Verge 当前生效配置中的内联节点，按名称前缀排除流量、重置和到期提示。外部 provider 节点会跳过，所选节点包含链式出站时脚本会停止。交付时说明未测范围。

## 安装和预览

将整个 `clash-node-check` 目录复制到 Agent 的技能目录。使用 Python 3.9+、PyYAML、支持 `%{json}` 的系统 curl 和 Clash Verge 自带的 Mihomo。在技能目录下执行以下命令。若当前环境已有 PyYAML，可直接运行最后一行。

```sh
python3 -m venv "$HOME/.venvs/clash-node-check"
source "$HOME/.venvs/clash-node-check/bin/activate"
python3 -m pip install PyYAML
python3 scripts/probe.py --dry-run
```

预览会读取本地配置、检查默认路由，并尝试通过本机控制器读取策略组。预览不会启动临时核心或测速。正式测速会消耗订阅流量。默认每次下载 10 MB，首轮失败的节点最多再测两次。例如 50 个节点首轮计划下载 500 MB，含复测的样本预算最多为 1500 MB，另计服务探测和协议开销。

以下为虚构示例，展示如何限定节点、减小样本和指定非默认环境。替换成实际参数后再运行。

```sh
python3 scripts/probe.py --dry-run --node "示例节点 A" --node "示例节点 B" \
  --bytes 1000000 --workers 1 --interface en1 --dns 1.1.1.1 --dns 8.8.8.8 \
  --config-dir "$HOME/Example/Clash" --core "/Applications/Example.app/Contents/MacOS/verge-mihomo"
```

- `--node` 按名称精确匹配，可重复。每次下载的 `--bytes` 范围为 65536 至 10000000。
- `--interface` 默认为 `en0`，按实际物理出口指定 `enN`。临时实例默认使用 114.114.114.114 和 223.5.5.5 解析域名。指定一个或多个 `--dns` IPv4 地址会替换这两个默认值，同时用于节点域名解析。
- `--config-dir` 指向包含 `clash-verge.yaml` 的数据目录，`--core` 指向 Mihomo 可执行文件。正式运行时才检查核心文件是否存在。

## 执行与交付

1. 先用 `--dry-run` 核对节点数、网卡和当前策略组选择，向用户展示下载预算。用户只要求预览时到此结束。
2. 保留预览参数，去掉 `--dry-run` 运行正式测试，默认命令为 `python3 scripts/probe.py`。默认每次一条 10 MB Cloudflare HTTPS 下载，严禁并行跑吞吐测试。探测 ChatGPT 时默认最多两个节点并行。出口紧张时用 `--workers 1`，或者用 `--bytes` 减小下载样本，并在结果里注明。保持全局 TUN、系统代理、Clash 配置和组选择不动。脚本启动单独的 Mihomo，每个本地 SOCKS 监听器固定一个节点，绑定物理网卡出站，禁用临时实例的 TUN。通过运行中的控制器读取组选择时只用 GET。
3. 跟进脚本到结束，读取它输出的临时 JSON 报告。逐节点保留各次下载和 Dot 结果。对下载失败先尝试小请求建立连接，再串行复测。自动复测首轮下载未完成、下载最快的四个、当前选中的节点。每个节点独立测试两次 Dot，对两次都未成功的节点额外试一次。
4. 先给出当前节点的表现、可选节点和可达节点数，再给逐节点下载 Mbps、Dot HTTP 结果和成功请求的首字节耗时。区分完整下载、部分下载、连接失败和服务响应。出口地区以 ChatGPT Cloudflare trace 的 `loc` 为准，识别不到则注明。对比首轮与复测，说明好几次都失败的节点，避免按单次峰值判定稳定性。检查报告里代理与路由的前后比对；发生变化时如实说明。

测试覆盖 ChatGPT 首页、Dot 入口 `/dots`、登录入口和 `ws.chatgpt.com`。无账号的网页测试用于确认网络可达。WebSocket 用 101 判断升级成功，收到 403/404 只证明该域返回了 HTTP 响应。交付时写明登录后的 Dot 发消息和持续推送尚未验证。测速配置含订阅凭证，仅可放在权限受限的临时目录，由脚本退出时清理。

## 隐私

临时目录中的 `report.json` 会保留节点名称、策略组名称和选择、网卡、测试参数、起止时间、覆盖情况、各次测量、核心错误计数和配置、代理、路由的前后对比结果。报告不含单独的订阅名称字段、节点凭证或控制器密钥。预览和运行输出也含节点或策略组名称。分享前先脱敏，用完可删除报告。

参考 [Cloudflare 下载端点](https://github.com/cloudflare/speedtest/blob/main/README.md)、[Dot 官方入口](https://chatgpt.com/get-dot/) 和 [OpenAI 网络说明](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps)。

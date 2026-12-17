#!/usr/bin/env python3
"""Measure Clash Verge nodes through a temporary macOS Mihomo instance."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from datetime import datetime
import hashlib
import http.client
from ipaddress import IPv4Address
import json
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, urlsplit

try:
    import yaml
except ImportError:
    raise SystemExit("需要安装 PyYAML 的 Python 3 环境。") from None


APP_DIR = Path.home() / "Library/Application Support/io.github.clash-verge-rev.clash-verge-rev"
CORE = Path("/Applications/Clash Verge.app/Contents/MacOS/verge-mihomo")
CONFIG_FILES = ("clash-verge.yaml", "profiles.yaml", "config.yaml", "verge.yaml")
SPEED = "https://speed.cloudflare.com/__down"
CHATGPT = "https://chatgpt.com"
TRACE = CHATGPT + "/cdn-cgi/trace"
DOT = CHATGPT + "/dots"
STATUS_PREFIXES = ("剩余流量", "距离下次重置", "下次重置", "套餐到期", "套餐过期")
DOWNLOAD_BYTES = 10_000_000


def load_yaml(path):
    try:
        return yaml.safe_load(path.read_bytes()) or {}
    except yaml.YAMLError:
        raise RuntimeError(f"无法解析 {path.name}") from None


def snapshot(directory):
    hashes = {}
    for name in CONFIG_FILES:
        path = directory / name
        if path.is_file():
            hashes[name] = hashlib.sha256(path.read_bytes()).digest()
    routes = subprocess.check_output(["netstat", "-rn"])
    return {
        "clash_config": hashes,
        "system_proxy": subprocess.check_output(["scutil", "--proxy"]),
        "default_routes": sorted(line for line in routes.splitlines() if line.split()[:1] == [b"default"]),
    }


def read_selections(config):
    endpoint = urlsplit("http://" + str(config.get("external-controller") or ""))
    if endpoint.hostname not in ("127.0.0.1", "::1", "localhost") or endpoint.port is None:
        return {}
    result = {}
    for group in config.get("proxy-groups", []):
        if group.get("type") != "select":
            continue
        name = group["name"]
        connection = http.client.HTTPConnection(endpoint.hostname, endpoint.port, timeout=1.5)
        try:
            connection.request("GET", "/proxies/" + quote(name, safe=""),
                               headers={"Authorization": "Bearer " + str(config.get("secret") or "")})
            response = connection.getresponse()
            if response.status == 200:
                result[name] = json.loads(response.read()).get("now")
        except (OSError, http.client.HTTPException, ValueError):
            break
        finally:
            connection.close()
    return result


def probe(port, url, *, timeout=8, maximum=2_500_000, options=()):
    with tempfile.TemporaryDirectory(prefix="clash-response-") as directory:
        path = Path(directory)
        result = subprocess.run(
            ["/usr/bin/curl", "-q", "--silent", "--noproxy", "", "--proxy", f"socks5h://127.0.0.1:{port}",
             "--connect-timeout", "6", "--max-time", str(timeout), "--max-filesize", str(maximum),
             "--dump-header", str(path / "headers"), "--output", str(path / "body"),
             "--write-out", "%{json}", *options, url],
            capture_output=True,
            timeout=timeout + 3,
        )
        data = json.loads(result.stdout)
        header_path = path / "headers"
        headers = header_path.read_text(errors="replace").lower() if header_path.exists() else ""
        body = b""
        if (path / "body").exists():
            with (path / "body").open("rb") as response:
                body = response.read(16384).lower()
        country = re.search(rb"^loc=([a-z]{2})$", body, re.M) if url == TRACE else None
        return {
            "http": data["http_code"],
            "curl_exit": result.returncode,
            "bytes": data["size_download"],
            "ttfb_seconds": data["time_starttransfer"] if data["http_code"] else None,
            "elapsed_seconds": data["time_total"],
            "challenge": "cf-mitigated: challenge" in headers or b"just a moment" in body,
            "chatgpt_html": any(marker in body for marker in
                                (b"<title>chatgpt", b"oaistatic.com", b"og:site_name\" content=\"chatgpt")),
            "upgraded": data["http_code"] == 101 and "upgrade: websocket" in headers,
            "country": country[1].decode().upper() if country else None,
        }


def download(port, size):
    result = probe(port, f"{SPEED}?bytes={size}&run={secrets.token_hex(6)}", timeout=18, maximum=size)
    result["complete"] = result["http"] == 200 and result["curl_exit"] == 0 and result["bytes"] == size
    ttfb = result["ttfb_seconds"]
    body_seconds = result["elapsed_seconds"] - ttfb if ttfb is not None else 0
    result["mbps"] = round(result["bytes"] * 8 / body_seconds / 1_000_000, 2) if (
        result["http"] == 200 and result["bytes"] >= 65_536 and body_seconds > 0
    ) else None
    return result


def dot_probe(port):
    return probe(port, DOT, options=("--location", "--max-redirs", "4", "--proto-redir", "=https"))


def dot_ok(result):
    return (result["http"] == 200 and result["curl_exit"] == 0
            and result["chatgpt_html"] and not result["challenge"])


def check_services(port):
    dot = dot_probe(port)
    home = probe(port, CHATGPT + "/")
    login = probe(port, CHATGPT + "/auth/login?next=/dots")
    country = probe(port, TRACE, timeout=7, maximum=65_536)
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    websocket = probe(port, "https://ws.chatgpt.com/", timeout=6, maximum=65_536, options=(
        "--http1.1", "-H", "Connection: Upgrade", "-H", "Upgrade: websocket",
        "-H", "Sec-WebSocket-Version: 13", "-H", "Sec-WebSocket-Key: " + key,
        "-H", "Origin: " + CHATGPT,
    ))
    return {"dot": [dot], "home": home, "login": login, "trace": country, "websocket": websocket}


@contextmanager
def isolated_core(nodes, interface, core, directory, dns):
    with tempfile.TemporaryDirectory(prefix="mihomo-", dir=directory) as work:
        path = Path(work)
        with ExitStack() as sockets:
            ports = []
            for _ in nodes:
                listener = sockets.enter_context(socket.socket())
                listener.bind(("127.0.0.1", 0))
                ports.append(listener.getsockname()[1])
        resolvers = [f"{address}#{interface}" for address in dns]
        config = {
            "log-level": "warning", "mode": "rule", "allow-lan": False, "ipv6": False,
            "interface-name": interface, "tun": {"enable": False},
            "dns": {
                "enable": True, "ipv6": False, "enhanced-mode": "redir-host",
                "nameserver": resolvers,
                "proxy-server-nameserver": resolvers.copy(),
            },
            "proxies": [dict(node, **{"interface-name": interface}) for node in nodes],
            "listeners": [
                {"name": f"node-{number}", "type": "socks", "listen": "127.0.0.1",
                 "port": port, "proxy": node["name"]}
                for number, (port, node) in enumerate(zip(ports, nodes), 1)
            ],
            "rules": ["MATCH,REJECT"],
        }
        config_path = path / "probe.yaml"
        config_path.touch(mode=0o600)
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
        log = path / "core.log"
        with log.open("w") as output:
            process = subprocess.Popen([str(core), "-d", work, "-f", str(config_path)],
                                       stdout=output, stderr=output)
            try:
                for _ in range(50):
                    if process.poll() is not None:
                        raise RuntimeError("临时 Mihomo 启动失败，请检查节点协议和核心版本。")
                    try:
                        with socket.create_connection(("127.0.0.1", ports[-1]), timeout=0.2):
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("临时 Mihomo 未就绪。")
                if process.poll() is not None:
                    raise RuntimeError("临时 Mihomo 已退出。")
                yield ports, log
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def run_tests(ports, report, args):
    rows = report["nodes"]

    def measure(index):
        measurement = download(ports[index], args.bytes)
        rows[index]["downloads"].append(measurement)
        print("下载", rows[index]["name"], measurement["mbps"], measurement["bytes"],
              "HTTP", measurement["http"], "curl", measurement["curl_exit"], flush=True)
        time.sleep(0.4)

    for index in range(len(rows)):
        measure(index)

    def bulk_finished(row):
        return row["downloads"][0]["complete"]

    completed = sorted((i for i, row in enumerate(rows) if bulk_finished(row)),
                       key=lambda i: rows[i]["downloads"][0]["mbps"], reverse=True)
    selected = set(report["selected"].values())
    for i, row in enumerate(rows):
        if bulk_finished(row):
            if i in completed[:4] or row["name"] in selected:
                measure(i)
        else:
            for _ in range(2):
                probe(ports[i], TRACE, timeout=7, maximum=65_536)
                measure(i)
                if row["downloads"][-1]["complete"]:
                    break

    pool = ThreadPoolExecutor(max_workers=args.workers)
    try:
        for row, services in zip(rows, pool.map(check_services, ports)):
            row.update(services)
            print("Dot 首轮", row["name"], services["dot"][0]["http"], flush=True)
        for row, result in zip(rows, pool.map(dot_probe, ports)):
            row["dot"].append(result)
            print("Dot 复测", row["name"], result["http"], flush=True)
        pending = [i for i, row in enumerate(rows) if not any(map(dot_ok, row["dot"]))]
        for i, result in zip(pending, pool.map(dot_probe, (ports[i] for i in pending))):
            rows[i]["dot"].append(result)
            print("Dot 补测", rows[i]["name"], result["http"], flush=True)
    finally:
        pool.shutdown(cancel_futures=True)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir", type=Path, default=APP_DIR)
    parser.add_argument("--core", type=Path, default=CORE)
    parser.add_argument("--interface", default="en0")
    parser.add_argument("--dns", type=IPv4Address, action="append", metavar="IPv4",
                        help="临时实例的 DNS，可重复指定，替换默认的 114.114.114.114 和 223.5.5.5")
    parser.add_argument("--node", action="append", default=[])
    parser.add_argument("--bytes", type=int, default=DOWNLOAD_BYTES)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.dns:
        args.dns = [IPv4Address("114.114.114.114"), IPv4Address("223.5.5.5")]
    if not 65_536 <= args.bytes <= DOWNLOAD_BYTES:
        parser.error("--bytes 必须介于 65536 和 10000000 之间")
    if not re.fullmatch(r"en\d+", args.interface):
        parser.error("--interface 必须是 macOS 的物理网卡 enN")
    return args


def main():
    args = arguments()
    if sys.platform != "darwin":
        raise RuntimeError("此脚本适用于 macOS Clash Verge。")
    route = subprocess.run(["route", "-n", "get", "-ifscope", args.interface, "default"],
                           capture_output=True, text=True)
    if route.returncode or not re.search(rf"^\s*interface:\s*{args.interface}\s*$", route.stdout, re.M):
        raise RuntimeError("指定网卡没有物理默认路由，请检查 --interface。")
    config = load_yaml(args.config_dir / CONFIG_FILES[0])
    nodes = [node for node in config.get("proxies", []) if not node["name"].startswith(STATUS_PREFIXES)]
    available = {node["name"] for node in nodes}
    if len(available) != len(nodes):
        raise RuntimeError("节点名称有重复，无法安全地逐节点绑定。")
    missing = set(args.node) - available
    if missing:
        raise RuntimeError("找不到指定的内联节点：" + "、".join(sorted(missing)))
    if args.node:
        nodes = [node for node in nodes if node["name"] in args.node]
    if not nodes:
        raise RuntimeError("没有内联代理节点可测。")
    if any(node.get("dialer-proxy") for node in nodes):
        raise RuntimeError("发现链式出站，请先检查依赖并保持临时实例隔离。")

    report = {
        "started_at": datetime.now().astimezone().isoformat(),
        "selected": read_selections(config),
        "interface": args.interface,
        "sample_bytes": args.bytes,
        "workers": args.workers,
        "external_providers_omitted": bool(config.get("proxy-providers")),
        "nodes": [{"name": node["name"], "downloads": []} for node in nodes],
    }
    print("待测范围", json.dumps({k: v for k, v in report.items() if k != "nodes"}, ensure_ascii=False),
          len(nodes), "个节点", flush=True)
    first_mb = len(nodes) * args.bytes / 1_000_000
    print(f"测速下载预算：首轮 {first_mb:g} MB，含复测最多 {3 * first_mb:g} MB"
          "（按每节点最多三次完整样本估算，另计服务探测和协议开销）", flush=True)
    if args.dry_run:
        print("节点", json.dumps([node["name"] for node in nodes], ensure_ascii=False))
        return
    if not args.core.is_file():
        raise RuntimeError("未找到 Clash Verge 的 Mihomo 核心，请检查 --core。")

    output = Path(tempfile.mkdtemp(prefix="clash-node-check-")) / "report.json"
    before = snapshot(args.config_dir)
    try:
        print("报告位置", output, flush=True)
        with isolated_core(nodes, args.interface, args.core, output.parent, args.dns) as (ports, log):
            try:
                run_tests(ports, report, args)
                report["complete"] = True
            finally:
                warnings = log.read_text(errors="replace").lower()
                report["core_diagnostics"] = {
                    tag: warnings.count(tag)
                    for tag in ("failed to create session", "context deadline exceeded",
                                "i/o timeout", "connection reset", "connection refused")
                }
    finally:
        after = snapshot(args.config_dir)
        report["unchanged"] = {key: value == after[key] for key, value in before.items()}
        report["finished_at"] = datetime.now().astimezone().isoformat()
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        print("状态核对", report["unchanged"], flush=True)
        print("报告", output, flush=True)


def handle_termination(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, handle_termination)
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("已取消测速。") from None
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        if isinstance(exc, RuntimeError):
            raise SystemExit(str(exc)) from None
        raise SystemExit(f"测速未完成（{type(exc).__name__}）。") from None

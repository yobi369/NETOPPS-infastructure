"""Explicitly authorized, bounded TCP endpoint discovery for private networks."""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Any

_MAX_ADDRESSES = 256
_MAX_PORTS = 8
_MAX_WORKERS = 16
_MAX_TIMEOUT = 1.5
_DEFAULT_PORTS = (22, 23, 80, 443, 445, 3389)


def _parse_scope(cidr: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """Parse a comma-separated explicit scope and reject public or oversized ranges."""
    if not isinstance(cidr, str) or not cidr.strip():
        raise ValueError("at least one explicit private CIDR scope is required")
    networks = []
    total = 0
    for item in cidr.split(","):
        try:
            network = ipaddress.ip_network(item.strip(), strict=True)
        except ValueError as exc:
            raise ValueError(f"invalid CIDR scope: {item.strip()!r}") from exc
        if isinstance(network, ipaddress.IPv4Network):
            allowed = (
                ipaddress.ip_network("10.0.0.0/8"),
                ipaddress.ip_network("172.16.0.0/12"),
                ipaddress.ip_network("192.168.0.0/16"),
            )
        else:
            allowed = (ipaddress.ip_network("fc00::/7"),)
        if not any(network.subnet_of(block) for block in allowed):
            raise ValueError(f"scope {network} is outside RFC1918/IPv6 ULA private address space")
        if any(network.overlaps(existing) for existing in networks):
            raise ValueError(f"overlapping CIDR scope: {network}")
        count = network.num_addresses
        if isinstance(network, ipaddress.IPv4Network) and network.prefixlen < 31:
            count -= 2
        total += count
        if total > _MAX_ADDRESSES:
            raise ValueError(f"combined scope exceeds {_MAX_ADDRESSES} addresses")
        networks.append(network)
    return tuple(networks)


def discover(
    scopes: str,
    *,
    ports: tuple[int, ...] = _DEFAULT_PORTS,
    timeout: float = 0.5,
) -> dict[str, Any]:
    """Probe a small, explicitly supplied private scope using TCP handshakes only.

    No payloads, credentials, protocol negotiation, OS fingerprinting, or writes
    are performed. The caller must separately establish authorization.
    """
    networks = _parse_scope(scopes)
    if not isinstance(ports, tuple) or not 1 <= len(ports) <= _MAX_PORTS:
        raise ValueError(f"ports must be a tuple containing 1 to {_MAX_PORTS} entries")
    if len(set(ports)) != len(ports):
        raise ValueError("ports must not contain duplicates")
    for port in ports:
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("each port must be an integer from 1 to 65535")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout):
        raise TypeError("timeout must be a finite number")
    if not 0.1 <= timeout <= _MAX_TIMEOUT:
        raise ValueError(f"timeout must be between 0.1 and {_MAX_TIMEOUT} seconds")

    addresses = [str(address) for network in networks for address in network.hosts()]

    def probe(address: str, port: int) -> tuple[str, int, bool]:
        try:
            with socket.create_connection((address, port), timeout=float(timeout)):
                return address, port, True
        except OSError:
            return address, port, False

    tasks = [(address, port) for address in addresses for port in ports]
    with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(tasks))) as pool:
        outcomes = list(pool.map(lambda item: probe(*item), tasks))

    found: dict[str, list[int]] = {}
    for address, port, is_open in outcomes:
        if is_open:
            found.setdefault(address, []).append(port)

    devices = [
        {"management_ip": address, "open_tcp_ports": sorted(open_ports), "identity_status": "unverified"}
        for address, open_ports in sorted(found.items(), key=lambda item: ipaddress.ip_address(item[0]))
    ]
    return {
        "schema_version": 1,
        "mode": "authorized-private-tcp-discovery",
        "scope": [str(network) for network in networks],
        "addresses_examined": len(addresses),
        "ports_per_address": list(ports),
        "timeout_seconds": float(timeout),
        "discovered_endpoint_count": len(devices),
        "devices": devices,
        "limitations": [
            "TCP endpoint discovery only; closed or filtered ports can hide active devices.",
            "Open ports do not establish device identity, role, vendor, operating system, or service health.",
            "No UDP/SNMP discovery, packet capture, continuous monitoring, or configuration changes are performed.",
            "Verify device identity and ownership before adding results to an authoritative inventory.",
        ],
        "configuration_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="netopps-discover",
        description="Discover TCP endpoints in a small, explicitly authorized private network scope.",
    )
    parser.add_argument("--scope", required=True, help="comma-separated RFC1918 or IPv6 ULA CIDRs; maximum 256 addresses")
    parser.add_argument("--ports", default=",".join(map(str, _DEFAULT_PORTS)), help="comma-separated TCP ports (1-8)")
    parser.add_argument("--timeout", type=float, default=0.5, help="per-port timeout in seconds (0.1-1.5)")
    parser.add_argument("--allow-network", action="store_true", help="required explicit authorization acknowledgement")
    parser.add_argument("--output", help="optional JSON output path")
    args = parser.parse_args()
    if not args.allow_network:
        parser.error("network discovery requires explicit --allow-network acknowledgement")
    try:
        ports = tuple(int(value.strip()) for value in args.ports.split(","))
        report = discover(args.scope, ports=ports, timeout=args.timeout)
        rendered = json.dumps(report, indent=2) + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as handle:
                handle.write(rendered)
        else:
            print(rendered, end="")
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

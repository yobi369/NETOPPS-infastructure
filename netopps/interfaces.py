"""Bounded, read-only IF-MIB interface observations over SNMPv3."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from typing import Any

from netopps.observations import build_observation, require_private_target
from netopps.snmp import _snmp_get_values, _snmp_walk_indexes

_IF_NUMBER = "1.3.6.1.2.1.2.1.0"
_IF_INDEX = "1.3.6.1.2.1.2.2.1.1"
_COLUMNS = {
    "description": "1.3.6.1.2.1.2.2.1.2",
    "type": "1.3.6.1.2.1.2.2.1.3",
    "mtu": "1.3.6.1.2.1.2.2.1.4",
    "speed_bps": "1.3.6.1.2.1.2.2.1.5",
    "physical_address": "1.3.6.1.2.1.2.2.1.6",
    "admin_status": "1.3.6.1.2.1.2.2.1.7",
    "oper_status": "1.3.6.1.2.1.2.2.1.8",
    "in_octets": "1.3.6.1.2.1.2.2.1.10",
    "out_octets": "1.3.6.1.2.1.2.2.1.16",
}
_MAX_INTERFACES = 64
_MAX_VARBINDS = 32


async def collect_interfaces(
    target: str,
    *,
    username_env: str = "NETOPPS_SNMP_USERNAME",
    auth_key_env: str = "NETOPPS_SNMP_AUTH_KEY",
    privacy_key_env: str = "NETOPPS_SNMP_PRIVACY_KEY",
    timeout: float = 1.5,
    retries: int = 1,
    max_interfaces: int = _MAX_INTERFACES,
) -> dict[str, Any]:
    """Read at most 64 IF-MIB rows from one authorized private target."""
    safe_target = require_private_target(target)
    if isinstance(timeout, bool) or not 0.2 <= timeout <= 3.0:
        raise ValueError("timeout must be between 0.2 and 3.0 seconds")
    if isinstance(retries, bool) or not 0 <= retries <= 2:
        raise ValueError("retries must be between 0 and 2")
    if isinstance(max_interfaces, bool) or not 1 <= max_interfaces <= _MAX_INTERFACES:
        raise ValueError(f"max_interfaces must be between 1 and {_MAX_INTERFACES}")
    for name in (username_env, auth_key_env, privacy_key_env):
        if not name or not name.replace("_", "").isalnum():
            raise ValueError("credential environment variable names must be simple identifiers")
    username, auth_key, privacy_key = (
        os.environ.get(name, "") for name in (username_env, auth_key_env, privacy_key_env)
    )
    if not username or len(auth_key) < 8 or len(privacy_key) < 8:
        raise ValueError(
            "SNMPv3 username and auth/privacy keys must be supplied through environment variables"
        )

    common = {"port": 161, "timeout": timeout, "retries": retries}
    credentials = (safe_target, username, auth_key, privacy_key)
    count_values = await _snmp_get_values(
        *credentials, {"ifNumber": _IF_NUMBER}, **common
    )
    try:
        reported_count = int(count_values["ifNumber"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("IF-MIB agent returned an invalid ifNumber value") from exc
    if reported_count < 0:
        raise RuntimeError("IF-MIB agent returned a negative ifNumber value")

    indexes, walk_truncated = await _snmp_walk_indexes(
        *credentials, _IF_INDEX, max_rows=max_interfaces, **common
    )
    interfaces: list[dict[str, Any]] = []
    for index in indexes:
        row_oids = {field: f"{oid}.{index}" for field, oid in _COLUMNS.items()}
        row_values: dict[str, str] = {}
        items = list(row_oids.items())
        for offset in range(0, len(items), _MAX_VARBINDS):
            batch = dict(items[offset:offset + _MAX_VARBINDS])
            row_values.update(await _snmp_get_values(
                *credentials, batch, **common
            ))
        interfaces.append({
            "if_index": index,
            **{field: row_values[field] for field in _COLUMNS},
        })

    truncated = walk_truncated or reported_count > len(interfaces)
    return build_observation(
        source="snmpv3",
        target=safe_target,
        object_type="network-interface",
        values={
            "reported_interface_count": reported_count,
            "collected_interface_count": len(interfaces),
            "truncated": truncated,
            "count_mismatch": not truncated and reported_count != len(interfaces),
            "interfaces": interfaces,
        },
        confidence="reported",
        verification_state="unverified",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="netopps-snmp-interfaces",
        description="Collect a bounded IF-MIB interface snapshot from one authorized private device.",
    )
    parser.add_argument("--target", required=True, help="numeric RFC1918/IPv6 ULA management IP")
    parser.add_argument("--allow-network", action="store_true", help="acknowledge documented authorization")
    parser.add_argument("--timeout", type=float, default=1.5)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--max-interfaces", type=int, default=_MAX_INTERFACES)
    args = parser.parse_args()
    if not args.allow_network:
        parser.error("IF-MIB collection requires explicit --allow-network acknowledgement")
    try:
        report = asyncio.run(collect_interfaces(
            args.target, timeout=args.timeout, retries=args.retries,
            max_interfaces=args.max_interfaces,
        ))
        print(json.dumps(report, indent=2))
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

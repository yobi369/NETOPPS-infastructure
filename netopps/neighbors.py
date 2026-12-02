"""Bounded read-only LLDP/CDP neighbor observations over SNMPv3."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from typing import Any

from netopps.observations import build_observation, require_private_target
from netopps.snmp import _snmp_get_values

_MAX_NEIGHBORS = 128
# LLDP remote-entry index: timeMark.localPortNum.remIndex.
_LLDP_INDEX_COLUMN = "1.0.8802.1.1.2.1.4.1.1.4"
_LLDP_COLUMNS = {
    "chassis_id_subtype": "1.0.8802.1.1.2.1.4.1.1.4",
    "chassis_id": "1.0.8802.1.1.2.1.4.1.1.5",
    "port_id_subtype": "1.0.8802.1.1.2.1.4.1.1.6",
    "port_id": "1.0.8802.1.1.2.1.4.1.1.7",
    "port_description": "1.0.8802.1.1.2.1.4.1.1.8",
    "system_name": "1.0.8802.1.1.2.1.4.1.1.9",
    "system_description": "1.0.8802.1.1.2.1.4.1.1.10",
    "capabilities_supported": "1.0.8802.1.1.2.1.4.1.1.11",
    "capabilities_enabled": "1.0.8802.1.1.2.1.4.1.1.12",
}
# CDP cache index: ifIndex.deviceIndex.
_CDP_INDEX_COLUMN = "1.3.6.1.4.1.9.9.23.1.2.1.1.1"
_CDP_COLUMNS = {
    "address_type": "1.3.6.1.4.1.9.9.23.1.2.1.1.1",
    "address": "1.3.6.1.4.1.9.9.23.1.2.1.1.2",
    "version": "1.3.6.1.4.1.9.9.23.1.2.1.1.5",
    "device_id": "1.3.6.1.4.1.9.9.23.1.2.1.1.6",
    "device_port": "1.3.6.1.4.1.9.9.23.1.2.1.1.7",
    "platform": "1.3.6.1.4.1.9.9.23.1.2.1.1.8",
    "capabilities": "1.3.6.1.4.1.9.9.23.1.2.1.1.9",
    "native_vlan": "1.3.6.1.4.1.9.9.23.1.2.1.1.11",
}


async def _walk_compound_indexes(
    target: str,
    username: str,
    auth_key: str,
    privacy_key: str,
    column_oid: str,
    *,
    index_components: int,
    timeout: float,
    retries: int,
    max_rows: int,
) -> tuple[list[tuple[int, ...]], bool]:
    """Walk a compound-index SNMP table with strict row and request bounds."""
    try:
        from pysnmp.hlapi.v3arch.asyncio import (
            ContextData,
            ObjectIdentity,
            ObjectType,
            SnmpEngine,
            UdpTransportTarget,
            UsmUserData,
            next_cmd,
            usmAesCfb128Protocol,
            usmHMACSHAAuthProtocol,
        )
    except ImportError as exc:
        raise RuntimeError(
            "SNMP support requires: pip install 'netopps-infrastructure[snmp]'"
        ) from exc

    engine = SnmpEngine()
    indexes: list[tuple[int, ...]] = []
    cursor = column_oid
    previous_oid: tuple[int, ...] | None = None
    truncated = False
    base = tuple(int(part) for part in column_oid.split("."))
    try:
        transport = await UdpTransportTarget.create(
            (target, 161), timeout=timeout, retries=retries
        )
        # One additional GETNEXT determines whether the configured row cap truncated the table.
        for _ in range(max_rows + 1):
            error_indication, error_status, error_index, var_binds = await next_cmd(
                engine,
                UsmUserData(
                    username,
                    authKey=auth_key,
                    privKey=privacy_key,
                    authProtocol=usmHMACSHAAuthProtocol,
                    privProtocol=usmAesCfb128Protocol,
                ),
                transport,
                ContextData(),
                ObjectType(ObjectIdentity(cursor)),
            )
            if error_indication:
                raise RuntimeError(
                    "SNMPv3 neighbor table walk failed; check reachability and protocol support"
                )
            if error_status:
                raise RuntimeError(
                    f"SNMPv3 agent returned an error at varbind {error_index}"
                )
            if len(var_binds) != 1:
                raise RuntimeError("SNMPv3 agent returned an invalid neighbor index response")
            returned_oid, _value = var_binds[0]
            oid_text = returned_oid.prettyPrint()
            try:
                oid_parts = tuple(int(part) for part in oid_text.split("."))
            except ValueError as exc:
                raise RuntimeError("SNMPv3 agent returned a non-numeric neighbor OID") from exc
            if oid_parts[:len(base)] != base:
                break
            suffix = oid_parts[len(base):]
            if len(suffix) != index_components or any(part < 0 for part in suffix):
                raise RuntimeError("SNMPv3 agent returned an invalid compound neighbor index")
            if previous_oid is not None and oid_parts <= previous_oid:
                raise RuntimeError("SNMPv3 agent returned a non-increasing neighbor OID")
            if indexes and suffix <= indexes[-1]:
                raise RuntimeError("SNMPv3 agent returned a duplicate or unordered neighbor index")
            if len(indexes) == max_rows:
                truncated = True
                break
            indexes.append(suffix)
            previous_oid = oid_parts
            cursor = oid_text
    finally:
        engine.close_dispatcher()
    return indexes, truncated


def _credentials(
    username_env: str, auth_key_env: str, privacy_key_env: str
) -> tuple[str, str, str]:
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
    return username, auth_key, privacy_key


async def collect_neighbors(
    target: str,
    *,
    protocol: str = "lldp",
    username_env: str = "NETOPPS_SNMP_USERNAME",
    auth_key_env: str = "NETOPPS_SNMP_AUTH_KEY",
    privacy_key_env: str = "NETOPPS_SNMP_PRIVACY_KEY",
    timeout: float = 1.5,
    retries: int = 1,
    max_neighbors: int = _MAX_NEIGHBORS,
) -> dict[str, Any]:
    """Collect at most 128 LLDP or CDP neighbor rows from one private target."""
    safe_target = require_private_target(target)
    if protocol not in {"lldp", "cdp"}:
        raise ValueError("protocol must be lldp or cdp")
    if isinstance(timeout, bool) or not 0.2 <= timeout <= 3.0:
        raise ValueError("timeout must be between 0.2 and 3.0 seconds")
    if isinstance(retries, bool) or not 0 <= retries <= 2:
        raise ValueError("retries must be between 0 and 2")
    if isinstance(max_neighbors, bool) or not 1 <= max_neighbors <= _MAX_NEIGHBORS:
        raise ValueError(f"max_neighbors must be between 1 and {_MAX_NEIGHBORS}")
    username, auth_key, privacy_key = _credentials(
        username_env, auth_key_env, privacy_key_env
    )
    if protocol == "lldp":
        index_oid, columns, index_components = _LLDP_INDEX_COLUMN, _LLDP_COLUMNS, 3
    else:
        index_oid, columns, index_components = _CDP_INDEX_COLUMN, _CDP_COLUMNS, 2

    indexes, truncated = await _walk_compound_indexes(
        safe_target, username, auth_key, privacy_key, index_oid,
        index_components=index_components, timeout=timeout, retries=retries,
        max_rows=max_neighbors,
    )
    neighbors: list[dict[str, Any]] = []
    for index in indexes:
        suffix = ".".join(str(part) for part in index)
        row_oids = {field: f"{oid}.{suffix}" for field, oid in columns.items()}
        values = await _snmp_get_values(
            safe_target, username, auth_key, privacy_key, row_oids,
            port=161, timeout=timeout, retries=retries,
        )
        neighbors.append({"table_index": list(index), **values})

    return build_observation(
        source="snmpv3",
        target=safe_target,
        object_type=f"network-{protocol}-neighbor",
        values={
            "protocol": protocol,
            "collected_neighbor_count": len(neighbors),
            "truncated": truncated,
            "neighbors": neighbors,
        },
        confidence="reported",
        verification_state="unverified",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="netopps-snmp-neighbors",
        description="Collect bounded LLDP or CDP neighbor observations from one authorized private device.",
    )
    parser.add_argument("--target", required=True, help="numeric RFC1918/IPv6 ULA management IP")
    parser.add_argument("--protocol", choices=("lldp", "cdp"), default="lldp")
    parser.add_argument("--allow-network", action="store_true", help="acknowledge documented authorization")
    parser.add_argument("--timeout", type=float, default=1.5)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--max-neighbors", type=int, default=_MAX_NEIGHBORS)
    args = parser.parse_args()
    if not args.allow_network:
        parser.error("neighbor collection requires explicit --allow-network acknowledgement")
    try:
        report = asyncio.run(collect_neighbors(
            args.target, protocol=args.protocol, timeout=args.timeout,
            retries=args.retries, max_neighbors=args.max_neighbors,
        ))
        print(json.dumps(report, indent=2))
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

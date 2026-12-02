"""Read-only SNMPv3 system identity collection."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from typing import Any

from netopps.observations import build_observation, require_private_target

_SYSTEM_OIDS = {
    "sysDescr": "1.3.6.1.2.1.1.1.0",
    "sysObjectID": "1.3.6.1.2.1.1.2.0",
    "sysUpTime": "1.3.6.1.2.1.1.3.0",
    "sysName": "1.3.6.1.2.1.1.5.0",
}


async def _snmp_get_values(
    target: str,
    username: str,
    auth_key: str,
    privacy_key: str,
    oids: dict[str, str],
    *,
    port: int,
    timeout: float,
    retries: int,
) -> dict[str, str]:
    """Perform one bounded SNMPv3 authPriv GET for the supplied OIDs."""
    try:
        from pysnmp.hlapi.v3arch.asyncio import (
            ContextData,
            ObjectIdentity,
            ObjectType,
            SnmpEngine,
            UdpTransportTarget,
            UsmUserData,
            get_cmd,
            usmAesCfb128Protocol,
            usmHMACSHAAuthProtocol,
        )
    except ImportError as exc:
        raise RuntimeError(
            "SNMP support requires: pip install 'netopps-infrastructure[snmp]'"
        ) from exc

    engine = SnmpEngine()
    try:
        transport = await UdpTransportTarget.create(
            (target, port), timeout=timeout, retries=retries
        )
        error_indication, error_status, error_index, var_binds = await get_cmd(
            engine,
            UsmUserData(
                username, authKey=auth_key, privKey=privacy_key,
                authProtocol=usmHMACSHAAuthProtocol,
                privProtocol=usmAesCfb128Protocol,
            ),
            transport, ContextData(),
            *(ObjectType(ObjectIdentity(oid)) for oid in oids.values()),
        )
        if error_indication:
            raise RuntimeError(
                "SNMPv3 request failed; check reachability and device security settings"
            )
        if error_status:
            raise RuntimeError(f"SNMPv3 agent returned an error at varbind {error_index}")
        return {
            name: value.prettyPrint()
            for name, (_, value) in zip(oids, var_binds, strict=True)
        }
    finally:
        engine.close_dispatcher()


async def _snmp_walk_indexes(
    target: str,
    username: str,
    auth_key: str,
    privacy_key: str,
    column_oid: str,
    *,
    port: int,
    timeout: float,
    retries: int,
    max_rows: int,
) -> tuple[list[int], bool]:
    """Walk one numeric table-index column with a strict row/request bound."""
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
    indexes: list[int] = []
    cursor = column_oid
    truncated = False
    try:
        transport = await UdpTransportTarget.create(
            (target, port), timeout=timeout, retries=retries
        )
        # One extra GETNEXT determines whether the configured cap truncated the table.
        for _ in range(max_rows + 1):
            error_indication, error_status, error_index, var_binds = await next_cmd(
                engine,
                UsmUserData(
                    username, authKey=auth_key, privKey=privacy_key,
                    authProtocol=usmHMACSHAAuthProtocol,
                    privProtocol=usmAesCfb128Protocol,
                ),
                transport, ContextData(), ObjectType(ObjectIdentity(cursor)),
            )
            if error_indication:
                raise RuntimeError(
                    "SNMPv3 IF-MIB index walk failed; check device support and reachability"
                )
            if error_status:
                raise RuntimeError(f"SNMPv3 agent returned an error at varbind {error_index}")
            if len(var_binds) != 1:
                raise RuntimeError("SNMPv3 agent returned an invalid IF-MIB index response")
            returned_oid, _returned_value = var_binds[0]
            returned_text = returned_oid.prettyPrint()
            if not returned_text.startswith(column_oid + "."):
                break
            suffix = returned_text[len(column_oid) + 1:]
            if not suffix.isdigit():
                raise RuntimeError("SNMPv3 agent returned a non-numeric IF-MIB index")
            index = int(suffix)
            if index < 1 or (indexes and index <= indexes[-1]):
                raise RuntimeError("SNMPv3 agent returned an invalid or duplicate IF-MIB index")
            if len(indexes) == max_rows:
                truncated = True
                break
            indexes.append(index)
            cursor = returned_text
    finally:
        engine.close_dispatcher()
    return indexes, truncated


async def _snmp_get(
    target: str,
    username: str,
    auth_key: str,
    privacy_key: str,
    *,
    port: int,
    timeout: float,
    retries: int,
    auth_protocol: str,
    privacy_protocol: str,
) -> dict[str, str]:
    """Compatibility wrapper for the fixed system identity request."""
    if auth_protocol != "sha" or privacy_protocol != "aes128":
        raise ValueError("supported SNMPv3 profile is SHA authentication with AES-128 privacy")
    return await _snmp_get_values(
        target, username, auth_key, privacy_key, _SYSTEM_OIDS,
        port=port, timeout=timeout, retries=retries,
    )


async def collect_system_identity(
    target: str,
    *,
    username_env: str = "NETOPPS_SNMP_USERNAME",
    auth_key_env: str = "NETOPPS_SNMP_AUTH_KEY",
    privacy_key_env: str = "NETOPPS_SNMP_PRIVACY_KEY",
    port: int = 161,
    timeout: float = 1.5,
    retries: int = 1,
) -> dict[str, Any]:
    """Collect standard system-group identity as an unverified observation."""
    safe_target = require_private_target(target)
    if isinstance(port, bool) or port != 161:
        raise ValueError("SNMP collection uses UDP port 161 only")
    if not 0.2 <= timeout <= 3.0:
        raise ValueError("timeout must be between 0.2 and 3.0 seconds")
    if isinstance(retries, bool) or not 0 <= retries <= 2:
        raise ValueError("retries must be between 0 and 2")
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
    values = await _snmp_get(
        safe_target, username, auth_key, privacy_key,
        port=port, timeout=timeout, retries=retries,
        auth_protocol="sha", privacy_protocol="aes128",
    )
    if set(values) != set(_SYSTEM_OIDS):
        raise RuntimeError("SNMPv3 response did not contain the complete system identity set")
    return build_observation(
        source="snmpv3", target=safe_target,
        object_type="network-device-system-identity", values=values,
        confidence="reported", verification_state="unverified",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="netopps-snmp-identity",
        description="Read system identity from one authorized private device using SNMPv3 authPriv.",
    )
    parser.add_argument("--target", required=True, help="numeric RFC1918/IPv6 ULA management IP")
    parser.add_argument("--allow-network", action="store_true", help="acknowledge documented authorization")
    parser.add_argument("--timeout", type=float, default=1.5)
    parser.add_argument("--retries", type=int, default=1)
    args = parser.parse_args()
    if not args.allow_network:
        parser.error("SNMP collection requires explicit --allow-network acknowledgement")
    try:
        report = asyncio.run(collect_system_identity(args.target, timeout=args.timeout, retries=args.retries))
        print(json.dumps(report, indent=2))
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

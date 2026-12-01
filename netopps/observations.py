"""Versioned, provenance-aware observations collected from network sources."""
from __future__ import annotations

import ipaddress
import json
from datetime import UTC, datetime
from typing import Any


def build_observation(
    *,
    source: str,
    target: str,
    object_type: str,
    values: dict[str, Any],
    observed_at: str | None = None,
    confidence: str = "reported",
    verification_state: str = "unverified",
) -> dict[str, Any]:
    """Create a validated observation without promoting it into inventory."""
    if source not in {"snmpv3", "tcp-discovery", "operator"}:
        raise ValueError("unsupported observation source")
    if not isinstance(target, str) or not target.strip():
        raise ValueError("target must be a non-empty string")
    if not isinstance(object_type, str) or not object_type.strip():
        raise ValueError("object_type must be a non-empty string")
    if not isinstance(values, dict):
        raise TypeError("values must be an object")
    if confidence not in {"low", "reported", "corroborated", "verified"}:
        raise ValueError("invalid confidence")
    if verification_state not in {"unverified", "reviewed", "verified", "rejected"}:
        raise ValueError("invalid verification_state")
    timestamp = observed_at or datetime.now(UTC).isoformat()
    try:
        parsed = datetime.fromisoformat(timestamp)
    except (TypeError, ValueError) as exc:
        raise ValueError("observed_at must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("observed_at must include a timezone")
    try:
        clean_values = json.loads(json.dumps(values, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ValueError("values must contain finite JSON-compatible data") from exc
    return {
        "schema_version": 1,
        "source": source,
        "target": target,
        "object_type": object_type,
        "observed_at": parsed.astimezone(UTC).isoformat(),
        "confidence": confidence,
        "verification_state": verification_state,
        "values": clean_values,
        "inventory_effect": "none",
    }


def require_private_target(target: str) -> str:
    """Accept only RFC1918 IPv4 or IPv6 ULA targets for SNMP collection."""
    try:
        address = ipaddress.ip_address(target)
    except ValueError as exc:
        raise ValueError("SNMP target must be a numeric private IP address") from exc
    if isinstance(address, ipaddress.IPv4Address):
        allowed = any(
            address in ipaddress.ip_network(block)
            for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        )
    else:
        allowed = address in ipaddress.ip_network("fc00::/7")
    if not allowed:
        raise ValueError("SNMP target must be within RFC1918 or IPv6 ULA space")
    return str(address)

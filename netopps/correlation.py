"""Correlate independent network observations into reviewable topology candidates.

This module does not promote reported neighbours into verified devices or links.
It produces an evidence-linked graph proposal, not a NetworkTopology model.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

_MAX_INPUT_BYTES = 5 * 1024 * 1024
_MAX_OBSERVATIONS = 10_000
_MAX_NEIGHBORS = 128 * _MAX_OBSERVATIONS


class CorrelationError(ValueError):
    """Raised when an observation bundle is malformed or ambiguous."""


def _private_target(value: Any) -> str:
    if not isinstance(value, str):
        raise CorrelationError("observation target must be a numeric private IP")
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise CorrelationError("observation target must be a numeric private IP") from exc
    if address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified:
        raise CorrelationError("observation target must be a usable private management IP")
    if isinstance(address, ipaddress.IPv4Address):
        allowed = any(address in ipaddress.ip_network(cidr) for cidr in (
            "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"
        ))
    else:
        allowed = address in ipaddress.ip_network("fc00::/7")
    if not allowed:
        raise CorrelationError("observation target must be within RFC1918 or IPv6 ULA space")
    return str(address)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _stable_remote_id(protocol: str, identity: str) -> str:
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
    return f"neighbor:{protocol}:{digest}"



_DEFAULT_FRESHNESS_POLICY = {
    "schema_version": 1,
    "policies": {
        name: {
            "fresh_max_age_seconds": 3600,
            "ageing_max_age_seconds": 86400,
            "decay_factors": {
                "fresh": 1.0, "ageing": 0.75, "stale": 0.4,
                "future_timestamp": 0.5,
            },
        }
        for name in ("lldp", "cdp", "snmp")
    },
}


def _validate_freshness_policy(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"schema_version", "policies"}:
        raise CorrelationError("freshness_policy must contain schema_version and policies")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise CorrelationError("freshness_policy schema_version must be integer 1")
    policies = value["policies"]
    if not isinstance(policies, dict) or set(policies) != {"lldp", "cdp", "snmp"}:
        raise CorrelationError("freshness policies must define exactly lldp, cdp, and snmp")
    validated = {"schema_version": 1, "policies": {}}
    for source in ("lldp", "cdp", "snmp"):
        policy = policies[source]
        if not isinstance(policy, dict) or set(policy) != {
            "fresh_max_age_seconds", "ageing_max_age_seconds", "decay_factors"
        }:
            raise CorrelationError(f"{source} freshness policy has an invalid shape")
        fresh = policy["fresh_max_age_seconds"]
        ageing = policy["ageing_max_age_seconds"]
        if (type(fresh) is not int or type(ageing) is not int
                or fresh < 0 or ageing <= fresh):
            raise CorrelationError(f"{source} freshness thresholds must be non-negative integers with ageing greater than fresh")
        factors = policy["decay_factors"]
        if not isinstance(factors, dict) or set(factors) != {
            "fresh", "ageing", "stale", "future_timestamp"
        }:
            raise CorrelationError(f"{source} decay_factors must define fresh, ageing, stale, and future_timestamp")
        clean_factors = {}
        for state in ("fresh", "ageing", "stale", "future_timestamp"):
            factor = factors[state]
            if (isinstance(factor, bool) or not isinstance(factor, (int, float))
                    or not math.isfinite(factor) or not 0 <= factor <= 1):
                raise CorrelationError(f"{source} decay factor {state} must be a finite number from 0 to 1")
            clean_factors[state] = float(factor)
        validated["policies"][source] = {
            "fresh_max_age_seconds": fresh,
            "ageing_max_age_seconds": ageing,
            "decay_factors": clean_factors,
        }
    return validated


def correlate_observations(document: Any, *, reference_time: str | None = None, freshness_policy: Any | None = None) -> dict[str, Any]:
    """Build a deterministic evidence-linked topology proposal from SNMP observations.

    Supported object types are system identity, IF-MIB interface, and LLDP/CDP
    neighbour observations. A device is matched across observations only by an
    exact, unique case-insensitive sysName/device-ID match. Ambiguous matches
    remain separate and unresolved.
    """
    if not isinstance(document, dict) or set(document) != {"schema_version", "observations"}:
        raise CorrelationError("bundle must contain only schema_version and observations")
    if isinstance(document.get("schema_version"), bool) or document.get("schema_version") != 1:
        raise CorrelationError("schema_version must be the integer 1")
    reference_timestamp = None
    if reference_time is not None:
        if not isinstance(reference_time, str):
            raise CorrelationError("reference_time must be a timezone-aware ISO-8601 timestamp")
        try:
            reference_timestamp = datetime.fromisoformat(reference_time)
        except ValueError as exc:
            raise CorrelationError("reference_time must be a timezone-aware ISO-8601 timestamp") from exc
        if reference_timestamp.tzinfo is None or reference_timestamp.utcoffset() is None:
            raise CorrelationError("reference_time must include a timezone")
    policy_document = _validate_freshness_policy(
        _DEFAULT_FRESHNESS_POLICY if freshness_policy is None else freshness_policy
    )
    policy_canonical = json.dumps(policy_document, sort_keys=True, separators=(",", ":"), allow_nan=False)
    policy_id = "freshness-policy:sha256:" + hashlib.sha256(policy_canonical.encode("utf-8")).hexdigest()
    observations = document.get("observations")
    if not isinstance(observations, list):
        raise CorrelationError("observations must be an array")
    if len(observations) > _MAX_OBSERVATIONS:
        raise CorrelationError(f"observation bundle exceeds {_MAX_OBSERVATIONS} records")

    devices: dict[str, dict[str, Any]] = {}
    identity_targets: dict[str, set[str]] = defaultdict(set)
    evidence_count = 0
    provenance: dict[int, dict[str, str]] = {}
    neighbor_count = 0
    rejected_count = 0

    for index, observation in enumerate(observations):
        if not isinstance(observation, dict):
            raise CorrelationError(f"observations[{index}] must be an object")
        required = {"schema_version", "source", "target", "object_type", "observed_at",
                    "confidence", "verification_state", "values", "inventory_effect"}
        if set(observation) != required:
            raise CorrelationError(f"observations[{index}] does not match the observation contract")
        if observation["schema_version"] != 1 or observation["source"] != "snmpv3":
            raise CorrelationError(f"observations[{index}] is not a supported SNMPv3 observation")
        if observation["inventory_effect"] != "none":
            raise CorrelationError(f"observations[{index}] attempts an unsupported inventory effect")
        observed_at = observation["observed_at"]
        if not isinstance(observed_at, str):
            raise CorrelationError(f"observations[{index}].observed_at must be a timezone-aware ISO-8601 timestamp")
        try:
            timestamp = datetime.fromisoformat(observed_at)
        except ValueError as exc:
            raise CorrelationError(f"observations[{index}].observed_at must be a timezone-aware ISO-8601 timestamp") from exc
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise CorrelationError(f"observations[{index}].observed_at must include a timezone")
        confidence = observation["confidence"]
        verification_state = observation["verification_state"]
        if not isinstance(confidence, str) or confidence not in {"reported", "corroborated", "verified"}:
            raise CorrelationError(f"observations[{index}].confidence is unsupported")
        if not isinstance(verification_state, str) or verification_state not in {"unverified", "reviewed", "verified"}:
            raise CorrelationError(f"observations[{index}].verification_state is unsupported")
        provenance[index] = {
            "source": observation["source"], "target": observation["target"],
            "object_type": observation["object_type"], "observed_at": timestamp.isoformat(),
            "confidence": confidence, "verification_state": verification_state,
        }
        target = _private_target(observation["target"])
        object_type = observation["object_type"]
        values = observation["values"]
        if not isinstance(object_type, str) or not isinstance(values, dict):
            raise CorrelationError(f"observations[{index}] has invalid object_type or values")
        device = devices.setdefault(target, {
            "id": f"device:{target}",
            "management_ip": target,
            "reported_names": [],
            "system_identity": [],
            "interfaces": {},
            "observation_refs": [],
            "identity_state": "unverified",
        })
        device["observation_refs"].append(index)
        evidence_count += 1

        if object_type == "network-device-system-identity":
            name = _text(values.get("sysName"))
            identity_record = {key: values.get(key) for key in ("sysName", "sysDescr", "sysObjectID", "sysUpTime") if key in values}
            device["system_identity"].append(identity_record)
            if name:
                device["reported_names"].append(name)
                identity_targets[name.casefold()].add(target)
        elif object_type == "network-interface":
            rows = values.get("interfaces")
            if not isinstance(rows, list) or len(rows) > 64:
                raise CorrelationError(f"observations[{index}] contains an invalid interface list")
            for row in rows:
                if not isinstance(row, dict):
                    raise CorrelationError(f"observations[{index}] contains an invalid interface row")
                if_index = row.get("if_index")
                if isinstance(if_index, bool) or not isinstance(if_index, int) or if_index < 1:
                    raise CorrelationError(f"observations[{index}] contains an invalid ifIndex")
                device["interfaces"][str(if_index)] = {
                    "if_index": if_index,
                    "description": _text(row.get("description")),
                    "physical_address": _text(row.get("physical_address")),
                    "admin_status": _text(row.get("admin_status")),
                    "oper_status": _text(row.get("oper_status")),
                }
        elif object_type in {"network-lldp-neighbor", "network-cdp-neighbor"}:
            protocol = "lldp" if object_type.endswith("lldp-neighbor") else "cdp"
            if values.get("protocol") != protocol:
                raise CorrelationError(f"observations[{index}] protocol does not match object_type")
            rows = values.get("neighbors")
            if not isinstance(rows, list) or len(rows) > 128:
                raise CorrelationError(f"observations[{index}] contains an invalid neighbor list")
            if type(values.get("truncated")) is not bool:
                raise CorrelationError(f"observations[{index}] has an invalid truncation flag")
            for row_number, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise CorrelationError(f"observations[{index}] contains an invalid neighbor row")
                table_index = row.get("table_index")
                expected_parts = 3 if protocol == "lldp" else 2
                if (not isinstance(table_index, list) or len(table_index) != expected_parts
                        or any(isinstance(part, bool) or not isinstance(part, int) or part < 0 for part in table_index)):
                    raise CorrelationError(f"observations[{index}] contains an invalid neighbor table index")
                identity_field = "chassis_id" if protocol == "lldp" else "device_id"
                identity = _text(row.get(identity_field))
                remote_name = _text(row.get("system_name")) if protocol == "lldp" else identity
                if not identity:
                    rejected_count += 1
                    continue
                local_if_index = table_index[1] if protocol == "lldp" else table_index[0]
                local_interface = device["interfaces"].get(str(local_if_index), {})
                neighbor_count += 1
                device.setdefault("_neighbor_candidates", []).append({
                    "protocol": protocol,
                    "identity": identity,
                    "identity_type": "chassis_id" if protocol == "lldp" else "cdp_device_id",
                    "reported_name": remote_name,
                    "local_if_index": local_if_index,
                    "local_interface": local_interface.get("description", ""),
                    "remote_port": _text(row.get("port_id")) if protocol == "lldp" else _text(row.get("device_port")),
                    "evidence_ref": {"observation_index": index, "row_index": row_number,
                                     "table_index": table_index},
                })
        else:
            raise CorrelationError(f"observations[{index}] has unsupported object_type")

    nodes: dict[str, dict[str, Any]] = {}
    for target, device in devices.items():
        names = sorted(set(device["reported_names"]), key=str.casefold)
        device["reported_names"] = names
        device["interfaces"] = [device["interfaces"][key] for key in sorted(device["interfaces"], key=int)]
        device["system_identity_count"] = len(device["system_identity"])
        nodes[device["id"]] = {
            "id": device["id"], "management_ip": target, "reported_names": names,
            "identity_state": "unverified", "evidence_refs": sorted(set(device["observation_refs"])),
            "provenance": [
                {**provenance[index], "observation_index": index}
                for index in sorted(set(device["observation_refs"]))
            ],
            "interfaces": device["interfaces"],
        }

    edge_groups: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for target in sorted(devices):
        device = devices[target]
        local_id = device["id"]
        for candidate in device.get("_neighbor_candidates", []):
            name_key = candidate["reported_name"].casefold()
            matches = identity_targets.get(name_key, set()) if name_key else set()
            if len(matches) == 1 and next(iter(matches)) != target:
                remote_id = f"device:{next(iter(matches))}"
                resolution = "matched_unique_reported_name"
                remote_identity = candidate["identity"]
            else:
                remote_id = _stable_remote_id(candidate["protocol"], candidate["identity"])
                resolution = ("unresolved_ambiguous_name" if len(matches) > 1 else "self_reference_unresolved" if matches and target in matches else "unresolved_no_identity_match")
                remote_identity = candidate["identity"]
                if remote_id not in nodes:
                    nodes[remote_id] = {
                        "id": remote_id, "management_ip": None,
                        "reported_names": [candidate["reported_name"]] if candidate["reported_name"] else [],
                        "reported_identity": remote_identity,
                        "identity_type": candidate["identity_type"],
                        "identity_state": "unverified_neighbor_claim",
                        "evidence_refs": [],
                    }
            if remote_id == local_id:
                resolution = "self_reference_unresolved"
                remote_id = _stable_remote_id(candidate["protocol"], candidate["identity"])
                if remote_id not in nodes:
                    nodes[remote_id] = {
                        "id": remote_id, "management_ip": None,
                        "reported_names": [candidate["reported_name"]] if candidate["reported_name"] else [],
                        "reported_identity": candidate["identity"],
                        "identity_type": candidate["identity_type"],
                        "identity_state": "unverified_neighbor_claim",
                        "evidence_refs": [],
                    }
            endpoint_ids = tuple(sorted((local_id, remote_id)))
            local_port = candidate["local_interface"] or f"ifIndex:{candidate['local_if_index']}"
            remote_port = candidate["remote_port"]
            # Group protocol evidence by device pair; retain every interface pairing as
            # evidence instead of pretending unlike vendor port labels are identical.
            key = (candidate["protocol"], endpoint_ids[0], endpoint_ids[1], "")
            group = edge_groups.setdefault(key, {
                "id": f"candidate-link:{len(edge_groups) + 1:05d}",
                "protocols": [], "endpoints": list(endpoint_ids),
                "observations": [], "resolution": resolution,
                "confidence": "reported", "verification_state": "unverified",
                "topology_effect": "none_until_operator_review",
            })
            if candidate["protocol"] not in group["protocols"]:
                group["protocols"].append(candidate["protocol"])
            group["observations"].append({
                "local_device_id": local_id,
                "local_interface": local_port,
                "remote_port": remote_port,
                **candidate["evidence_ref"],
                **provenance[candidate["evidence_ref"]["observation_index"]],
            })
            if group["resolution"] != resolution:
                group["resolution"] = "mixed_resolution_requires_review"

    link_candidates = sorted(edge_groups.values(), key=lambda item: item["id"])

    # Surface contradictory neighbour claims without deciding which report is true.
    # Conflicts are scoped to the same protocol and local interface so LLDP/CDP
    # observations and distinct physical interfaces remain independently reviewable.
    conflict_groups: dict[tuple[str, str, int], list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for candidate in link_candidates:
        for evidence in candidate["observations"]:
            table_index = evidence["table_index"]
            local_if_index = table_index[1] if evidence["object_type"] == "network-lldp-neighbor" else table_index[0]
            conflict_groups[(("lldp" if evidence["object_type"] == "network-lldp-neighbor" else "cdp"), evidence["local_device_id"], local_if_index)].append((candidate, evidence))

    observation_conflicts: list[dict[str, Any]] = []
    for (protocol, local_device_id, local_if_index), entries in sorted(conflict_groups.items()):
        remote_ids = sorted({next(endpoint for endpoint in candidate["endpoints"] if endpoint != local_device_id)
                             for candidate, _ in entries})
        if len(remote_ids) > 1:
            conflict = {
                "id": f"conflict:neighbor-identity:{len(observation_conflicts) + 1:05d}",
                "type": "competing_neighbor_identity_on_local_interface",
                "severity": "review_required",
                "protocol": protocol,
                "local_device_id": local_device_id,
                "local_if_index": local_if_index,
                "competing_remote_device_ids": remote_ids,
                "evidence_refs": sorted({
                    (evidence["observation_index"], evidence["row_index"])
                    for _, evidence in entries
                }),
                "description": "The same local interface has observations naming different remote identities; neither claim is selected automatically.",
            }
            conflict["evidence_refs"] = [
                {"observation_index": index, "row_index": row}
                for index, row in conflict["evidence_refs"]
            ]
            observation_conflicts.append(conflict)
            for candidate, _ in entries:
                candidate.setdefault("conflicts", []).append(conflict["id"])

        # Multiple remote-port values for one reported neighbour on one local
        # interface are retained as a contradiction requiring operator review.
        remote_port_groups: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
        for candidate, evidence in entries:
            remote_id = next(endpoint for endpoint in candidate["endpoints"] if endpoint != local_device_id)
            if evidence.get("remote_port"):
                remote_port_groups[remote_id].append((candidate, evidence))
        for remote_id, port_entries in sorted(remote_port_groups.items()):
            ports = sorted({evidence["remote_port"].strip().casefold()
                            for _, evidence in port_entries if evidence["remote_port"].strip()})
            if len(ports) > 1:
                conflict = {
                    "id": f"conflict:remote-port:{len(observation_conflicts) + 1:05d}",
                    "type": "inconsistent_remote_interface_claim",
                    "severity": "review_required",
                    "protocol": protocol,
                    "local_device_id": local_device_id,
                    "local_if_index": local_if_index,
                    "remote_device_id": remote_id,
                    "reported_remote_ports": sorted({
                        evidence["remote_port"].strip()
                        for _, evidence in port_entries if evidence["remote_port"].strip()
                    }, key=str.casefold),
                    "evidence_refs": [
                        {"observation_index": index, "row_index": row}
                        for index, row in sorted({
                            (evidence["observation_index"], evidence["row_index"])
                            for _, evidence in port_entries
                        })
                    ],
                    "description": "Repeated observations disagree about the remote port reached through this local interface.",
                }
                observation_conflicts.append(conflict)
                for candidate, _ in port_entries:
                    candidate.setdefault("conflicts", []).append(conflict["id"])

    for candidate in link_candidates:
        candidate["conflicts"] = sorted(set(candidate.get("conflicts", [])))
        candidate["conflict_state"] = "detected_requires_review" if candidate["conflicts"] else "none_detected"
    for candidate in link_candidates:
        candidate["protocols"].sort()
        policy_decisions = []
        for evidence in candidate["observations"]:
            object_type = evidence["object_type"]
            policy_source = ("lldp" if object_type == "network-lldp-neighbor"
                             else "cdp" if object_type == "network-cdp-neighbor" else "snmp")
            selected_policy = policy_document["policies"][policy_source]
            factors = selected_policy["decay_factors"]
            if reference_timestamp is None:
                freshness_state = "not_assessed"
                age_seconds = None
                decay_factor = 1.0
                reason = "reference_time_not_supplied"
            else:
                observed_timestamp = datetime.fromisoformat(evidence["observed_at"])
                age_seconds = (reference_timestamp - observed_timestamp).total_seconds()
                if age_seconds < 0:
                    freshness_state = "future_timestamp"
                    reason = "observation_timestamp_after_reference_time"
                elif age_seconds <= selected_policy["fresh_max_age_seconds"]:
                    freshness_state = "fresh"
                    reason = "age_within_fresh_threshold"
                elif age_seconds <= selected_policy["ageing_max_age_seconds"]:
                    freshness_state = "ageing"
                    reason = "age_within_ageing_threshold"
                else:
                    freshness_state = "stale"
                    reason = "age_exceeds_ageing_threshold"
                decay_factor = factors[freshness_state]
            evidence["freshness_state"] = freshness_state
            evidence["age_seconds"] = round(age_seconds, 3) if age_seconds is not None else None
            evidence["confidence_decay_factor"] = decay_factor
            evidence["freshness_policy_source"] = policy_source
            evidence["freshness_policy_id"] = policy_id
            evidence["freshness_policy_version"] = 1
            evidence["freshness_decision_reason"] = reason
            policy_decisions.append({
                "observation_index": evidence["observation_index"],
                "policy_source": policy_source,
                "policy_id": policy_id,
                "policy_version": 1,
                "freshness_state": freshness_state,
                "age_seconds": evidence["age_seconds"],
                "decay_factor": decay_factor,
                "reason": reason,
            })
        candidate_freshness = [item["freshness_state"] for item in candidate["observations"]]
        if reference_timestamp is None:
            freshness_state = "not_assessed"
        elif "future_timestamp" in candidate_freshness:
            freshness_state = "future_timestamp"
        elif "stale" in candidate_freshness:
            freshness_state = "stale"
        elif "ageing" in candidate_freshness:
            freshness_state = "ageing"
        else:
            freshness_state = "fresh"
        decay_factor = min(item["confidence_decay_factor"] for item in candidate["observations"])
        candidate["evidence_summary"] = {
            "observation_count": len(candidate["observations"]),
            "protocol_count": len(candidate["protocols"]),
            "latest_observed_at": max(item["observed_at"] for item in candidate["observations"]),
            "earliest_observed_at": min(item["observed_at"] for item in candidate["observations"]),
            "reported_only": all(item["confidence"] == "reported" and item["verification_state"] == "unverified" for item in candidate["observations"]),
            "confidence_assessment": (
                "moderate" if (
                    (0.6 if candidate["resolution"] == "matched_unique_reported_name"
                     and len(candidate["observations"]) >= 2 and not candidate["conflicts"] else 0.35)
                    * decay_factor
                ) >= 0.45 else "low"
            ),
            "confidence_index": round(
                (0.25 if candidate["conflicts"] else
                 0.6 if candidate["resolution"] == "matched_unique_reported_name"
                 and len(candidate["observations"]) >= 2 else 0.35) * decay_factor, 3
            ),
            "confidence_index_is_probability": False,
            "confidence_decay_factor": decay_factor,
            "freshness_state": freshness_state,
            "freshness_assessed": reference_timestamp is not None,
            "oldest_age_seconds": max((item["age_seconds"] for item in candidate["observations"] if item["age_seconds"] is not None), default=None),
            "freshness_policy_id": policy_id,
            "freshness_policy_version": 1,
            "freshness_policy_decisions": policy_decisions,
            "confidence_basis": (
                ["conflicting observations require reviewer resolution"] if candidate["conflicts"] else
                ["unique reported-name match", "multiple timestamped neighbour observations"]
                if candidate["resolution"] == "matched_unique_reported_name"
                and len(candidate["observations"]) >= 2 else
                ["identity unresolved or only one neighbour observation"]
            ) + (["observation freshness reduces confidence; freshness is not link-state evidence"]
                 if reference_timestamp is not None and decay_factor < 1.0 else []),
            "not_verified": True,
        }
        candidate["observations"].sort(
            key=lambda item: (item["observation_index"], item["row_index"])
        )
    for node in nodes.values():
        node["evidence_refs"] = sorted(set(node.get("evidence_refs", [])))

    # IF-MIB and system-identity records are SNMP evidence too. They are
    # retained on device provenance rather than link candidates, but receive
    # the same deterministic, source-specific policy audit.
    for node in nodes.values():
        decisions = []
        for record in node.get("provenance", []):
            if record["object_type"] in {"network-lldp-neighbor", "network-cdp-neighbor"}:
                continue
            selected_policy = policy_document["policies"]["snmp"]
            if reference_timestamp is None:
                state, age_seconds, factor = "not_assessed", None, 1.0
                reason = "reference_time_not_supplied"
            else:
                observed_timestamp = datetime.fromisoformat(record["observed_at"])
                age_seconds = (reference_timestamp - observed_timestamp).total_seconds()
                if age_seconds < 0:
                    state, reason = "future_timestamp", "observation_timestamp_after_reference_time"
                elif age_seconds <= selected_policy["fresh_max_age_seconds"]:
                    state, reason = "fresh", "age_within_fresh_threshold"
                elif age_seconds <= selected_policy["ageing_max_age_seconds"]:
                    state, reason = "ageing", "age_within_ageing_threshold"
                else:
                    state, reason = "stale", "age_exceeds_ageing_threshold"
                factor = selected_policy["decay_factors"][state]
            record.update({
                "freshness_state": state,
                "age_seconds": round(age_seconds, 3) if age_seconds is not None else None,
                "confidence_decay_factor": factor,
                "freshness_policy_source": "snmp",
                "freshness_policy_id": policy_id,
                "freshness_policy_version": 1,
                "freshness_decision_reason": reason,
            })
            decisions.append({
                "observation_index": record["observation_index"],
                "policy_source": "snmp", "policy_id": policy_id, "policy_version": 1,
                "freshness_state": state,
                "age_seconds": record["age_seconds"], "decay_factor": factor,
                "reason": reason,
            })
        if decisions:
            node["freshness_policy_decisions"] = decisions

    return {
        "schema_version": 1,
        "mode": "observation-correlation-proposal",
        "reference_time": reference_timestamp.isoformat() if reference_timestamp is not None else None,
        "freshness_policy": policy_document,
        "freshness_policy_id": policy_id,
        "freshness_policy_version": 1,
        "source_observation_count": evidence_count,
        "device_node_count": sum(1 for node in nodes.values() if node["management_ip"]),
        "unresolved_neighbor_node_count": sum(1 for node in nodes.values() if not node["management_ip"]),
        "neighbor_row_count": neighbor_count,
        "neighbor_rows_without_identity": rejected_count,
        "candidate_link_count": len(link_candidates),
        "observation_conflict_count": len(observation_conflicts),
        "observation_conflicts": observation_conflicts,
        "nodes": [nodes[key] for key in sorted(nodes)],
        "link_candidates": link_candidates,
        "readiness": {
            "ready_for_authoritative_inventory": False,
            "ready_for_network_topology_simulation": False,
            "reason": "Neighbour claims remain unverified; link latency and capacity are not measured by these observations.",
            "required_review": [
                "Resolve each remote identity against an institution-approved inventory or independent evidence.",
                "Resolve every detected observation conflict before approving an affected connection.",
                "Confirm both link endpoints and local/remote interface identifiers.",
                "Measure or obtain approved latency and capacity values before creating simulation links.",
                "Record reviewer, evidence source, timestamp, and approval outside this proposal.",
            ],
        },
        "safety": {
            "network_io_performed": False,
            "device_configuration_changed": False,
            "inventory_mutated": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="netopps-correlate",
        description="Correlate saved SNMPv3 observations into reviewable, unverified topology candidates.",
    )
    parser.add_argument("file", type=Path, help="JSON bundle with schema_version 1 and observations array")
    parser.add_argument("--output", type=Path, help="optional JSON output path")
    parser.add_argument("--reference-time", help="explicit timezone-aware ISO-8601 time used for evidence freshness assessment; omitted means freshness is not assessed")
    parser.add_argument("--freshness-policy", type=Path, help="optional JSON policy file defining independent LLDP, CDP, and SNMP freshness thresholds")
    args = parser.parse_args()
    try:
        with args.file.open("rb") as handle:
            raw = handle.read(_MAX_INPUT_BYTES + 1)
        if len(raw) > _MAX_INPUT_BYTES:
            raise CorrelationError(f"input exceeds {_MAX_INPUT_BYTES}-byte safety limit")
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        policy = None
        if args.freshness_policy:
            with args.freshness_policy.open("rb") as handle:
                policy_raw = handle.read(_MAX_INPUT_BYTES + 1)
            if len(policy_raw) > _MAX_INPUT_BYTES:
                raise CorrelationError(f"freshness policy exceeds {_MAX_INPUT_BYTES}-byte safety limit")
            policy = json.loads(policy_raw.decode("utf-8"), object_pairs_hook=_unique_object)
        report = correlate_observations(
            document, reference_time=args.reference_time, freshness_policy=policy
        )
        rendered = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, CorrelationError) as exc:
        parser.error(str(exc))
    return 0


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CorrelationError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


if __name__ == "__main__":
    raise SystemExit(main())

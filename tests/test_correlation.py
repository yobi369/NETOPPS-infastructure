"""Tests for provenance-aware topology observation correlation."""

import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from netopps.correlation import CorrelationError, correlate_observations


def observation(target, object_type, values, index=0):
    return {
        "schema_version": 1,
        "source": "snmpv3",
        "target": target,
        "object_type": object_type,
        "observed_at": "2026-12-02T10:00:00+00:00",
        "confidence": "reported",
        "verification_state": "unverified",
        "values": values,
        "inventory_effect": "none",
    }


class ObservationCorrelationTests(unittest.TestCase):
    def setUp(self):
        self.router_identity = observation(
            "192.168.1.1", "network-device-system-identity",
            {"sysName": "edge-a", "sysDescr": "Router OS", "sysObjectID": "1.3.6.1"},
        )
        self.switch_identity = observation(
            "192.168.1.2", "network-device-system-identity",
            {"sysName": "access-b", "sysDescr": "Switch OS"},
        )
        self.interfaces = observation(
            "192.168.1.1", "network-interface",
            {"interfaces": [
                {"if_index": 7, "description": "GigabitEthernet0/1",
                 "physical_address": "00:11:22:33:44:55",
                 "admin_status": "1", "oper_status": "1"}
            ]},
        )
        self.lldp = observation(
            "192.168.1.1", "network-lldp-neighbor",
            {"protocol": "lldp", "truncated": False, "neighbors": [
                {"table_index": [10, 7, 1], "chassis_id": "00:aa:bb:cc:dd:ee",
                 "system_name": "ACCESS-B", "port_id": "Gi0/24"}
            ]},
        )

    def bundle(self, records):
        return {"schema_version": 1, "observations": records}

    def test_correlates_unique_reported_name_and_preserves_evidence(self):
        result = correlate_observations(self.bundle([
            self.lldp, self.interfaces, self.switch_identity, self.router_identity,
        ]))
        self.assertEqual(result["device_node_count"], 2)
        self.assertEqual(result["candidate_link_count"], 1)
        edge = result["link_candidates"][0]
        self.assertEqual(
            set(edge["endpoints"]), {"device:192.168.1.1", "device:192.168.1.2"}
        )
        self.assertEqual(edge["resolution"], "matched_unique_reported_name")
        self.assertEqual(edge["verification_state"], "unverified")
        self.assertEqual(edge["topology_effect"], "none_until_operator_review")
        router = next(n for n in result["nodes"] if n["id"] == "device:192.168.1.1")
        self.assertEqual(router["interfaces"][0]["description"], "GigabitEthernet0/1")
        self.assertFalse(result["readiness"]["ready_for_authoritative_inventory"])
        self.assertFalse(result["readiness"]["ready_for_network_topology_simulation"])
        self.assertFalse(result["safety"]["network_io_performed"])

    def test_neighbor_without_identity_match_remains_unresolved(self):
        result = correlate_observations(self.bundle([self.lldp, self.router_identity]))
        self.assertEqual(result["unresolved_neighbor_node_count"], 1)
        self.assertEqual(
            result["link_candidates"][0]["resolution"], "unresolved_no_identity_match"
        )
        self.assertIsNone(
            next(n for n in result["nodes"] if n["id"].startswith("neighbor:"))["management_ip"]
        )

    def test_ambiguous_duplicate_names_do_not_merge_devices(self):
        duplicate = observation(
            "192.168.1.3", "network-device-system-identity",
            {"sysName": "access-b"},
        )
        result = correlate_observations(
            self.bundle([self.lldp, self.router_identity, self.switch_identity, duplicate])
        )
        self.assertEqual(result["link_candidates"][0]["resolution"], "unresolved_ambiguous_name")
        self.assertEqual(result["device_node_count"], 3)

    def test_mirrored_observations_are_grouped_as_one_candidate_link(self):
        reverse = observation(
            "192.168.1.2", "network-lldp-neighbor",
            {"protocol": "lldp", "truncated": False, "neighbors": [
                {"table_index": [4, 3, 1], "chassis_id": "00:11:22:33:44:55",
                 "system_name": "edge-a", "port_id": "Gi0/1"}
            ]},
        )
        result = correlate_observations(
            self.bundle([self.lldp, reverse, self.router_identity, self.switch_identity])
        )
        self.assertEqual(result["candidate_link_count"], 1)
        self.assertEqual(len(result["link_candidates"][0]["observations"]), 2)
        assessment = result["link_candidates"][0]["evidence_summary"]
        self.assertEqual(assessment["confidence_assessment"], "moderate")
        self.assertTrue(assessment["not_verified"])
        self.assertEqual(assessment["confidence_basis"], [
            "unique reported-name match", "multiple timestamped neighbour observations"
        ])

    def test_competing_neighbor_identities_on_one_local_interface_are_flagged(self):
        competing = observation(
            "192.168.1.1", "network-lldp-neighbor",
            {"protocol": "lldp", "truncated": False, "neighbors": [
                {"table_index": [11, 7, 1], "chassis_id": "00:ff:ee:dd:cc:bb",
                 "system_name": "unknown-c", "port_id": "Gi0/48"}
            ]},
        )
        result = correlate_observations(self.bundle([self.lldp, competing]))
        self.assertEqual(result["observation_conflict_count"], 1)
        conflict = result["observation_conflicts"][0]
        self.assertEqual(conflict["type"], "competing_neighbor_identity_on_local_interface")
        self.assertEqual(conflict["severity"], "review_required")
        self.assertEqual(len(conflict["competing_remote_device_ids"]), 2)
        self.assertTrue(all(
            candidate["conflict_state"] == "detected_requires_review"
            for candidate in result["link_candidates"]
        ))
        self.assertTrue(all(
            candidate["evidence_summary"]["confidence_assessment"] == "low"
            for candidate in result["link_candidates"]
        ))

    def test_inconsistent_remote_port_claims_are_flagged(self):
        changed_port = copy.deepcopy(self.lldp)
        changed_port["values"]["neighbors"][0]["port_id"] = "Gi0/25"
        changed_port["observed_at"] = "2026-12-02T10:05:00+00:00"
        result = correlate_observations(self.bundle([
            self.lldp, changed_port, self.switch_identity, self.router_identity,
        ]))
        self.assertEqual(result["candidate_link_count"], 1)
        self.assertEqual(result["observation_conflict_count"], 1)
        conflict = result["observation_conflicts"][0]
        self.assertEqual(conflict["type"], "inconsistent_remote_interface_claim")
        self.assertEqual(set(conflict["reported_remote_ports"]), {"Gi0/24", "Gi0/25"})
        candidate = result["link_candidates"][0]
        self.assertEqual(candidate["conflict_state"], "detected_requires_review")
        self.assertEqual(candidate["evidence_summary"]["confidence_assessment"], "low")

    def test_distinct_local_interfaces_are_not_treated_as_conflicts(self):
        second_interface = copy.deepcopy(self.lldp)
        second_interface["values"]["neighbors"][0]["table_index"] = [10, 8, 1]
        result = correlate_observations(self.bundle([self.lldp, second_interface]))
        self.assertEqual(result["observation_conflict_count"], 0)
        self.assertTrue(all(
            candidate["conflict_state"] == "none_detected"
            for candidate in result["link_candidates"]
        ))

    def test_rejects_unknown_object_type_and_non_private_target(self):
        bad = copy.deepcopy(self.router_identity)
        bad["target"] = "8.8.8.8"
        with self.assertRaisesRegex(CorrelationError, "RFC1918 or IPv6 ULA"):
            correlate_observations(self.bundle([bad]))
        bad = copy.deepcopy(self.router_identity)
        bad["object_type"] = "network-device-config"
        with self.assertRaisesRegex(CorrelationError, "unsupported object_type"):
            correlate_observations(self.bundle([bad]))

    def test_rejects_malformed_contract_and_non_boolean_truncation(self):
        bad = copy.deepcopy(self.lldp)
        bad["values"]["truncated"] = 0
        with self.assertRaisesRegex(CorrelationError, "truncation flag"):
            correlate_observations(self.bundle([bad]))
        bad = copy.deepcopy(self.router_identity)
        bad["unexpected"] = True
        with self.assertRaisesRegex(CorrelationError, "observation contract"):
            correlate_observations(self.bundle([bad]))

    def test_candidate_links_preserve_timestamped_observation_provenance(self):
        result = correlate_observations(self.bundle([
            self.lldp, self.interfaces, self.switch_identity, self.router_identity,
        ]))
        edge = result["link_candidates"][0]
        self.assertEqual(edge["evidence_summary"]["observation_count"], 1)
        self.assertEqual(edge["evidence_summary"]["protocol_count"], 1)
        self.assertTrue(edge["evidence_summary"]["reported_only"])
        evidence = edge["observations"][0]
        self.assertEqual(evidence["source"], "snmpv3")
        self.assertEqual(evidence["object_type"], "network-lldp-neighbor")
        self.assertEqual(evidence["confidence"], "reported")
        self.assertEqual(evidence["verification_state"], "unverified")
        self.assertTrue(evidence["observed_at"].endswith("+00:00"))

    def test_rejects_invalid_or_timezone_naive_observation_timestamps(self):
        for timestamp in ("not-a-date", "2026-12-02T10:00:00", None):
            bad = copy.deepcopy(self.router_identity)
            bad["observed_at"] = timestamp
            with (
                self.subTest(timestamp=timestamp),
                self.assertRaisesRegex(CorrelationError, "observed_at"),
            ):
                correlate_observations(self.bundle([bad]))

    def test_rejects_unsupported_provenance_labels(self):
        bad = copy.deepcopy(self.router_identity)
        bad["confidence"] = "guessed"
        with self.assertRaisesRegex(CorrelationError, "confidence"):
            correlate_observations(self.bundle([bad]))
        bad = copy.deepcopy(self.router_identity)
        bad["verification_state"] = "trusted"
        with self.assertRaisesRegex(CorrelationError, "verification_state"):
            correlate_observations(self.bundle([bad]))

    def test_explicit_reference_time_classifies_fresh_ageing_and_stale_evidence(self):
        fresh = copy.deepcopy(self.lldp)
        fresh["observed_at"] = "2026-12-02T09:45:00+00:00"
        ageing = copy.deepcopy(self.lldp)
        ageing["observed_at"] = "2026-12-02T08:00:00+00:00"
        stale = copy.deepcopy(self.lldp)
        stale["observed_at"] = "2026-11-30T08:00:00+00:00"
        reference = "2026-12-02T10:00:00+00:00"

        fresh_result = correlate_observations(self.bundle([fresh]), reference_time=reference)
        fresh_link = fresh_result["link_candidates"][0]
        self.assertEqual(fresh_link["evidence_summary"]["freshness_state"], "fresh")
        self.assertEqual(fresh_link["observations"][0]["age_seconds"], 900)
        self.assertEqual(fresh_link["evidence_summary"]["confidence_decay_factor"], 1.0)

        ageing_result = correlate_observations(self.bundle([ageing]), reference_time=reference)
        ageing_link = ageing_result["link_candidates"][0]
        self.assertEqual(ageing_link["evidence_summary"]["freshness_state"], "ageing")
        self.assertEqual(ageing_link["evidence_summary"]["confidence_decay_factor"], 0.75)

        stale_result = correlate_observations(self.bundle([stale]), reference_time=reference)
        stale_link = stale_result["link_candidates"][0]
        self.assertEqual(stale_link["evidence_summary"]["freshness_state"], "stale")
        self.assertEqual(stale_link["evidence_summary"]["confidence_decay_factor"], 0.4)
        self.assertEqual(stale_link["evidence_summary"]["confidence_assessment"], "low")
        self.assertEqual(stale_link["topology_effect"], "none_until_operator_review")
        self.assertEqual(stale_result["candidate_link_count"], 1)
        self.assertIn("not link-state evidence", " ".join(
            stale_link["evidence_summary"]["confidence_basis"]
        ))

    def test_future_observations_are_flagged_and_decayed_not_rejected(self):
        future = copy.deepcopy(self.lldp)
        future["observed_at"] = "2026-12-02T11:00:00+00:00"
        result = correlate_observations(
            self.bundle([future]), reference_time="2026-12-02T10:00:00+00:00"
        )
        link = result["link_candidates"][0]
        self.assertEqual(link["observations"][0]["freshness_state"], "future_timestamp")
        self.assertEqual(link["observations"][0]["age_seconds"], -3600)
        self.assertEqual(link["evidence_summary"]["confidence_decay_factor"], 0.5)

    def test_freshness_is_not_assessed_without_explicit_reference_time(self):
        result = correlate_observations(self.bundle([self.lldp]))
        summary = result["link_candidates"][0]["evidence_summary"]
        self.assertFalse(summary["freshness_assessed"])
        self.assertEqual(summary["freshness_state"], "not_assessed")
        self.assertIsNone(result["reference_time"])
        self.assertIsNone(summary["oldest_age_seconds"])

    def test_rejects_invalid_or_timezone_naive_reference_time(self):
        for reference in ("not-a-date", "2026-12-02T10:00:00", None):
            if reference is None:
                continue
            with (
                self.subTest(reference=reference),
                self.assertRaisesRegex(CorrelationError, "reference_time"),
            ):
                correlate_observations(self.bundle([self.lldp]), reference_time=reference)

    def test_source_specific_freshness_policies_are_applied_and_audited(self):
        from netopps.correlation import _DEFAULT_FRESHNESS_POLICY
        policy = copy.deepcopy(_DEFAULT_FRESHNESS_POLICY)
        policy["policies"]["lldp"]["fresh_max_age_seconds"] = 300
        policy["policies"]["lldp"]["ageing_max_age_seconds"] = 600
        policy["policies"]["cdp"]["fresh_max_age_seconds"] = 7200
        policy["policies"]["cdp"]["ageing_max_age_seconds"] = 14400
        policy["policies"]["snmp"]["fresh_max_age_seconds"] = 1800
        policy["policies"]["snmp"]["ageing_max_age_seconds"] = 3600
        cdp = observation("192.168.1.1", "network-cdp-neighbor",
            {"protocol": "cdp", "truncated": False, "neighbors": [
                {"table_index": [7, 1], "device_id": "switch-b", "device_port": "Gi0/2"}]})
        cdp["observed_at"] = "2026-12-02T08:30:00+00:00"
        lldp = copy.deepcopy(self.lldp)
        lldp["observed_at"] = "2026-12-02T09:50:00+00:00"
        interface = copy.deepcopy(self.interfaces)
        interface["observed_at"] = "2026-12-02T09:45:00+00:00"
        result = correlate_observations(self.bundle([lldp, cdp, interface]),
            reference_time="2026-12-02T10:00:00+00:00", freshness_policy=policy)
        evidence = [item for link in result["link_candidates"] for item in link["observations"]]
        lldp_item = next(item for item in evidence if item["object_type"] == "network-lldp-neighbor")
        cdp_item = next(item for item in evidence if item["object_type"] == "network-cdp-neighbor")
        self.assertEqual(lldp_item["freshness_policy_source"], "lldp")
        self.assertEqual(lldp_item["freshness_state"], "ageing")
        self.assertEqual(lldp_item["freshness_decision_reason"], "age_within_ageing_threshold")
        self.assertEqual(cdp_item["freshness_policy_source"], "cdp")
        self.assertEqual(cdp_item["freshness_state"], "fresh")
        self.assertEqual(cdp_item["age_seconds"], 5400)
        self.assertEqual(cdp_item["freshness_policy_id"], result["freshness_policy_id"])
        summary = result["link_candidates"][0]["evidence_summary"]
        self.assertEqual(summary["freshness_policy_version"], 1)
        self.assertTrue(summary["freshness_policy_decisions"])
        self.assertEqual(result["freshness_policy"], policy)
        router = next(node for node in result["nodes"] if node["id"] == "device:192.168.1.1")
        snmp_if = next(item for item in router["provenance"] if item["object_type"] == "network-interface")
        self.assertEqual(snmp_if["freshness_policy_source"], "snmp")
        self.assertEqual(snmp_if["freshness_state"], "fresh")
        self.assertTrue(router["freshness_policy_decisions"])
        self.assertFalse(result["safety"]["network_io_performed"])

    def test_source_specific_policy_validation_fails_closed(self):
        from netopps.correlation import _DEFAULT_FRESHNESS_POLICY
        bad = copy.deepcopy(_DEFAULT_FRESHNESS_POLICY)
        bad["policies"]["lldp"]["ageing_max_age_seconds"] = 10
        with self.assertRaisesRegex(CorrelationError, "thresholds"):
            correlate_observations(self.bundle([self.lldp]), freshness_policy=bad)
        bad = copy.deepcopy(_DEFAULT_FRESHNESS_POLICY)
        bad["policies"].pop("cdp")
        with self.assertRaisesRegex(CorrelationError, "exactly lldp, cdp, and snmp"):
            correlate_observations(self.bundle([self.lldp]), freshness_policy=bad)
        bad = copy.deepcopy(_DEFAULT_FRESHNESS_POLICY)
        bad["policies"]["snmp"]["decay_factors"]["stale"] = float("nan")
        with self.assertRaisesRegex(CorrelationError, "finite number"):
            correlate_observations(self.bundle([self.lldp]), freshness_policy=bad)

    def test_policy_audit_identifier_is_deterministic(self):
        from netopps.correlation import _DEFAULT_FRESHNESS_POLICY
        kwargs = {"reference_time": "2026-12-02T10:30:00+00:00",
                  "freshness_policy": copy.deepcopy(_DEFAULT_FRESHNESS_POLICY)}
        first = correlate_observations(self.bundle([self.lldp]), **kwargs)
        second = correlate_observations(self.bundle([self.lldp]), **kwargs)
        self.assertEqual(first["freshness_policy_id"], second["freshness_policy_id"])
        self.assertEqual(first["link_candidates"][0]["evidence_summary"]["freshness_policy_decisions"],
                         second["link_candidates"][0]["evidence_summary"]["freshness_policy_decisions"])
    def test_output_is_deterministic(self):
        bundle = self.bundle([
            self.lldp, self.interfaces, self.switch_identity, self.router_identity,
        ])
        self.assertEqual(correlate_observations(bundle), correlate_observations(bundle))


    def test_rejects_bad_bundle_metadata_and_observation_source(self):
        with self.assertRaisesRegex(CorrelationError, "schema_version"):
            correlate_observations({"schema_version": True, "observations": []})
        with self.assertRaisesRegex(CorrelationError, "observations must be an array"):
            correlate_observations({"schema_version": 1, "observations": {}})
        bad = copy.deepcopy(self.router_identity)
        bad["source"] = "tcp-discovery"
        with self.assertRaisesRegex(CorrelationError, "not a supported SNMPv3"):
            correlate_observations(self.bundle([bad]))
        bad = copy.deepcopy(self.router_identity)
        bad["inventory_effect"] = "promote"
        with self.assertRaisesRegex(CorrelationError, "inventory effect"):
            correlate_observations(self.bundle([bad]))

    def test_rejects_invalid_interface_and_neighbor_rows(self):
        bad_interface = observation(
            "192.168.1.1", "network-interface", {"interfaces": [{"if_index": True}]}
        )
        with self.assertRaisesRegex(CorrelationError, "invalid ifIndex"):
            correlate_observations(self.bundle([bad_interface]))
        bad_neighbor = copy.deepcopy(self.lldp)
        bad_neighbor["values"]["neighbors"][0]["table_index"] = [1, True, 1]
        with self.assertRaisesRegex(CorrelationError, "invalid neighbor table index"):
            correlate_observations(self.bundle([bad_neighbor]))
        bad_neighbor = copy.deepcopy(self.lldp)
        bad_neighbor["values"]["protocol"] = "cdp"
        with self.assertRaisesRegex(CorrelationError, "does not match object_type"):
            correlate_observations(self.bundle([bad_neighbor]))

    def test_missing_neighbor_identity_is_counted_not_promoted(self):
        missing = observation(
            "192.168.1.1", "network-cdp-neighbor",
            {"protocol": "cdp", "truncated": False,
             "neighbors": [{"table_index": [7, 1], "device_id": ""}]},
        )
        result = correlate_observations(self.bundle([missing]))
        self.assertEqual(result["neighbor_rows_without_identity"], 1)
        self.assertEqual(result["candidate_link_count"], 0)

    def test_self_reference_remains_a_separate_unverified_claim(self):
        self_lldp = observation(
            "192.168.1.1", "network-lldp-neighbor",
            {"protocol": "lldp", "truncated": False, "neighbors": [
                {"table_index": [1, 7, 1], "chassis_id": "same-device",
                 "system_name": "edge-a", "port_id": "Gi0/1"}
            ]},
        )
        result = correlate_observations(
            self.bundle([self.router_identity, self_lldp])
        )
        self.assertEqual(result["link_candidates"][0]["resolution"], "self_reference_unresolved")
        endpoints = set(result["link_candidates"][0]["endpoints"])
        node_ids = {node["id"] for node in result["nodes"]}
        self.assertTrue(endpoints.issubset(node_ids))

    def test_cli_writes_json_and_rejects_duplicate_keys(self):
        from netopps.correlation import main

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "observations.json"
            source.write_text(json.dumps(self.bundle([self.router_identity])), encoding="utf-8")
            output = io.StringIO()
            with patch.object(sys, "argv", ["netopps-correlate", str(source)]), redirect_stdout(output):
                self.assertEqual(main(), 0)
            self.assertEqual(json.loads(output.getvalue())["device_node_count"], 1)

            source.write_text('{"schema_version":1,"schema_version":1,"observations":[]}', encoding="utf-8")
            with (
                patch.object(sys, "argv", ["netopps-correlate", str(source)]),
                self.assertRaises(SystemExit),
            ):
                main()


if __name__ == "__main__":
    unittest.main()

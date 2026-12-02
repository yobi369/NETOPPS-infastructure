"""Tests for provenance-aware topology observation correlation."""

import copy
import unittest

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

    def test_output_is_deterministic(self):
        bundle = self.bundle([
            self.lldp, self.interfaces, self.switch_identity, self.router_identity,
        ])
        self.assertEqual(correlate_observations(bundle), correlate_observations(bundle))


if __name__ == "__main__":
    unittest.main()

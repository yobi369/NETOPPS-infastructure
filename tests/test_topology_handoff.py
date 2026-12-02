"""End-to-end contract tests for observation-to-simulation handoff."""

import json
import unittest
from pathlib import Path

from netopps.correlation import correlate_observations
from netopps.topology import NetworkTopology, TopologyError

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "examples" / "observation-bundle-synthetic.json"
REVIEWED = ROOT / "examples" / "synthetic-reviewed-topology.json"


class TopologyHandoffTests(unittest.TestCase):
    def setUp(self):
        self.bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
        self.reviewed = json.loads(REVIEWED.read_text(encoding="utf-8"))
        self.proposal = correlate_observations(self.bundle)

    def test_synthetic_bundle_generates_reviewable_candidate(self):
        self.assertEqual(self.proposal["device_node_count"], 2)
        self.assertEqual(self.proposal["candidate_link_count"], 1)
        self.assertEqual(self.proposal["link_candidates"][0]["protocols"], ["lldp"])
        self.assertEqual(len(self.proposal["link_candidates"][0]["observations"]), 2)
        self.assertFalse(self.proposal["readiness"]["ready_for_network_topology_simulation"])
        self.assertFalse(self.proposal["safety"]["inventory_mutated"])

    def test_only_separately_reviewed_topology_enters_simulation_engine(self):
        topology = NetworkTopology.from_dict(self.reviewed)
        self.assertEqual(set(topology.node_ids), {"lab-edge-a", "lab-access-b"})
        self.assertEqual(topology.link_ids, ("lab-edge-a-to-access-b",))
        route = topology.shortest_path("lab-edge-a", "lab-access-b")
        self.assertIsNotNone(route)
        self.assertEqual(route["links"], ["lab-edge-a-to-access-b"])
        self.assertFalse(self.proposal["readiness"]["ready_for_authoritative_inventory"])

    def test_missing_link_metrics_are_rejected_by_simulation_contract(self):
        incomplete = json.loads(json.dumps(self.reviewed))
        del incomplete["links"][0]["latency_ms"]
        with self.assertRaisesRegex(TopologyError, "latency_ms"):
            NetworkTopology.from_dict(incomplete)
        incomplete = json.loads(json.dumps(self.reviewed))
        del incomplete["links"][0]["capacity_mbps"]
        with self.assertRaisesRegex(TopologyError, "capacity_mbps"):
            NetworkTopology.from_dict(incomplete)

    def test_reviewed_topology_references_only_observed_device_candidates(self):
        candidate_ids = {node["id"] for node in self.proposal["nodes"] if node["management_ip"]}
        reviewed_ids = {node["id"] for node in self.reviewed["nodes"]}
        self.assertEqual(candidate_ids, {"device:192.168.50.1", "device:192.168.50.2"})
        self.assertEqual(reviewed_ids, {"lab-edge-a", "lab-access-b"})
        self.assertEqual(len(self.proposal["nodes"]), 2)


    def test_malformed_topology_documents_are_rejected(self):
        cases = []

        non_object = []
        cases.append((non_object, "topology must be an object"))

        unknown_property = json.loads(json.dumps(self.reviewed))
        unknown_property["unexpected"] = True
        cases.append((unknown_property, "unknown topology properties"))

        boolean_version = json.loads(json.dumps(self.reviewed))
        boolean_version["schema_version"] = True
        cases.append((boolean_version, "schema_version"))

        duplicate_nodes = json.loads(json.dumps(self.reviewed))
        duplicate_nodes["nodes"].append(dict(duplicate_nodes["nodes"][0]))
        cases.append((duplicate_nodes, "duplicate node id"))

        duplicate_links = json.loads(json.dumps(self.reviewed))
        duplicate_links["links"].append(dict(duplicate_links["links"][0]))
        cases.append((duplicate_links, "duplicate link id"))

        self_link = json.loads(json.dumps(self.reviewed))
        self_link["links"][0]["target"] = self_link["links"][0]["source"]
        cases.append((self_link, "cannot connect a node to itself"))

        unknown_endpoint = json.loads(json.dumps(self.reviewed))
        unknown_endpoint["links"][0]["target"] = "missing-node"
        cases.append((unknown_endpoint, "unknown node"))

        boolean_latency = json.loads(json.dumps(self.reviewed))
        boolean_latency["links"][0]["latency_ms"] = True
        cases.append((boolean_latency, "latency_ms"))

        non_finite_latency = json.loads(json.dumps(self.reviewed))
        non_finite_latency["links"][0]["latency_ms"] = float("nan")
        cases.append((non_finite_latency, "latency_ms"))

        infinite_latency = json.loads(json.dumps(self.reviewed))
        infinite_latency["links"][0]["latency_ms"] = float("inf")
        cases.append((infinite_latency, "latency_ms"))

        negative_latency = json.loads(json.dumps(self.reviewed))
        negative_latency["links"][0]["latency_ms"] = -0.01
        cases.append((negative_latency, "latency_ms"))

        boolean_capacity = json.loads(json.dumps(self.reviewed))
        boolean_capacity["links"][0]["capacity_mbps"] = False
        cases.append((boolean_capacity, "capacity_mbps"))

        zero_capacity = json.loads(json.dumps(self.reviewed))
        zero_capacity["links"][0]["capacity_mbps"] = 0
        cases.append((zero_capacity, "capacity_mbps"))

        infinite_capacity = json.loads(json.dumps(self.reviewed))
        infinite_capacity["links"][0]["capacity_mbps"] = float("inf")
        cases.append((infinite_capacity, "capacity_mbps"))

        invalid_enabled = json.loads(json.dumps(self.reviewed))
        invalid_enabled["links"][0]["enabled"] = "yes"
        cases.append((invalid_enabled, "enabled"))

        for document, message in cases:
            with self.subTest(message=message, document=document):
                with self.assertRaisesRegex(TopologyError, message):
                    NetworkTopology.from_dict(document)

    def test_missing_and_malformed_node_and_link_arrays_are_rejected(self):
        for document in (
            {"schema_version": 1, "nodes": None, "links": []},
            {"schema_version": 1, "nodes": [], "links": {}},
            {"schema_version": 1, "nodes": ["not-an-object"], "links": []},
            {"schema_version": 1, "nodes": [{"id": "  "}], "links": []},
            {"schema_version": 1, "nodes": [{"id": "n", "role": 7}], "links": []},
        ):
            with self.subTest(document=document):
                with self.assertRaises(TopologyError):
                    NetworkTopology.from_dict(document)


if __name__ == "__main__":
    unittest.main()

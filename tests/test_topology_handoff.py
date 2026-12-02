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


if __name__ == "__main__":
    unittest.main()

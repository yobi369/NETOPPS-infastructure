import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXPLORER = ROOT / "showcase" / "topology" / "index.html"


class TopologyExplorerContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = EXPLORER.read_text(encoding="utf-8")

    def test_page_accepts_correlation_proposals_and_bounds_file_size(self):
        self.assertIn("observation-correlation-proposal", self.html)
        self.assertIn("5*1024*1024", self.html)
        self.assertIn("link_candidates", self.html)
        self.assertIn("management_ip", self.html)

    def test_candidate_review_and_simulation_export_gates_exist(self):
        for required in (
            "reviewerReady()", "endpointReady(", "local_interface",
            "remote_interface", "latency_ms", "capacity_mbps",
            'decide(l,"approved")',
            'decide(l,"rejected")',
            "netopps-reviewed-topology.json",
            "netopps-topology-review-audit.json",
        ):
            self.assertIn(required, self.html)

    def test_device_reported_values_are_not_inserted_as_html(self):
        self.assertIn("textContent", self.html)
        self.assertNotIn(".innerHTML", self.html)

    def test_viewer_does_not_upload_or_persist_topology_data(self):
        for forbidden in ("fetch(", "XMLHttpRequest", "localStorage", "sessionStorage"):
            self.assertNotIn(forbidden, self.html)

    def test_observation_conflicts_are_visible_and_block_export_until_resolved(self):
        for required in (
            'id="conflicts"', 'function renderConflicts()',
            'conflict_resolutions:state.conflictResolutions',
            'observation conflicts require explicit resolution',
            'minimum 12 characters', 'reject_candidates',
            'event_type:"observation_conflict_resolution"',
        ):
            self.assertIn(required, self.html)

    def test_evidence_freshness_is_visible_without_implying_disconnection(self):
        for required in (
            "Evidence freshness:", "freshnessLabel.toUpperCase()", "NOT ASSESSED",
            "this does not mean the link is disconnected",
            "explicit --reference-time",
        ):
            self.assertIn(required, self.html)

    def test_export_uses_existing_simulation_topology_contract(self):
        self.assertIn("schema_version:1,nodes:nodes,links:links", self.html)
        self.assertIn("enabled:true", self.html)


if __name__ == "__main__":
    unittest.main()

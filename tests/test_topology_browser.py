"""Real Chromium coverage for the local topology review and simulation handoff."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import partial

from playwright.sync_api import sync_playwright

from netopps.correlation import correlate_observations
from netopps.topology import NetworkTopology

ROOT = Path(__file__).resolve().parents[1]
EXPLORER = "/showcase/topology/"
BUNDLE = ROOT / "examples" / "observation-bundle-synthetic.json"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


class TopologyBrowserHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        handler = partial(QuietHandler, directory=str(ROOT))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.server_thread.join(timeout=5)

    def test_browser_review_exports_valid_simulation_topology_and_audit(self) -> None:
        proposal = correlate_observations(
            json.loads(BUNDLE.read_text(encoding="utf-8"))
        )
        self.assertEqual(len(proposal["link_candidates"]), 1)
        with TemporaryDirectory() as temp_dir:
            proposal_path = Path(temp_dir) / "proposal.json"
            proposal_path.write_text(json.dumps(proposal), encoding="utf-8")
            topology_path = Path(temp_dir) / "reviewed-topology.json"
            audit_path = Path(temp_dir) / "review-audit.json"
            requested_urls: list[str] = []

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(accept_downloads=True)
                page.on("request", lambda request: requested_urls.append(request.url))
                page.goto(self.base_url + EXPLORER, wait_until="networkidle")
                page.locator("#file").set_input_files(str(proposal_path))
                self.assertTrue(page.locator("#workspace").is_visible())
                self.assertIn("Proposal loaded locally", page.locator("#message").inner_text())

                page.locator("#reviewer").fill("NETOPPS Browser Test Reviewer")
                page.locator("#authref").fill("TEST-CHANGE-2026-001")
                page.locator("#attest").check()

                device_cards = page.locator("#nodes article")
                self.assertEqual(device_cards.count(), 2)
                for index in range(device_cards.count()):
                    device_cards.nth(index).locator('input[type="checkbox"]').check()

                link_card = page.locator("#links article").first
                fields = link_card.locator(".rowfields input")
                self.assertEqual(fields.count(), 4)
                fields.nth(0).fill("GigabitEthernet0/1")
                fields.nth(1).fill("GigabitEthernet0/3")
                fields.nth(2).fill("1.25")
                fields.nth(3).fill("1000")
                approve = link_card.get_by_role("button", name="Approve connection")
                self.assertTrue(approve.is_enabled())
                approve.click()

                self.assertTrue(page.locator("#exportTopology").is_enabled())
                self.assertTrue(page.locator("#exportAudit").is_enabled())

                with page.expect_download() as download_info:
                    page.locator("#exportTopology").click()
                download_info.value.save_as(str(topology_path))

                with page.expect_download() as download_info:
                    page.locator("#exportAudit").click()
                download_info.value.save_as(str(audit_path))
                browser.close()

            self.assertTrue(all(url.startswith(self.base_url) for url in requested_urls))
            exported_topology = json.loads(topology_path.read_text(encoding="utf-8"))
            topology = NetworkTopology.from_dict(exported_topology)
            self.assertEqual(len(topology.node_ids), 2)
            self.assertEqual(len(topology.link_ids), 1)
            route = topology.shortest_path(*topology.node_ids)
            self.assertIsNotNone(route)
            self.assertEqual(route["links"], list(topology.link_ids))

            exported_audit = json.loads(audit_path.read_text(encoding="utf-8"))
            self.assertEqual(
                exported_audit["artifact_type"], "netopps-topology-review-audit"
            )
            self.assertEqual(exported_audit["reviewer"], "NETOPPS Browser Test Reviewer")
            self.assertEqual(exported_audit["authority_reference"], "TEST-CHANGE-2026-001")
            self.assertTrue(exported_audit["attestation_recorded"])
            self.assertEqual(len(exported_audit["review_events"]), 1)
            self.assertEqual(exported_audit["review_events"][0]["decision"], "approved")


if __name__ == "__main__":
    unittest.main()

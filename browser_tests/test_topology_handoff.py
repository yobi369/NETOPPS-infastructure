"""Real Chromium coverage for the local topology review and simulation handoff."""

from __future__ import annotations

import json
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from netopps.correlation import correlate_observations
from netopps.topology import NetworkTopology

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "examples" / "observation-bundle-synthetic.json"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


class TopologyBrowserHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        handler = partial(QuietHandler, directory=str(ROOT))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"
        deployed_url = os.environ.get("NETOPPS_TOPOLOGY_URL", "").strip()
        if deployed_url:
            parsed = urlsplit(deployed_url)
            if (
                parsed.scheme != "https"
                or parsed.hostname != "netopps.vercel.app"
                or parsed.path.rstrip("/") != "/topology"
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    "NETOPPS_TOPOLOGY_URL must be "
                    "https://netopps.vercel.app/topology/"
                )
            cls.topology_url = deployed_url.rstrip("/") + "/"
            cls.expected_origin = "https://netopps.vercel.app"
        else:
            cls.topology_url = cls.base_url + "/showcase/topology/"
            cls.expected_origin = cls.base_url

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def test_review_exports_simulation_topology_and_audit(self) -> None:
        proposal = correlate_observations(json.loads(BUNDLE.read_text(encoding="utf-8")))
        self.assertEqual(len(proposal["link_candidates"]), 1)
        rejected_candidate = json.loads(json.dumps(proposal["link_candidates"][0]))
        rejected_candidate["id"] = "candidate-link-rejected"
        pending_candidate = json.loads(json.dumps(proposal["link_candidates"][0]))
        pending_candidate["id"] = "candidate-link-pending"
        proposal["link_candidates"].extend([rejected_candidate, pending_candidate])
        with TemporaryDirectory() as temp:
            proposal_file = Path(temp) / "proposal.json"
            topology_file = Path(temp) / "topology.json"
            audit_file = Path(temp) / "audit.json"
            proposal_file.write_text(json.dumps(proposal), encoding="utf-8")
            requests: list[str] = []

            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(accept_downloads=True)
                page.on("request", lambda request: requests.append(request.url))
                page.goto(self.topology_url, wait_until="networkidle")
                page.locator("#file").set_input_files(str(proposal_file))
                self.assertTrue(page.locator("#workspace").is_visible())

                page.locator("#reviewer").fill("NETOPPS Browser Test Reviewer")
                page.locator("#authref").fill("TEST-CHANGE-2026-001")
                page.locator("#attest").check()
                cards = page.locator("#nodes article")
                self.assertEqual(cards.count(), 2)
                for index in range(cards.count()):
                    checkbox = cards.nth(index).locator("label.checkline input[type='checkbox']")
                    checkbox.check()
                    self.assertTrue(checkbox.is_checked(), f"Device card {index} was not included")
                self.assertEqual(
                    page.locator("#metrics .metric strong").nth(1).inner_text(),
                    "2",
                    "Both discovered devices must be included before link review",
                )

                # A neighbour claim may remain unresolved even when both devices
                # are present. Explicitly map each such claim before link approval.
                unresolved_cards = page.locator("#unresolved article")
                for index in range(unresolved_cards.count()):
                    card = unresolved_cards.nth(index)
                    reported = card.locator("p").first.inner_text()
                    identity = reported.split(": ", 1)[-1].strip().casefold()
                    selector = card.locator("select")
                    options = selector.locator("option").all_text_contents()
                    matching = next(
                        (option for option in options if identity and
                         identity in option.casefold()),
                        None,
                    )
                    if matching is None:
                        available = [option for option in options if option.strip()]
                        self.assertEqual(len(available), 2)
                        matching = available[0]
                    selector.select_option(label=matching)

                link = page.locator("#links article").first
                fields = link.locator(".rowfields input")
                self.assertEqual(fields.count(), 4)
                for field, value in zip(
                    [fields.nth(i) for i in range(4)],
                    ["GigabitEthernet0/1", "GigabitEthernet0/3", "1.25", "1000"],
                ):
                    field.fill(value)
                approve = link.get_by_role("button", name="Approve connection")
                self.assertTrue(
                    approve.is_enabled(),
                    "Approval stayed disabled. Link card: "
                    + link.inner_text()
                    + " | reviewer: " + page.locator("#reviewStatus").inner_text()
                    + " | included nodes: "
                    + " ; ".join(
                        cards.nth(i).inner_text()
                        for i in range(cards.count())
                    )
                    + " | unresolved: "
                    + " ; ".join(
                        unresolved_cards.nth(i).inner_text()
                        for i in range(unresolved_cards.count())
                    )
                    + " | field values: "
                    + repr(fields.evaluate_all("(els) => els.map((e) => e.value)"))
                )
                approve.click()
                link_cards = page.locator("#links article")
                self.assertEqual(link_cards.count(), 3)
                rejected_card = link_cards.nth(1)
                rejected_card.get_by_role("button", name="Reject candidate").click()
                # The third candidate remains pending and must not leak into export.
                self.assertTrue(page.locator("#exportTopology").is_enabled())
                self.assertTrue(page.locator("#exportAudit").is_enabled())

                with page.expect_download() as download:
                    page.locator("#exportTopology").click()
                download.value.save_as(str(topology_file))
                with page.expect_download() as download:
                    page.locator("#exportAudit").click()
                download.value.save_as(str(audit_file))
                browser.close()

            self.assertTrue(requests)
            self.assertTrue(all(url.startswith(self.expected_origin) for url in requests))
            topology_data = json.loads(topology_file.read_text(encoding="utf-8"))
            topology = NetworkTopology.from_dict(topology_data)
            self.assertEqual(len(topology.node_ids), 2)
            self.assertEqual(len(topology.link_ids), 1)
            self.assertNotIn("candidate-link-rejected", topology.link_ids)
            self.assertNotIn("candidate-link-pending", topology.link_ids)
            route = topology.shortest_path(*topology.node_ids)
            self.assertIsNotNone(route)
            self.assertEqual(route["links"], list(topology.link_ids))

            audit = json.loads(audit_file.read_text(encoding="utf-8"))
            self.assertEqual(audit["artifact_type"], "netopps-topology-review-audit")
            self.assertEqual(audit["reviewer"], "NETOPPS Browser Test Reviewer")
            self.assertEqual(audit["authority_reference"], "TEST-CHANGE-2026-001")
            self.assertTrue(audit["attestation_recorded"])
            self.assertEqual(len(audit["review_events"]), 2)
            self.assertEqual(audit["review_events"][0]["decision"], "approved")
            self.assertEqual(audit["review_events"][1]["decision"], "rejected")
            self.assertEqual(audit["link_decisions"]["candidate-link-rejected"], "rejected")
            self.assertNotIn("candidate-link-pending", audit["link_decisions"])

            # The audit event stream and decision index must agree exactly.
            # This detects missing, duplicate, or contradictory review records.
            events = audit["review_events"]
            decisions = audit["link_decisions"]
            self.assertEqual(len(events), len(decisions))
            event_decisions = {}
            for event in events:
                candidate_id = event["candidate_link_id"]
                self.assertNotIn(candidate_id, event_decisions)
                event_decisions[candidate_id] = event["decision"]
                self.assertEqual(event["reviewer"], audit["reviewer"])
                self.assertEqual(event["authority_reference"], audit["authority_reference"])
                self.assertEqual(len(event["endpoints"]), 2)
                self.assertTrue(event["endpoints"][0])
                self.assertTrue(event["endpoints"][1])
                self.assertIsInstance(event["evidence"], list)
                self.assertTrue(event["evidence"])
                self.assertTrue(event["recorded_at"])
            self.assertEqual(event_decisions, decisions)
            self.assertEqual(
                {event["decision"] for event in events},
                {"approved", "rejected"},
            )


    def test_conflicts_block_approval_until_reviewer_resolution(self) -> None:
        proposal = correlate_observations(json.loads(BUNDLE.read_text(encoding="utf-8")))
        candidate = proposal["link_candidates"][0]
        conflict_id = "conflict:test:00001"
        candidate["conflicts"] = [conflict_id]
        candidate["conflict_state"] = "detected_requires_review"
        proposal["observation_conflicts"] = [{
            "id": conflict_id,
            "type": "inconsistent_remote_interface_claim",
            "severity": "review_required",
            "protocol": "lldp",
            "local_device_id": candidate["endpoints"][0],
            "local_if_index": 7,
            "reported_remote_ports": ["Gi0/24", "Gi0/25"],
            "evidence_refs": [{"observation_index": 0, "row_index": 0}],
            "description": "Repeated observations disagree about the remote port.",
        }]
        with TemporaryDirectory() as temp:
            proposal_file = Path(temp) / "proposal.json"
            audit_file = Path(temp) / "audit.json"
            proposal_file.write_text(json.dumps(proposal), encoding="utf-8")
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(accept_downloads=True)
                page.goto(self.topology_url, wait_until="networkidle")
                page.locator("#file").set_input_files(str(proposal_file))
                page.locator("#reviewer").fill("Conflict Review Tester")
                page.locator("#authref").fill("TEST-CONFLICT-001")
                page.locator("#attest").check()
                for checkbox in page.locator("#nodes label.checkline input").all():
                    checkbox.check()
                for card in page.locator("#unresolved article").all():
                    reported = card.locator("p").first.inner_text()
                    identity = reported.split(": ", 1)[-1].strip().casefold()
                    selector = card.locator("select")
                    options = selector.locator("option").all_text_contents()
                    matching = next(
                        (option for option in options if identity and identity in option.casefold()),
                        None,
                    )
                    if matching is None:
                        available = [option for option in options if option.strip()]
                        self.assertTrue(available, "Expected a candidate device to map the unresolved claim")
                        matching = available[0]
                    selector.select_option(label=matching)
                link = page.locator("#links article").first
                fields = link.locator(".rowfields input")
                for field, value in zip(
                    [fields.nth(i) for i in range(4)],
                    ["GigabitEthernet0/1", "Gi0/24", "1.0", "1000"],
                ):
                    field.fill(value)
                approve = link.get_by_role("button", name="Approve connection")
                self.assertFalse(approve.is_enabled(), "A conflicted candidate must not be approvable")
                self.assertIn("conflict", link.inner_text().casefold())
                conflict = page.locator("#conflicts article").first
                self.assertIn("Gi0/25", conflict.inner_text())
                conflict.locator("select").select_option("keep_candidate")
                conflict.locator("input").fill(
                    "Reviewed source rows; selected the corroborated remote interface."
                )
                conflict.get_by_role("button", name="Record conflict resolution").click()
                approve = page.locator("#links article").first.get_by_role(
                    "button", name="Approve connection"
                )
                self.assertTrue(approve.is_enabled(), "Explicit resolution should unblock review")
                approve.click()
                self.assertTrue(page.locator("#exportTopology").is_enabled())
                with page.expect_download() as download:
                    page.locator("#exportAudit").click()
                download.value.save_as(str(audit_file))
                browser.close()
            audit = json.loads(audit_file.read_text(encoding="utf-8"))
            self.assertIn(conflict_id, audit["conflict_resolutions"])
            self.assertEqual(
                audit["conflict_resolutions"][conflict_id]["decision"],
                "keep_candidate",
            )
            self.assertTrue(
                any(event.get("event_type") == "observation_conflict_resolution"
                    for event in audit["review_events"])
            )


    def test_stale_evidence_is_flagged_but_candidate_is_not_removed(self) -> None:
        proposal = correlate_observations(
            json.loads(BUNDLE.read_text(encoding="utf-8")),
            reference_time="2026-12-06T10:00:00+00:00",
        )
        self.assertEqual(len(proposal["link_candidates"]), 1)
        self.assertEqual(
            proposal["link_candidates"][0]["evidence_summary"]["freshness_state"],
            "stale",
        )
        with TemporaryDirectory() as temp:
            proposal_file = Path(temp) / "stale-proposal.json"
            proposal_file.write_text(json.dumps(proposal), encoding="utf-8")
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page()
                page.goto(self.topology_url, wait_until="networkidle")
                page.locator("#file").set_input_files(str(proposal_file))
                self.assertEqual(page.locator("#links article").count(), 1)
                card_text = page.locator("#links article").first.inner_text()
                self.assertIn("STALE", card_text)
                self.assertIn("does not mean the link is disconnected", card_text)
                self.assertIn("candidate-link", card_text)
                browser.close()



if __name__ == "__main__":
    unittest.main()

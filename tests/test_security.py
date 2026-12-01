from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from netopps.governance import (
    approve,
    audit_append,
    keygen,
    package,
    provenance,
    register_reviewer,
    verify_approval,
)
from netopps.pilot import init_workspace
from netopps.security import (
    create_checkpoint,
    revoke_reviewer,
    rotate_reviewer,
    verify_approval_policy,
    verify_checkpoint,
    verify_package,
    verify_trust_change,
)
from netopps.security import main as security_main


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "pilot"
        init_workspace(self.root, "security-pilot-01", "Example Institution", "Synthetic security test")
        self.trust = self.root / "trust"
        self.trust.mkdir(exist_ok=True)
        self.admin_private = self.base / "admin.private.pem"
        self.admin_public = self.trust / "admin.public.pem"
        keygen(self.admin_private, self.admin_public, "admin-passphrase-2026")
        register_reviewer(self.trust / "reviewers.json", self.admin_public, "admin-01", "Trust Admin", "Example Institution", "Trust Administrator")
        self.reviewer_private = self.base / "reviewer.private.pem"
        self.reviewer_public = self.trust / "reviewer.public.pem"
        keygen(self.reviewer_private, self.reviewer_public, "reviewer-passphrase-2026")
        register_reviewer(self.trust / "reviewers.json", self.reviewer_public, "reviewer-01", "Reviewer One", "Example Institution", "Resilience Reviewer")
        self.registry = self.trust / "reviewers.json"
        self.artifacts = []
        self._artifact("base-topology", "baseline_topology", "inputs/base/topology.json", "{}")
        self._artifact("base-deps", "baseline_dependencies", "inputs/base/deps.json", "{}")
        self._artifact("report", "assessment_report", "reports/report.json", '{"ok":true}')
        manifest = json.loads((self.root / "pilot-manifest.json").read_text())
        manifest["authorization"] = {"reference": "AUTH-TEST", "environment": "offline", "data_classification": "synthetic"}
        manifest["artifacts"] = self.artifacts
        manifest["assessments"] = [{"id": "assessment-01", "kind": "baseline", "report_artifact_id": "report", "evidence_ids": []}]
        (self.root / "pilot-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    def tearDown(self):
        self.temp.cleanup()

    def _artifact(self, ident, role, relative, content):
        import hashlib
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        self.artifacts.append({"id": ident, "role": role, "path": relative, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})

    def test_checkpoint_output_must_be_outside_workspace(self):
        with self.assertRaisesRegex(ValueError, "outside the pilot workspace"):
            create_checkpoint(self.root, self.registry, self.admin_private, "admin-passphrase-2026",
                              self.root / "audit/activity.jsonl")

    def test_signed_checkpoint_detects_truncation(self):
        self.root.joinpath("audit").mkdir()
        self.root.joinpath("audit/activity.jsonl").write_text("")
        checkpoint = self.base / "head.json"
        create_checkpoint(self.root, self.registry, self.admin_private, "admin-passphrase-2026", checkpoint)
        self.assertTrue(verify_checkpoint(self.root, self.registry, checkpoint)["valid"])
        with patch("sys.argv", ["netopps-security", "verify-checkpoint", "--directory", str(self.root),
                                "--registry", str(self.registry), "--checkpoint", str(checkpoint)]):
            self.assertEqual(0, security_main())
        self.root.joinpath("audit/activity.jsonl").write_text('{"removed":true}\n')
        with self.assertRaises(ValueError):
            verify_checkpoint(self.root, self.registry, checkpoint)

    def test_rotation_revokes_old_key_and_signed_receipt_verifies(self):
        new_private = self.base / "new.private.pem"
        new_public = self.trust / "new.public.pem"
        keygen(new_private, new_public, "new-reviewer-passphrase")
        old_fp = json.loads(self.registry.read_text())["reviewers"]
        old_fp = next(fp for fp, rec in old_fp.items() if rec["reviewer_id"] == "reviewer-01")
        approval = self.root / "approvals/pre-rotation.json"
        approve(self.root, self.registry, self.reviewer_private, "reviewer-passphrase-2026", "assessment-01", "approved", approval)
        receipt = self.base / "rotation.json"
        rotate_reviewer(self.registry, old_fp, new_public, "reviewer-02", "Reviewer Two", "Example Institution", "Resilience Reviewer", self.admin_private, "admin-passphrase-2026", receipt)
        self.assertEqual("revoked", json.loads(self.registry.read_text())["reviewers"][old_fp]["status"])
        self.assertTrue(verify_trust_change(receipt, self.registry)["valid"])
        with patch("sys.argv", ["netopps-security", "verify-trust-change", "--registry", str(self.registry),
                                "--receipt", str(receipt)]):
            self.assertEqual(0, security_main())
        self.assertTrue(verify_approval(approval, self.registry, self.root)["valid"])

    def test_revocation_receipt_cannot_overwrite_trust_registry(self):
        before = self.registry.read_bytes()
        reviewer_fp = next(fp for fp, rec in json.loads(before)["reviewers"].items()
                           if rec["reviewer_id"] == "reviewer-01")
        with self.assertRaisesRegex(ValueError, "must not overwrite"):
            revoke_reviewer(self.registry, reviewer_fp, "departure", self.admin_private,
                            "admin-passphrase-2026", self.registry)
        self.assertEqual(before, self.registry.read_bytes())

    def test_last_trust_admin_cannot_be_revoked(self):
        admin_fp = next(fp for fp, rec in json.loads(self.registry.read_text())["reviewers"].items() if rec["reviewer_id"] == "admin-01")
        with self.assertRaisesRegex(ValueError, "last active trust administrator"):
            revoke_reviewer(self.registry, admin_fp, "test", self.admin_private, "admin-passphrase-2026", self.base / "admin-revoke.json")

    def test_rotation_receipt_cannot_overwrite_trust_registry(self):
        before = self.registry.read_bytes()
        old_fp = next(fp for fp, rec in json.loads(before)["reviewers"].items()
                      if rec["reviewer_id"] == "reviewer-01")
        with self.assertRaisesRegex(ValueError, "must not overwrite"):
            rotate_reviewer(self.registry, old_fp, self.reviewer_public, "reviewer-02",
                            "Reviewer Two", "Example Institution", "Resilience Reviewer",
                            self.admin_private, "admin-passphrase-2026", self.registry)
        self.assertEqual(before, self.registry.read_bytes())

    def test_rotation_rejects_blank_reviewer_identity(self):
        with self.assertRaisesRegex(ValueError, "reviewer_id"):
            rotate_reviewer(self.registry, "unused", self.trust / "unused.pem", " ", "Name",
                            "Organization", "Resilience Reviewer", self.admin_private,
                            "admin-passphrase-2026", self.base / "receipt.json")

    def test_revocation_requires_trust_admin(self):
        fp = next(fp for fp, rec in json.loads(self.registry.read_text())["reviewers"].items() if rec["reviewer_id"] == "reviewer-01")
        with self.assertRaisesRegex(ValueError, "Trust Administrator"):
            revoke_reviewer(self.registry, fp, "departure", self.reviewer_private, "reviewer-passphrase-2026", self.base / "revoke.json")

    def test_distinct_role_qualified_approval_policy(self):
        approval = self.root / "approvals/one.json"
        approve(self.root, self.registry, self.reviewer_private, "reviewer-passphrase-2026", "assessment-01", "approved", approval)
        policy = self.base / "policy.json"
        policy.write_text(json.dumps({"required_approvals": 1, "allowed_roles": ["Resilience Reviewer"]}))
        result = verify_approval_policy(self.root, self.registry, policy, [approval])
        self.assertTrue(result["valid"])
        with patch("sys.argv", ["netopps-security", "verify-policy", "--directory", str(self.root),
                                "--registry", str(self.registry), "--policy", str(policy),
                                "--approvals", str(approval)]):
            self.assertEqual(0, security_main())
        with self.assertRaisesRegex(ValueError, "threshold"):
            verify_approval_policy(self.root, self.registry, policy, [])
        policy.write_text(json.dumps({"required_approvals": 1, "allowed_roles": [" "]}))
        with self.assertRaisesRegex(ValueError, "unique, non-empty"):
            verify_approval_policy(self.root, self.registry, policy, [approval])

    def test_external_package_verifier(self):
        audit_append(self.root, self.registry, self.reviewer_private, "reviewer-passphrase-2026", "pilot.reviewed", {"test": True})
        provenance(self.root, "assessment-01", self.root / "provenance/assessment.json")
        approval = self.root / "approvals/reviewer.json"
        approve(self.root, self.registry, self.reviewer_private, "reviewer-passphrase-2026",
                "assessment-01", "approved", approval)
        archive = self.base / "evidence.zip"
        package(self.root, archive)
        result = verify_package(archive)
        self.assertTrue(result["valid"])
        self.assertEqual(3, result["artifacts_verified"])
        self.assertEqual(1, result["audit_entries_verified"])
        self.assertEqual(1, result["provenance_records_verified"])
        self.assertEqual(1, result["approvals_verified"])
        with patch("sys.argv", ["netopps-security", "verify-package", "--package", str(archive)]):
            self.assertEqual(0, security_main())
        invalid_signature = self.base / "invalid-approval-signature.zip"
        with zipfile.ZipFile(archive) as source, zipfile.ZipFile(invalid_signature, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name == "approvals/reviewer.json":
                    approval_doc = json.loads(data)
                    approval_doc["signature"]["algorithm"] = "unsupported"
                    data = json.dumps(approval_doc).encode("utf-8")
                target.writestr(name, data)
        with self.assertRaisesRegex(ValueError, "unsupported packaged approval signature algorithm"):
            verify_package(invalid_signature)


    def test_external_package_rejects_non_object_manifest(self):
        archive = self.base / "invalid-manifest.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("pilot-manifest.json", "[]")
            bundle.writestr("trust/reviewers.json", "{}")
        with self.assertRaisesRegex(ValueError, "must be JSON objects"):
            verify_package(archive)

    def test_external_package_rejects_path_traversal(self):
        archive = self.base / "unsafe-path.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("../outside.txt", "not extracted")
        with self.assertRaisesRegex(ValueError, "unsafe paths"):
            verify_package(archive)

    def test_external_package_rejects_extreme_compression_ratio(self):
        archive = self.base / "compression-ratio.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("repetitive.txt", "0" * 1_000_000)
        with self.assertRaisesRegex(ValueError, "compression-ratio limit"):
            verify_package(archive)


if __name__ == "__main__":
    unittest.main()

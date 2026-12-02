"""Tests for observation contracts and read-only SNMPv3 collection."""
import os
import unittest
from unittest.mock import AsyncMock, patch

from netopps.observations import build_observation, require_private_target
from netopps.snmp import collect_system_identity


class ObservationContractTests(unittest.TestCase):
    def test_builds_versioned_unverified_observation(self):
        result = build_observation(
            source="snmpv3",
            target="192.168.1.10",
            object_type="network-device-system-identity",
            values={"sysName": "edge-01"},
            observed_at="2026-12-01T10:00:00+03:00",
        )
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["verification_state"], "unverified")
        self.assertEqual(result["inventory_effect"], "none")
        self.assertEqual(result["observed_at"], "2026-12-01T07:00:00+00:00")

    def test_rejects_naive_timestamp_and_non_json_values(self):
        base = {"source": "operator", "target": "lab", "object_type": "note", "values": {}}
        with self.assertRaisesRegex(ValueError, "timezone"):
            build_observation(**base, observed_at="2026-12-01T10:00:00")
        with self.assertRaisesRegex(ValueError, "JSON-compatible"):
            build_observation(**{**base, "values": {"bad": float("nan")}})

    def test_accepts_only_private_numeric_targets(self):
        self.assertEqual(require_private_target("192.168.1.10"), "192.168.1.10")
        self.assertEqual(require_private_target("fd00::10"), "fd00::10")
        for target in ("8.8.8.8", "169.254.1.1", "localhost", "2001:db8::1"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                require_private_target(target)


class SnmpCollectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_collects_identity_without_promoting_inventory(self):
        values = {
            "sysDescr": "Example OS",
            "sysObjectID": "1.3.6.1.4.1.99999",
            "sysUpTime": "123456",
            "sysName": "edge-01",
        }
        env = {
            "NETOPPS_SNMP_USERNAME": "reader",
            "NETOPPS_SNMP_AUTH_KEY": "test-material-alpha",
            "NETOPPS_SNMP_PRIVACY_KEY": "test-material-beta",
        }
        with (
            patch.dict(os.environ, env),
            patch("netopps.snmp._snmp_get", new=AsyncMock(return_value=values)),
        ):
            report = await collect_system_identity("192.168.1.10")
        self.assertEqual(report["source"], "snmpv3")
        self.assertEqual(report["values"]["sysName"], "edge-01")
        self.assertEqual(report["verification_state"], "unverified")
        self.assertEqual(report["inventory_effect"], "none")
        self.assertNotIn("test-material-alpha", str(report))
        self.assertNotIn("test-material-beta", str(report))

    async def test_requires_credentials_from_environment(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(ValueError, "environment variables"),
        ):
            await collect_system_identity("192.168.1.10")

    async def test_rejects_public_target_before_network_request(self):
        with patch("netopps.snmp._snmp_get", new=AsyncMock()) as request:
            with self.assertRaisesRegex(ValueError, "private"):
                await collect_system_identity("8.8.8.8")
            request.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()

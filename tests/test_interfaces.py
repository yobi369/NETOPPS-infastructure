"""Tests for bounded read-only IF-MIB observations."""

import os
import unittest
from unittest.mock import AsyncMock, patch

from netopps.interfaces import collect_interfaces


class InterfaceCollectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = {
            "NETOPPS_SNMP_USERNAME": "reader",
            "NETOPPS_SNMP_AUTH_KEY": "a" * 16,
            "NETOPPS_SNMP_PRIVACY_KEY": "b" * 16,
        }

    async def test_collects_actual_indexes_as_unverified_observations(self):
        async def fake_get(target, username, auth_key, privacy_key, oids, **kwargs):
            if "ifNumber" in oids:
                return {"ifNumber": "2"}
            return {name: f"value-{name}" for name in oids}

        with (
            patch.dict(os.environ, self.env),
            patch(
                "netopps.interfaces._snmp_get_values",
                new=AsyncMock(side_effect=fake_get),
            ),
            patch(
                "netopps.interfaces._snmp_walk_indexes",
                new=AsyncMock(return_value=([2, 7], False)),
            ),
        ):
            result = await collect_interfaces("192.168.1.10")
        self.assertEqual(result["object_type"], "network-interface")
        self.assertEqual(result["values"]["reported_interface_count"], 2)
        self.assertEqual(result["values"]["collected_interface_count"], 2)
        self.assertFalse(result["values"]["truncated"])
        self.assertEqual(
            [row["if_index"] for row in result["values"]["interfaces"]], [2, 7]
        )
        self.assertEqual(result["verification_state"], "unverified")
        self.assertEqual(result["inventory_effect"], "none")

    async def test_caps_collection_and_marks_truncation(self):
        async def fake_get(target, username, auth_key, privacy_key, oids, **kwargs):
            if "ifNumber" in oids:
                return {"ifNumber": "1000"}
            return {name: "ok" for name in oids}

        with (
            patch.dict(os.environ, self.env),
            patch(
                "netopps.interfaces._snmp_get_values",
                new=AsyncMock(side_effect=fake_get),
            ) as request,
            patch(
                "netopps.interfaces._snmp_walk_indexes",
                new=AsyncMock(return_value=([1, 3, 9], True)),
            ),
        ):
            result = await collect_interfaces("192.168.1.10", max_interfaces=3)
        self.assertEqual(len(result["values"]["interfaces"]), 3)
        self.assertTrue(result["values"]["truncated"])
        self.assertEqual(request.await_count, 1 + 3)

    async def test_rejects_public_target_before_network_io(self):
        with (
            patch.dict(os.environ, self.env),
            patch(
                "netopps.interfaces._snmp_get_values", new=AsyncMock()
            ) as get_request,
            patch(
                "netopps.interfaces._snmp_walk_indexes", new=AsyncMock()
            ) as walk_request,
            self.assertRaisesRegex(ValueError, "RFC1918 or IPv6 ULA"),
        ):
            await collect_interfaces("8.8.8.8")
        get_request.assert_not_awaited()
        walk_request.assert_not_awaited()

    async def test_rejects_excessive_limit_and_missing_credentials(self):
        with (
            patch.dict(os.environ, self.env),
            self.assertRaisesRegex(ValueError, "between 1 and 64"),
        ):
            await collect_interfaces("192.168.1.10", max_interfaces=65)
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(ValueError, "environment variables"),
        ):
            await collect_interfaces("192.168.1.10")


if __name__ == "__main__":
    unittest.main()

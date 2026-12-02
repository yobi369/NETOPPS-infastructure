"""Tests for bounded LLDP/CDP neighbor observations."""

import os
import unittest
from unittest.mock import AsyncMock, patch

from netopps.neighbors import collect_neighbors


class NeighborCollectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = {
            "NETOPPS_SNMP_USERNAME": "reader",
            "NETOPPS_SNMP_AUTH_KEY": "a" * 16,
            "NETOPPS_SNMP_PRIVACY_KEY": "b" * 16,
        }

    async def test_collects_lldp_compound_indexes_as_unverified(self):
        async def fake_get(target, username, auth_key, privacy_key, oids, **kwargs):
            return {name: "reported-" + name for name in oids}

        with (
            patch.dict(os.environ, self.env),
            patch(
                "netopps.neighbors._walk_compound_indexes",
                new=AsyncMock(return_value=([(100, 4, 1), (100, 4, 2)], False)),
            ) as walk,
            patch(
                "netopps.neighbors._snmp_get_values",
                new=AsyncMock(side_effect=fake_get),
            ) as get,
        ):
            result = await collect_neighbors("192.168.1.10", protocol="lldp")

        self.assertEqual(result["object_type"], "network-lldp-neighbor")
        self.assertEqual(result["values"]["collected_neighbor_count"], 2)
        self.assertFalse(result["values"]["truncated"])
        self.assertEqual(
            [row["table_index"] for row in result["values"]["neighbors"]],
            [[100, 4, 1], [100, 4, 2]],
        )
        self.assertEqual(result["verification_state"], "unverified")
        self.assertEqual(result["inventory_effect"], "none")
        walk.assert_awaited_once()
        self.assertEqual(get.await_count, 2)

    async def test_collects_cdp_two_part_indexes(self):
        async def fake_get(target, username, auth_key, privacy_key, oids, **kwargs):
            return {name: "reported-" + name for name in oids}

        with (
            patch.dict(os.environ, self.env),
            patch(
                "netopps.neighbors._walk_compound_indexes",
                new=AsyncMock(return_value=([(7, 1)], False)),
            ) as walk,
            patch(
                "netopps.neighbors._snmp_get_values",
                new=AsyncMock(side_effect=fake_get),
            ),
        ):
            result = await collect_neighbors("192.168.1.10", protocol="cdp")

        self.assertEqual(result["object_type"], "network-cdp-neighbor")
        self.assertEqual(result["values"]["neighbors"][0]["table_index"], [7, 1])
        self.assertEqual(walk.await_args.kwargs["index_components"], 2)

    async def test_marks_bounded_table_as_truncated(self):
        async def fake_get(target, username, auth_key, privacy_key, oids, **kwargs):
            return {name: "value" for name in oids}

        with (
            patch.dict(os.environ, self.env),
            patch(
                "netopps.neighbors._walk_compound_indexes",
                new=AsyncMock(return_value=([(1, 1, 1), (1, 1, 2)], True)),
            ),
            patch("netopps.neighbors._snmp_get_values", new=AsyncMock(side_effect=fake_get)),
        ):
            result = await collect_neighbors(
                "192.168.1.10", protocol="lldp", max_neighbors=2
            )
        self.assertEqual(len(result["values"]["neighbors"]), 2)
        self.assertTrue(result["values"]["truncated"])

    async def test_rejects_public_target_before_network_io(self):
        with (
            patch.dict(os.environ, self.env),
            patch("netopps.neighbors._walk_compound_indexes", new=AsyncMock()) as walk,
            patch("netopps.neighbors._snmp_get_values", new=AsyncMock()) as get,
            self.assertRaisesRegex(ValueError, "RFC1918 or IPv6 ULA"),
        ):
            await collect_neighbors("8.8.8.8")
        walk.assert_not_awaited()
        get.assert_not_awaited()

    async def test_rejects_invalid_protocol_limit_and_missing_credentials(self):
        with (
            patch.dict(os.environ, self.env),
            self.assertRaisesRegex(ValueError, "protocol must be lldp or cdp"),
        ):
            await collect_neighbors("192.168.1.10", protocol="cdp-lldp")
        with (
            patch.dict(os.environ, self.env),
            self.assertRaisesRegex(ValueError, "between 1 and 128"),
        ):
            await collect_neighbors("192.168.1.10", max_neighbors=129)
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(ValueError, "environment variables"),
        ):
            await collect_neighbors("192.168.1.10")


if __name__ == "__main__":
    unittest.main()

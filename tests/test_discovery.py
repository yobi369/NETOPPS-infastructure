"""Tests for explicitly scoped network discovery."""

import unittest
from unittest.mock import MagicMock, patch

from netopps.discovery import _parse_scope, discover


class DiscoveryScopeTests(unittest.TestCase):
    def test_accepts_small_private_scope(self):
        self.assertEqual(str(_parse_scope("192.168.10.0/30")[0]), "192.168.10.0/30")

    def test_rejects_public_scope(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            _parse_scope("8.8.8.0/29")

    def test_rejects_oversized_scope(self):
        with self.assertRaisesRegex(ValueError, "exceeds"):
            _parse_scope("10.0.0.0/23")

    def test_rejects_host_bits(self):
        with self.assertRaises(ValueError):
            _parse_scope("192.168.1.3/24")

    def test_rejects_duplicate_or_overlapping_scope(self):
        for scope in (
            "192.168.1.0/30,192.168.1.0/30",
            "192.168.1.0/29,192.168.1.0/30",
            "192.168.1.0/30,192.168.1.4/30",
        ):
            with self.subTest(scope=scope), self.assertRaisesRegex(ValueError, "overlapping"):
                _parse_scope(scope)

    @patch("netopps.discovery.socket.create_connection")
    def test_returns_only_open_tcp_endpoints(self, connect):
        connect.side_effect = [OSError("closed"), MagicMock()]
        report = discover("192.168.1.0/30", ports=(22,), timeout=0.2)
        self.assertEqual(report["addresses_examined"], 2)
        self.assertEqual(report["discovered_endpoint_count"], 1)
        self.assertEqual(report["devices"][0]["management_ip"], "192.168.1.2")
        self.assertEqual(report["devices"][0]["open_tcp_ports"], [22])
        self.assertFalse(report["configuration_changed"])

    def test_rejects_more_than_eight_ports(self):
        with self.assertRaisesRegex(ValueError, "1 to 8"):
            discover("192.168.1.0/30", ports=tuple(range(1, 10)))

    def test_rejects_duplicate_ports(self):
        with self.assertRaisesRegex(ValueError, "duplicates"):
            discover("192.168.1.0/30", ports=(22, 22))

    def test_rejects_invalid_timeout(self):
        for timeout in (0.0, 1.6, float("inf"), True):
            with self.subTest(timeout=timeout), self.assertRaises((TypeError, ValueError)):
                discover("192.168.1.0/30", ports=(22,), timeout=timeout)

    def test_rejects_public_link_local_and_documentation_ranges(self):
        for scope in ("0.0.0.0/30", "169.254.1.0/30", "2001:db8::/126"):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                _parse_scope(scope)


if __name__ == "__main__":
    unittest.main()

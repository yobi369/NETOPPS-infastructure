"""Exercise bounded compound-index SNMP table walks using a fake agent."""

import sys
import types
import unittest
from unittest.mock import patch

from netopps.neighbors import _walk_compound_indexes


class FakeOID:
    def __init__(self, value):
        self.value = value

    def prettyPrint(self):
        return self.value


class FakeIdentity:
    def __init__(self, oid):
        self.oid = oid


class FakeObjectType:
    def __init__(self, identity):
        self.identity = identity


class FakeEngine:
    def close_dispatcher(self):
        pass


class FakeTransport:
    @staticmethod
    async def create(address, *, timeout, retries):
        return address, timeout, retries


class FakeUserData:
    def __init__(self, *args, **kwargs):
        pass


def fake_modules(next_handler):
    module = types.ModuleType("pysnmp.hlapi.v3arch.asyncio")
    module.ContextData = lambda: object()
    module.ObjectIdentity = FakeIdentity
    module.ObjectType = FakeObjectType
    module.SnmpEngine = FakeEngine
    module.UdpTransportTarget = FakeTransport
    module.UsmUserData = FakeUserData
    module.next_cmd = next_handler
    module.usmAesCfb128Protocol = object()
    module.usmHMACSHAAuthProtocol = object()
    packages = {
        "pysnmp": types.ModuleType("pysnmp"),
        "pysnmp.hlapi": types.ModuleType("pysnmp.hlapi"),
        "pysnmp.hlapi.v3arch": types.ModuleType("pysnmp.hlapi.v3arch"),
    }
    for package in packages.values():
        package.__path__ = []
    return {**packages, "pysnmp.hlapi.v3arch.asyncio": module}


class CompoundNeighborWalkTests(unittest.IsolatedAsyncioTestCase):
    async def test_walks_compound_lldp_indexes_and_stops_outside_column(self):
        base = "1.0.8802.1.1.2.1.4.1.1.4"
        replies = {
            base: base + ".100.4.1",
            base + ".100.4.1": base + ".100.4.2",
            base + ".100.4.2": "1.0.8802.1.1.2.1.4.1.1.5.100.4.1",
        }

        async def next_handler(engine, user, transport, context, varbind):
            oid = replies[varbind.identity.oid]
            return None, 0, 0, [(FakeOID(oid), object())]

        with patch.dict(sys.modules, fake_modules(next_handler)):
            indexes, truncated = await _walk_compound_indexes(
                "192.168.1.10", "reader", "a" * 16, "b" * 16, base,
                index_components=3, timeout=1.0, retries=0, max_rows=8,
            )
        self.assertEqual(indexes, [(100, 4, 1), (100, 4, 2)])
        self.assertFalse(truncated)

    async def test_walk_stops_after_limit_and_marks_truncated(self):
        base = "1.3.6.1.4.1.9.9.23.1.2.1.1.1"
        replies = {
            base: base + ".7.1",
            base + ".7.1": base + ".7.2",
            base + ".7.2": base + ".7.3",
        }

        async def next_handler(engine, user, transport, context, varbind):
            oid = replies[varbind.identity.oid]
            return None, 0, 0, [(FakeOID(oid), object())]

        with patch.dict(sys.modules, fake_modules(next_handler)):
            indexes, truncated = await _walk_compound_indexes(
                "192.168.1.10", "reader", "a" * 16, "b" * 16, base,
                index_components=2, timeout=1.0, retries=0, max_rows=2,
            )
        self.assertEqual(indexes, [(7, 1), (7, 2)])
        self.assertTrue(truncated)


if __name__ == "__main__":
    unittest.main()

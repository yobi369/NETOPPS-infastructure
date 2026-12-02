"""Exercise the SNMPv3 transport helpers with a deterministic fake agent."""

import sys
import types
import unittest
from unittest.mock import patch

from netopps.snmp import _snmp_get_values, _snmp_walk_indexes


class FakeOID:
    def __init__(self, value):
        self.value = value

    def prettyPrint(self):
        return self.value


class FakeValue:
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
        return (address, timeout, retries)


class FakeUserData:
    def __init__(self, *args, **kwargs):
        pass


def fake_pysnmp_module(get_handler, next_handler):
    module = types.ModuleType("pysnmp.hlapi.v3arch.asyncio")
    module.ContextData = lambda: object()
    module.ObjectIdentity = FakeIdentity
    module.ObjectType = FakeObjectType
    module.SnmpEngine = FakeEngine
    module.UdpTransportTarget = FakeTransport
    module.UsmUserData = FakeUserData
    module.get_cmd = get_handler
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


class SnmpTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_values_maps_requested_oids(self):
        async def get_handler(engine, user, transport, context, *varbinds):
            values = [
                (FakeOID(item.identity.oid), FakeValue("reply-" + item.identity.oid))
                for item in varbinds
            ]
            return None, 0, 0, values

        async def next_handler(*args):
            raise AssertionError("GETNEXT should not be used by GET")

        with patch.dict(
            sys.modules, fake_pysnmp_module(get_handler, next_handler)
        ):
            result = await _snmp_get_values(
                "192.168.1.1", "reader", "a" * 16, "b" * 16,
                {"name": "1.2.3", "mtu": "1.2.4"},
                port=161, timeout=1.0, retries=1,
            )
        self.assertEqual(result, {"name": "reply-1.2.3", "mtu": "reply-1.2.4"})

    async def test_walk_handles_sparse_numeric_indexes_and_stops_at_cap(self):
        base = "1.3.6.1.2.1.2.2.1.1"
        replies = {
            base: base + ".1",
            base + ".1": base + ".10",
            base + ".10": base + ".11",
        }

        async def get_handler(*args):
            raise AssertionError("GET should not be used by GETNEXT")

        async def next_handler(engine, user, transport, context, varbind):
            oid = replies[varbind.identity.oid]
            return None, 0, 0, [(FakeOID(oid), FakeValue("1"))]

        with unittest.mock.patch.dict(
            sys.modules, fake_pysnmp_module(get_handler, next_handler)
        ):
            indexes, truncated = await _snmp_walk_indexes(
                "192.168.1.1", "reader", "a" * 16, "b" * 16, base,
                port=161, timeout=1.0, retries=1, max_rows=2,
            )
        self.assertEqual(indexes, [1, 10])
        self.assertTrue(truncated)


if __name__ == "__main__":
    unittest.main()

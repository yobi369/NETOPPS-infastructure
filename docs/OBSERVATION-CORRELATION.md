# Observation correlation and topology candidates

The `netopps-correlate` command combines saved NETOPPS SNMPv3 observations into a deterministic, evidence-linked topology proposal. It is a local offline operation: it performs no network requests and changes no inventory or device.

## Input bundle

Create a JSON file with this structure:

```json
{
  "schema_version": 1,
  "observations": [
    { "schema_version": 1, "source": "snmpv3", "target": "192.168.10.1",
      "object_type": "network-device-system-identity",
      "observed_at": "2026-12-02T10:00:00+00:00",
      "confidence": "reported", "verification_state": "unverified",
      "values": { "sysName": "edge-router-1", "sysDescr": "..." },
      "inventory_effect": "none" }
  ]
}
```

The bundle accepts the standard observation contract for:
- `network-device-system-identity`
- `network-interface`
- `network-lldp-neighbor`
- `network-cdp-neighbor`

The input must contain SNMPv3 observations with numeric RFC1918 or IPv6 ULA targets. Input is limited to 5 MiB and 10,000 observations. Interface and neighbour rows are checked against their collector bounds. Unknown observation types and unexpected contract fields are rejected.

## Correlation behavior

- Observations from the same management IP are grouped as one reported device candidate.
- A reported neighbour is matched to an observed device only by an exact case-insensitive, unique system-name/device-ID match.
- Duplicate names remain ambiguous; the engine does not guess which device is intended.
- Unmatched neighbour claims become separate nodes with no management IP and an explicit unverified-neighbour state.
- LLDP and CDP evidence is grouped by reported device pair and protocol. Every local/remote port pairing and source observation row is retained as evidence; differing interface labels are not assumed equivalent.
- Interface descriptions are attached to their local device when an LLDP/CDP local interface index matches a collected IF-MIB ifIndex.
- Output ordering and identifiers are deterministic for a fixed input bundle.

## Use

Save collector JSON outputs into an observation bundle, then run:

```sh
netopps-correlate observations.json
netopps-correlate observations.json --output topology-candidates.json
```

The output contains device candidates, unresolved neighbour nodes, link candidates, and source observation references. It is not a `NetworkTopology` simulation input: no latency or link-capacity measurements are inferred from LLDP/CDP. The readiness flags remain false until identities and both endpoints are independently reviewed and approved link metrics are supplied.

## Review requirements

Before any candidate can be used in authoritative inventory or simulation:
1. Resolve remote identities against institution-approved inventory or independent evidence.
2. Confirm both endpoints and local/remote interface identifiers.
3. Obtain approved latency and capacity values from measured or institution-authorized sources.
4. Record reviewer, evidence source, timestamp, and approval using the institution's governance process.

SNMP sysName, LLDP chassis/port identifiers, CDP device IDs, interface descriptions, and management addresses are untrusted device-reported data. They can be stale, spoofed, duplicated, missing, or intentionally misleading. Correlation is a convenience for human review, not device authentication, topology certification, or proof of physical connectivity.

## Safety boundary

The correlator has no network I/O, no SNMP credentials, no configuration operations, no inventory mutation, and no automatic topology promotion. It marks all candidate links as `unverified` and `none_until_operator_review`. Real vendor/firmware behavior and topology accuracy still require authorized field validation.

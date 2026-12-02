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

## Evidence freshness and confidence decay

Freshness is assessed only when the caller supplies an explicit timezone-aware reference time. This avoids silently depending on the machine clock and makes reports reproducible:

```sh
netopps-correlate observations.json --reference-time 2026-12-02T12:00:00+00:00
```

The reference time is copied into the proposal. Each neighbour observation receives an age, freshness state and decay factor:

| State | Age relative to reference time | Confidence factor |
|---|---:|---:|
| Fresh | 0–1 hour | 1.00 |
| Ageing | More than 1 hour through 24 hours | 0.75 |
| Stale | More than 24 hours | 0.40 |
| Future timestamp | Observation is later than reference time | 0.50 |

The candidate summary uses the most conservative state and smallest factor among its observations. A heuristic confidence index is also emitted; it is explicitly not a probability, link-health score, or proof of physical connectivity. Original observation timestamps and provenance remain unchanged. If no reference time is supplied, freshness is marked `not_assessed` and no decay is applied.

Stale or future-dated evidence remains visible as a candidate and remains available for human review. Freshness alone never removes, disables, approves, or rejects a candidate and never means that a physical link is disconnected. Reviewers should investigate clock quality, collection delay, source provenance and obtain fresh observations where appropriate. These bands and factors are conservative review heuristics, not vendor protocol guarantees or a calibrated reliability model.

## Configurable source-specific freshness policies

Freshness thresholds can be configured independently for LLDP, CDP, and other SNMP evidence (including IF-MIB/system-identity observations). The default policy preserves the original 1-hour / 24-hour thresholds and decay factors. Policy input is strict: schema version 1, exactly three source keys, non-negative integer thresholds with the ageing threshold greater than the fresh threshold, and finite decay factors between 0 and 1.

Example policy file (freshness-policy.json):

```json
{
  "schema_version": 1,
  "policies": {
    "lldp": { "fresh_max_age_seconds": 3600, "ageing_max_age_seconds": 86400, "decay_factors": { "fresh": 1.0, "ageing": 0.75, "stale": 0.4, "future_timestamp": 0.5 } },
    "cdp": { "fresh_max_age_seconds": 1800, "ageing_max_age_seconds": 43200, "decay_factors": { "fresh": 1.0, "ageing": 0.7, "stale": 0.35, "future_timestamp": 0.5 } },
    "snmp": { "fresh_max_age_seconds": 900, "ageing_max_age_seconds": 21600, "decay_factors": { "fresh": 1.0, "ageing": 0.8, "stale": 0.5, "future_timestamp": 0.5 } }
  }
}
```

Run with an explicit reference time and policy:

```sh
netopps-correlate observations.json --reference-time 2026-12-02T12:00:00+00:00 --freshness-policy freshness-policy.json
```

Each evaluated neighbour observation records its policy source, SHA-256 policy identifier, policy version, age, state, decay factor, and deterministic decision reason. Candidate summaries retain the per-observation decisions. The report also includes the normalized policy and its stable identifier so a reviewer can reproduce the decision. A missing reference time still means `not_assessed`; it does not silently use the system clock.

These policies change only evidence freshness and confidence calculations. They do not remove candidates, alter topology effects, infer link state, or approve/reject connections. A stale result means the observation is old relative to the supplied reference time and selected policy, not that the physical link is disconnected.

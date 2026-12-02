# Visual topology explorer

The static explorer is published at /topology/ and linked from the NETOPPS product overview.

## Load a proposal

Generate a proposal locally:

    netopps-correlate observations.json --output topology-candidates.json

Open /topology/ and select the JSON file. The viewer accepts the version-1 observation-correlation-proposal contract, enforces a 5 MiB file limit, and processes the file in the browser tab. It makes no upload or API request and does not persist the proposal.

## Review workflow

1. Inspect discovered device candidates and their reported names, management IPs, evidence references and IF-MIB interface details.
2. Inspect unresolved neighbour claims. A reviewer may map a claim to a discovered device only after independent identity review. An unmapped claim cannot be exported.
3. Inspect each LLDP/CDP candidate and its row-level evidence. The protocol and confidence remain reported evidence, not proof of physical connectivity.

The correlation engine preserves source, target, object type, timestamp, declared confidence, and verification state for each observation. Timestamps must be timezone-aware ISO-8601 values. Candidate evidence summaries expose the observation count, protocol count, time range, and a conservative confidence assessment: `moderate` is possible only for a unique reported-name match with multiple neighbour observations; otherwise the assessment is `low`. This is an evidence-strength heuristic, not a probability, freshness guarantee, or verification result. The engine never emits `high` confidence from these observations alone, and every candidate remains explicitly unverified. Observation timestamps are exposed for reviewers; age relative to the present is not inferred because correlation runs do not receive a trusted evaluation clock.
4. Include only device nodes whose identities have been independently reviewed. Assign simulation node IDs, roles and sites.
5. Supply reviewed local and remote interface identifiers, plus explicitly measured or institution-approved latency and capacity.
6. Enter the reviewer's name and authority reference, and record the explicit attestation before approving or rejecting a connection.
7. Export the simulation topology and the separate review audit. Validate the topology using the existing netopps topology-report command before using it in a scenario.

## Export contract and safeguards

The simulation export uses the existing version-1 NetworkTopology format:

- nodes: unique id, role, and site values.
- links: unique id, included source and target node IDs, finite non-negative latency_ms, positive capacity_mbps, and enabled: true.

Only approved links are exported. Rejected and pending links are excluded. Export is blocked if a link has unresolved or excluded endpoints, a self-link, missing interface identifiers, missing/invalid metrics, or incomplete reviewer attestation. Latency and capacity are never inferred from neighbour observations.

## Important institutional limitation

This is a static, local-only review interface. It records reviewer-supplied name, authority reference, timestamp and attestation in a downloadable audit file, but it does not authenticate the reviewer, verify permissions, provide tamper-resistant audit storage, or enforce institutional authorization. Do not treat the local attestation as an institutional approval record. Add institution-backed authentication and durable server-side authorization before operational use.

The page renders device-reported values as text and does not upload or persist topology data. Use only authorized and sanitized evidence; network topology and interface identifiers are sensitive. No network devices are contacted or configured by this viewer.


## Observation conflict handling

The correlation report now surfaces contradictions without choosing a winning claim. It flags (1) different remote identities reported on the same local interface by the same discovery protocol, and (2) different remote port identifiers reported for the same local interface and remote identity. Each conflict includes its type, affected device/interface, severity, and observation-row references. Affected candidate links carry `conflict_state: detected_requires_review` and conflict IDs; their confidence assessment is capped at `low`. Conflicts are evidence discrepancies, not proof that a device or collector is wrong. Distinct protocols and distinct local interfaces are kept separate to avoid treating normal multi-neighbour or multi-link observations as contradictions. A reviewer must resolve each conflict against independent evidence before approving an affected connection.

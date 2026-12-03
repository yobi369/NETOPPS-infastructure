# End-to-end topology-to-simulation workflow

This workflow connects saved-observation collectors, offline correlation, visual topology review, and the existing simulation engine. It is a review-and-handoff process, not automatic topology promotion.

## 1. Collect and preserve observations

Use bounded, read-only SNMPv3 collectors only against explicitly authorized private management targets. Save each collector's JSON output without editing its observation payload. Combine the records under a version-1 bundle:

```json
{"schema_version":1,"observations":[{"...":"one complete SNMPv3 observation contract record"}]}
```

The bundle is limited to 5 MiB and 10,000 observations. Do not include credentials. Keep topology data inside the institution-approved environment. The fixture `examples/observation-bundle-synthetic.json` is synthetic and contains no real device telemetry.

## 2. Correlate observations

```sh
netopps-correlate examples/observation-bundle-synthetic.json --output topology-candidates.json
```

Inspect the proposal: candidate devices, unresolved neighbour claims, candidate links, observation references, and readiness. A matching reported name is only a correlation hint, not device authentication. Ambiguous or unmatched claims remain unresolved.

## 3. Review in the visual explorer

Open the deployed `/topology/` page or serve `showcase/topology/index.html` locally. Load `topology-candidates.json`.

- Independently verify device identity and decide whether to include each device node.
- Resolve neighbour claims only where independent evidence supports the mapping.
- Confirm both local and remote interface identifiers against approved records or field evidence.
- Inspect row-level observation references and approve or reject each candidate.
- Record reviewer identity and approval reference according to local policy.
- Supply latency and capacity from an approved measurement or engineering source. These values are never inferred from LLDP/CDP.

The static explorer's reviewer attestation is not authentication. It does not establish institutional authority or create a tamper-resistant approval record. Preserve its audit export within the approved review system and require the institution's actual authorization workflow.

## 4. Export and validate simulation input

The explorer exports only approved links whose endpoint nodes are included and whose interface identifiers, latency, and capacity are complete. It emits the existing version-1 simulation topology structure: `schema_version`, `nodes[]` with unique `id`, `role`, `site`, and `links[]` with unique `id`, `source`, `target`, finite non-negative `latency_ms`, positive `capacity_mbps`, and `enabled`.

```sh
netopps topology-report reviewed-topology.json
netopps topology-report reviewed-topology.json --path-from lab-edge-a --path-to lab-access-b
```

The CLI's `NetworkTopology.from_dict` validation is the final schema gate. Missing metrics, duplicate identifiers, self-links, or unknown endpoints are rejected. A successful report means the file is structurally valid for simulation; it does not certify the live network.

## 5. Reproducible automated check

```sh
python -m unittest discover -s tests -v
```

The handoff test correlates the synthetic observation bundle, verifies the proposal remains unverified, then separately loads the synthetic reviewed topology into the simulation engine. It also verifies missing latency or capacity is rejected.

## Synthetic fixture warning

`examples/synthetic-reviewed-topology.json` uses illustrative values (1.25 ms and 1000 Mbps) solely to exercise the software contract. They are not measurements, recommended production settings, or evidence of a real link. Do not reuse them for a real environment.


## Deployed explorer regression check

The Chromium handoff suite normally serves the checked-out explorer locally, keeping pull-request CI deterministic and independent of Vercel availability. To exercise the deployed static explorer with the same sanitized fixture and review/export assertions, run the **CI** workflow manually with the `topology_url` input set to:

```text
https://netopps.vercel.app/topology/
```

The browser test accepts only the canonical HTTPS host `netopps.vercel.app` and the `/topology/` path (with no alternate port, credentials, query or fragment) when a deployed URL is supplied. Every browser request is checked using its parsed scheme, hostname and effective port; URL-prefix matches are not accepted. The suite also includes negative cases for lookalike hosts, user-info host confusion, unexpected ports, alternate/traversal paths, queries and fragments. It loads the synthetic observation bundle from the checked-out repository, performs the review in the browser, downloads topology and audit JSON, and validates the topology with `NetworkTopology.from_dict`. The deployed check does not upload fixture data or make changes to the deployment. Normal pull-request CI continues to use the local static explorer.

A successful deployed check demonstrates that the deployed browser artifact supports the tested synthetic handoff. It does not validate real devices, authenticate the reviewer, or establish operational approval.

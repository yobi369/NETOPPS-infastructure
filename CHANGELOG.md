## Unreleased — Institutional security and evidence verification

- Added the `netopps-security` CLI for reviewer-key rotation and revocation, signed audit-head checkpoints, role-qualified multi-reviewer approval verification, and external evidence-package verification.
- Prevented trust administration workflows from removing the final active trust-administrator role and retained historical signature verification for revoked keys.
- Bounded evidence ZIP verification by entry count, individual and total uncompressed size, compression ratio, and safe path rules; encrypted entries are rejected.
- Verified packaged artifact hashes, provenance digests, reviewer-key fingerprints, approval and audit signatures, and hash-chain continuity without extracting archive contents.
- Added strict package metadata and signature-algorithm checks, CLI tests, and malformed-archive regression coverage.
- Prevented trust-change receipts from overwriting the trust registry or key files and required signed checkpoints to be written outside the pilot workspace.
- Documented institutional key custody, independent checkpoint retention, deployment acceptance, and explicit limits around identity proofing and legal authority.

## Unreleased — Resilience comparison transparency

- Candidate dependency comparisons now report unknown capacity assessments separately from numeric capacity gaps so omitted capacity inputs cannot be mistaken for a modeled improvement.
- Added regression coverage for candidates with incomplete capacity declarations.
- Bounded topology, traffic, scenario-pack, service-dependency, subnet-planning, pilot-manifest, and resilience failure-scenario workloads; optimized disrupted-pair counting and shared failure-domain analysis to linear time and service dependency ordering with a deterministic heap.
- Rejected duplicate JSON object keys across pilot manifests, trust registries, approvals, audit records, policy files, and externally verified evidence packages.
- Validated direct TCP-check targets as numeric IP addresses with valid ports, and prevented private/public key output-path collisions.

## Unreleased — Telecom evaluation and acquisition readiness

- Added a synthetic two-site telecom-style topology with illustrative mobile-data, voice-signalling and mobile-money API service classes.
- Added baseline and candidate dependency models to demonstrate how declared alternate dependencies can change modeled service impact and recovery planning.
- Added an operator-facing walkthrough with reproducible CLI commands, evaluation steps, explicit product boundaries and acceptance gates for a real telecom pilot.
- Added an evidence-led commercial value framework covering analyst effort, dependency coverage, scenario completion, reviewer acceptance and customer-approved financial inputs.
- No Safaricom network data, live telemetry, outage costs, savings, or operational performance claims are included.

## Unreleased — Institutional sales package

- Added a sector-aware product overview for government, universities, telecom operators, and enterprise infrastructure teams, with explicit current-capability boundaries.
- Added community and commercial licensing options and non-binding packaging concepts without invented prices or unsupported product promises.
- Added a customer-specific institutional proposal template covering scope, deliverables, acceptance, fees, licensing, support, security, assumptions, and exclusions.
- Added a discovery and bounded-pilot guide to qualify customer requirements and prevent overpromising hosted, telemetry, control, or certification capabilities.

## Unreleased — Commercial and contributor rights framework

- Added a Contributor License Agreement template that retains contributor ownership while granting the project explicit copyright and scoped patent permissions for dual licensing.
- Updated contribution policy to require CLA acceptance before external contributions are merged into the dual-licensed codebase.
- Added a commercial licence agreement template with schedules for licensed scope, fees, deployment, support, data handling, IP, warranties, liability, and signatures.
- Added a commercial readiness checklist covering ownership, third-party licences, release evidence, customer terms, and current product boundaries.
- Clarified that templates are drafts only, require qualified legal review, and do not create a commercial licence or service-level commitment while unsigned.

# Changelog

All notable changes to NETOPPS are documented here. This project currently uses an early `0.x` version; interfaces may change before a stable release.

## Unreleased

### Added
- Self-contained offline HTML executive resilience briefing export with escaped model values and no external assets or scripts.

### Added
- Correlated multi-asset failure scenarios driven by shared operator-declared failure-domain labels.
- Redundancy-group physical-diversity assessments with traceable evidence references and explicit non-authentication semantics.
- Optional service-level RTO/RPO targets surfaced in recovery plans and used for deterministic recovery-priority tie-breaking.

### Added
- Local JSON inventory validation with deterministic findings and explicit exit codes.
- Duplicate device/network identifiers, duplicate hostnames and management IP checks.
- IPv4/IPv6 CIDR validation and bounded overlap reporting.
- Read-only IPv4/IPv6 subnet allocation planning.
- Explicitly opted-in TCP reachability checks limited to inventory-listed management endpoints.
- Input-size, UTF-8, duplicate JSON-key, and excessive-nesting safeguards.
- Versioned inventory JSON Schema, schema validation tests, and a versioned CLI output contract.
- Python package metadata and `netopps` console entry point.
- CI across Python 3.11, 3.12, and 3.13 with linting, static security analysis, coverage, schema checks, and wheel installation verification.
- Security, contributor, operations, architecture, roadmap, and production-readiness documentation.

### Limitations
- No live device adapters, active discovery, monitoring service, authentication service, persistent storage, or configuration write operations.
- No production deployment or external network lab validation has been completed.
- RTO/RPO targets, failure-domain labels, and diversity evidence are operator-supplied; they are not measured or independently authenticated by NETOPPS.


## Unreleased — Network digital twin foundation

- Added a deterministic, simulation-only topology model with strict node/link validation.
- Added connected-component, isolated-node, degree, and declared-capacity summaries.
- Added lowest-latency path analysis and hypothetical node/link failure simulation.
- Added the topology-report CLI command and a synthetic topology fixture.
- Added regression tests and documented the distinction between modeled inputs and live telemetry.
- No live network discovery, telemetry collection, or configuration changes were introduced.


## Unreleased — Traffic-demand simulation

- Added deterministic single-path traffic assignment using lowest-latency routes.
- Added per-link carried-load, utilization, and capacity-overload estimates.
- Added versioned traffic scenario input, CLI integration, tests, and model-limit documentation.
- Kept all traffic analysis local and simulation-only; no packets are generated and no live telemetry is read.


## Unreleased — Topology comparison and structural risk

- Added deterministic baseline-to-candidate node and link diffs.
- Added iterative articulation-node and bridge-link analysis, including parallel-link handling.
- Added explainable 0–100 structural-fragility scoring with factor-level evidence and documented weights.
- Added `topology-diff` and `topology-risk` CLI commands with local-only regression tests.
- Scores are heuristics, not outage probabilities; no live telemetry or network operations are involved.


## Unreleased — Multi-site failure scenario packs

- Added versioned scenario packs for whole-site, node, and link failures.
- Added deterministic before/after component and surviving-node connectivity impact reports.
- Added multi-site synthetic topology and failure scenario examples, CLI command, tests, and documentation.
- Site failures remove all nodes carrying the exact target site label in the simulated state only.
- Added optional traffic-demand impact analysis per failure scenario, including failed endpoints, route loss, newly affected Mbps, and residual routed demand.
- Added CLI integration and regression coverage proving the feature performs no network I/O and does not mutate the baseline topology.
- Added backward-compatible service identity, criticality classes, and bounded dependency weights to traffic-demand simulation.
- Failure scenario reports now include weighted impact per affected demand and deterministic affected-service summaries.
- Documented the formula, defaults, examples, and limits; no business metadata is inferred and no live telemetry is accessed.

- Added a versioned, explicit service dependency graph for service-to-service and service-to-infrastructure relationships.
- Failure scenarios now report available, degraded, and unavailable services, including cascading required dependencies and optional dependency degradation.
- Added CLI integration, strict reference/cycle validation, synthetic dependency examples, and documented simulation-only boundaries.
- Corrected service dependency evaluation so links incident to failed nodes/sites are unavailable to dependent services; added regression tests for node, site, and pre-disabled link cases.


## Unreleased — Institutional dependency-impact intelligence

- Added paired institution identity metadata to service dependency records.
- Added deterministic infrastructure-to-service failure paths and direct/transitive impact classification.
- Added distinct additional-path counts while retaining per-dependency causal evidence.
- Added institution-level aggregation and ranking using unique affected service priority weights.
- Preserved required/optional dependency state semantics and the existing scenario CLI contract.
- Added regression coverage for recursive propagation, multiple causal paths, institutional ranking, identity validation, non-mutation, and optional-dependency degradation.


## Unreleased — Institutional resilience and redundancy intelligence

- Added explicit OR-semantics redundancy groups for alternative service dependencies while preserving existing ungrouped dependency behavior.
- Added failover activation and remaining declared capacity reporting.
- Added optional service capacity requirements and explicit capacity-adequacy/unknown reporting.
- Added validation for mixed required/optional members in a redundancy group.
- Added regression tests for successful failover, capacity shortfall, total redundancy exhaustion, optional groups, and invalid group contracts.
- Extended the synthetic institutional example and documented the simulation-only limits of declared redundancy and capacity.


## Unreleased — Resilience optimization and recovery planning

- Added a deterministic resilience assessment for operator-declared institutional service dependencies.
- Ranked single infrastructure dependency failure domains by modeled service impact and generated conditional redundancy recommendations.
- Assessed declared failover capacity under each modeled single-dependency failure and reported numeric gaps or unknown inputs.
- Added deterministic recovery priorities based on declared criticality and dependency weights, plus an executive assessment summary.
- Added the `resilience-report` CLI, regression tests, and documented model assumptions and limitations.
- Recommendations are planning hypotheses; no physical independence, successful failover, restoration time, or live state is claimed.


## Unreleased — Evidence freshness and confidence decay

- Added an explicit timezone-aware `--reference-time` to observation correlation so freshness calculations are reproducible and do not silently use the host clock.
- Classified neighbour evidence as fresh, ageing, stale, or future-dated and retained original timestamps and provenance.
- Added conservative confidence decay factors and a clearly non-probabilistic heuristic confidence index.
- Displayed freshness state and observation age in the local topology explorer.
- Kept stale and future-dated candidates reviewable; freshness never marks a link disconnected or automatically approves/rejects/removes a candidate.
- Added deterministic unit and Chromium browser regression coverage and documented the freshness policy.

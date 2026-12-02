# Read-only SNMPv3 system identity collection

NETOPPS provides an opt-in, single-target SNMPv3 collector for the standard SNMP system group. It uses authentication and privacy (authPriv), requests only sysDescr.0, sysObjectID.0, sysUpTime.0, and sysName.0, and emits a versioned observation. Interface and neighbor tables are not included in this increment.

## Authorization and scope

- Use only devices and management networks for which documented authorization exists.
- Targets must be numeric RFC1918 IPv4 or IPv6 ULA addresses. DNS names and public, link-local, loopback, and documentation addresses are rejected.
- The CLI requires --allow-network. This is an operator acknowledgement, not proof of authorization.
- The collector sends SNMP GET requests only; it has no SET operation.
- UDP port 161 is fixed. Timeout is bounded to 0.2–3 seconds and retries to 0–2.
- SNMPv1, SNMPv2c, and unauthenticated SNMPv3 are unsupported.

## Install

Install the optional extra in a controlled Python environment:

    python -m pip install '.[snmp]'

The core package remains usable without the optional SNMP dependency.

## Credentials

Provide a dedicated least-privilege SNMPv3 user with read-only access to the system group. Supply its username and authentication/privacy keys through environment variables:

Configure NETOPPS_SNMP_USERNAME, NETOPPS_SNMP_AUTH_KEY, and NETOPPS_SNMP_PRIVACY_KEY through the institution's approved secret manager or ephemeral environment injection, then run:

    netopps-snmp-identity --target 192.168.10.10 --allow-network

Do not put keys in command-line arguments, source files, shell history, issue reports, logs, or Git. Use the institution's approved secret store or ephemeral environment injection. Rotate credentials according to policy. The CLI does not echo credential values.

The initial supported protocol profile is SHA authentication with AES-128 privacy. Confirm the device and institutional policy support this profile; do not weaken device security to accommodate the collector.

## Observation contract

Each result contains schema_version, source, target, UTC observed_at, object_type, confidence, verification_state, values, and inventory_effect. SNMP-reported values use confidence=reported and verification_state=unverified. The collector never writes to authoritative inventory. An operator must independently verify ownership and identity before reconciliation.

## Limits and next increments

This is a single-target identity read, not fleet discovery, interface inventory, LLDP/CDP neighbor discovery, monitoring, alerting, or device management. Next increments add bounded IF-MIB interface reads, then neighbor observations with provenance and explicit reconciliation review. CI uses mocked SNMP transport; passing CI does not demonstrate compatibility with a real vendor agent. Perform authorized lab acceptance across target vendors and firmware before operational reliance.

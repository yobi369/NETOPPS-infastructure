# Authorized Network Discovery

## Purpose and current scope

The `netopps-discover` command is the first active discovery primitive in NETOPPS. It performs bounded TCP connection attempts against an explicitly supplied private CIDR scope. It can identify IP addresses that accept one or more selected TCP ports.

This is endpoint discovery, not full device discovery. It does not infer a device's identity, vendor, operating system, role, interfaces, or topology. A listening port is only an observation. Operators must verify ownership and identity before importing observations into the authoritative inventory.

## Safety controls

- Explicit `--allow-network` acknowledgement is mandatory.
- Every target must be inside an explicitly supplied RFC1918 IPv4 or IPv6 Unique Local Address CIDR.
- Public, link-local, loopback, multicast, and unspecified address ranges are not accepted as scopes.
- The combined scope is limited to 256 addresses.
- One to eight TCP ports may be selected; defaults are 22, 23, 80, 443, 445 and 3389.
- Per-port timeout is bounded to 0.1–1.5 seconds and concurrency to 16 workers.
- The probe performs TCP handshakes only. It sends no application payload, credentials, protocol negotiation, exploit traffic, or configuration commands.
- Results are observations, not proof that a device is healthy or that a service is safe.
- Run only against networks for which the operator has documented authorization and an approved maintenance/security window.

## Usage

Install the package, then run a small authorized lab scope:

```bash
netopps-discover --scope 192.168.10.0/29 --allow-network
```

Select ports and save a report:

```bash
netopps-discover --scope 10.20.1.0/28 --ports 22,80,443 --timeout 0.4 --allow-network --output discovery.json
```

The output includes the exact scope, number of addresses examined, selected ports, discovered endpoint addresses, open TCP ports, and explicit limitations. It deliberately marks identity as unverified. The output is not silently merged into the inventory.

## What comes next

1. Add protocol-aware, read-only SNMPv3 inventory collection with credential references supplied by a secrets provider (never command-line secrets or committed credentials).
2. Add ARP/neighbor and LLDP/CDP topology observations through platform-specific adapters.
3. Normalize observations into versioned inventory records with provenance, timestamps, confidence and conflict handling.
4. Add scheduled collection and monitoring only after the adapter and storage contracts are reviewed.
5. Add device configuration adapters only after dry-run plans, approval, post-change verification and tested rollback exist.

## Acceptance requirements

- Unit tests prove scope, address-count, port-count and timeout bounds.
- Socket behavior is mocked in CI; CI must never probe an external network.
- A separate authorized lab acceptance test is required before operational use.
- Discovery results must remain distinguishable from verified inventory.

# Read-only IF-MIB interface observations

NETOPPS can collect a bounded interface snapshot from one explicitly authorized device using SNMPv3 authPriv. This increment reads IF-MIB interface indexes and selected ifEntry columns; it does not configure interfaces or promote observations into the authoritative inventory.

## Scope and safety

- One numeric RFC1918 IPv4 or IPv6 ULA management address per invocation.
- Requires explicit `--allow-network` acknowledgement. This is not proof of authorization.
- SNMPv3 SHA authentication and AES-128 privacy only; UDP port 161.
- Credentials are read from `NETOPPS_SNMP_USERNAME`, `NETOPPS_SNMP_AUTH_KEY`, and `NETOPPS_SNMP_PRIVACY_KEY`. Do not pass secrets in command-line arguments or store them in source control.
- Timeout is bounded to 0.2–3 seconds and retries to 0–2.
- At most 64 interface indexes are collected. An additional GETNEXT determines whether the table was truncated.
- Interface indexes are discovered from the IF-MIB `ifIndex` column; they are not assumed to be contiguous.
- The implementation uses GETNEXT for the bounded index walk and batched GET requests for selected columns. No unbounded table walk is performed.

## Collected columns

For each discovered index, the collector requests `ifDescr`, `ifType`, `ifMtu`, `ifSpeed`, `ifPhysAddress`, `ifAdminStatus`, `ifOperStatus`, `ifInOctets`, and `ifOutOctets`.

The 32-bit octet counters are snapshots, not rates. Counter wrap and device-specific interface semantics must be considered by downstream analysis. This increment does not calculate throughput or continuously poll devices.

## Usage

Install the optional dependency with `python -m pip install '.[snmp]'`. Configure the three SNMPv3 credential environment variables through an approved secret manager or ephemeral environment injection, then run:

`netopps-snmp-interfaces --target 192.168.10.10 --allow-network --max-interfaces 64`

The JSON observation includes the reported interface count, collected count, truncation state, count-mismatch indicator, interface indexes, and selected column values. It is marked `confidence=reported`, `verification_state=unverified`, and `inventory_effect=none`.

## Validation boundary

CI uses mocked SNMP functions and validates bounds, sparse indexes, credential handling, target restrictions, and observation metadata. CI does not contact a real device. Before operational use, run authorized lab acceptance against supported vendor/firmware combinations and verify the returned interface semantics. LLDP/CDP neighbor collection is a separate future increment.

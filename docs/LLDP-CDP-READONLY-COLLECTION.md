# Read-only LLDP/CDP neighbor observations

NETOPPS can collect bounded neighbor records from one explicitly authorized private management address using SNMPv3 authPriv. LLDP uses the standard LLDP-MIB remote systems table. CDP uses Cisco's CDP-MIB cache table and is available only when the target exposes that MIB.

## Scope and safety

- One numeric RFC1918 IPv4 or IPv6 ULA target per invocation.
- Requires explicit `--allow-network` acknowledgement. This flag records operator acknowledgement; it does not establish authorization.
- SNMPv3 SHA authentication and AES-128 privacy only, over UDP port 161.
- Credentials are read from `NETOPPS_SNMP_USERNAME`, `NETOPPS_SNMP_AUTH_KEY`, and `NETOPPS_SNMP_PRIVACY_KEY`. Do not put secrets in command-line arguments, logs, documentation, or source control.
- Timeout is bounded to 0.2–3 seconds; retries to 0–2.
- At most 128 neighbor rows are collected per invocation. A final GETNEXT request detects whether the row cap truncated the table.
- LLDP table indexes are the compound `timeMark.localPortNum.remIndex`; CDP indexes are `ifIndex.deviceIndex`. Index components are parsed numerically and not assumed contiguous.
- Collection uses GETNEXT only for bounded index enumeration and GET requests for selected row columns. It performs no SNMP SET and does not configure devices.

## Collected data

LLDP observations include chassis-ID and port-ID subtypes/values, port description, system name/description, and supported/enabled capabilities.

CDP observations include address type/value, software version, device ID, remote port, platform, capabilities, and native VLAN where the MIB exposes them.

Neighbor identifiers, addresses, platform details, and topology relationships can be sensitive institutional network information. Store and share resulting JSON only through approved channels.

## Usage

Install the optional SNMP dependency:

```sh
python -m pip install '.[snmp]'
```

Inject the three credential environment variables through an approved secret manager or ephemeral environment mechanism, then collect LLDP:

```sh
netopps-snmp-neighbors --target 192.168.10.10 --protocol lldp --allow-network
```

Or collect CDP from a device that supports the Cisco CDP-MIB:

```sh
netopps-snmp-neighbors --target 192.168.10.10 --protocol cdp --allow-network --max-neighbors 64
```

Each result is a versioned observation marked `confidence=reported`, `verification_state=unverified`, and `inventory_effect=none`. It is not an authoritative topology update and does not prove the identity, ownership, or trustworthiness of a neighbor.

## Validation boundary

CI uses a deterministic fake SNMP agent and mocked collection calls to test compound indexes, sparse rows, row caps, target restrictions, credential requirements, and provenance metadata. CI does not contact a real device. Vendor/firmware MIB compatibility, index behavior, and returned value semantics require authorized lab validation. LLDP and CDP may be disabled or filtered by device configuration, and not every vendor exposes both MIBs.

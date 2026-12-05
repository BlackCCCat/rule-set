#!/usr/bin/env python3
"""Convert Google's published address space minus Cloud customer ranges to rules."""

import ipaddress
import json
import sys
from pathlib import Path


def read_prefixes(path):
    groups = {4: [], 6: []}
    for entry in json.loads(Path(path).read_text(encoding="utf-8"))["prefixes"]:
        network = ipaddress.ip_network(entry.get("ipv4Prefix") or entry["ipv6Prefix"])
        groups[network.version].append(network)
    if not all(groups.values()):
        raise ValueError(f"{path}: expected both IPv4 and IPv6 prefixes")
    return groups


def subtract(google, cloud):
    networks = list(ipaddress.collapse_addresses(google))
    for customer in ipaddress.collapse_addresses(cloud):
        retained = []
        for network in networks:
            if not network.overlaps(customer):
                retained.append(network)
            elif not network.subnet_of(customer):
                retained.extend(network.address_exclude(customer))
        networks = retained
    return ipaddress.collapse_addresses(networks)


if __name__ == "__main__":
    google = read_prefixes(sys.argv[1])
    cloud = read_prefixes(sys.argv[2])
    for version, rule_type in ((4, "IP-CIDR"), (6, "IP-CIDR6")):
        networks = list(subtract(google[version], cloud[version]))
        if not networks:
            raise SystemExit(f"No Google service IPv{version} prefixes left")
        for network in networks:
            print(f"{rule_type},{network},no-resolve")

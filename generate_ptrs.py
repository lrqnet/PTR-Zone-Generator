#!/usr/bin/env python3
"""
generate_ptrs.py

Generate a BIND-compatible reverse (PTR) zone file for an IPv4 block.
Default label format: {o1}-{o2}-{o3}-$ (e.g. 10-11-12-1.example.com.)

Usage examples:
  python3 generate_ptrs.py --domain example.com --ns1 ns1.example.com --ns2 ns2.example.com --range 10.11.12.1-255
  python3 generate_ptrs.py --domain example.com --ns1 ns1.example.com --ns2 ns2.example.com --range 10.11.12.$ --label-template "100-11-12-$"
  python3 generate_ptrs.py --domain example.com --ns1 ns1.example.com --ns2 ns2.example.com --range 10.11.12.0/24
"""

import argparse
from datetime import datetime, timezone
import ipaddress
import os
import sys

def parse_ip_range(ip_range):
    """Return a list of IP strings according to supplied format."""
    ip_range = ip_range.strip()
    # CIDR
    if '/' in ip_range:
        try:
            net = ipaddress.ip_network(ip_range, strict=False)
            # ipaddress.hosts() yields usable hosts (excludes network/broadcast)
            return [str(ip) for ip in net.hosts()]
        except Exception as e:
            raise ValueError(f"Invalid CIDR: {e}")

    parts = ip_range.split('.')
    # Placeholder style: e.g. "10.11.12.$"
    if '$' in ip_range:
        base = ip_range.replace('$', '')
        # default expand 1..255 inclusive
        return [f"{base}{i}" for i in range(1, 256)]

    # Range in last octet: e.g. "10.11.12.1-25"
    last = parts[-1]
    if '-' in last:
        try:
            base = '.'.join(parts[:-1])
            start_s, end_s = last.split('-', 1)
            start = int(start_s)
            end = int(end_s)
            if not (0 <= start <= 255 and 0 <= end <= 255 and start <= end):
                raise ValueError("range must be between 0 and 255 and start <= end")
            return [f"{base}.{i}" for i in range(start, end + 1)]
        except Exception as e:
            raise ValueError(f"Invalid range format: {e}")

    # Single IP
    try:
        ipaddress.ip_address(ip_range)
        return [ip_range]
    except Exception:
        raise ValueError("Unrecognized ip range format. Use CIDR, placeholder with $, or last-octet range (e.g. 10.11.12.1-25).")

def build_label(template, o1, o2, o3, last):
    """
    Build the left-hand label according to template.
    Template options:
      - default: "{o1}-{o2}-{o3}-$"  -> uses octets
      - if template contains {o1}/{o2}/{o3}/{last} -> will format()
      - otherwise will replace literal '$' with last octet
    """
    if '{' in template:
        # allow template like "{o1}-{o2}-{o3}-$" or "{o1}.{o2}.{o3}-{last}"
        try:
            formatted = template.format(o1=o1, o2=o2, o3=o3, last=last)
        except Exception as e:
            # fallback to simple replacement if format fails
            formatted = template.replace('$', last)
        return formatted.replace('$', last)
    else:
        return template.replace('$', last)

def generate_zone(domain, ns1, ns2, ip_range, output_prefix, label_template):
    # normalize domain and nameservers to include trailing dot
    domain = domain.rstrip()
    if not domain.endswith('.'):
        domain = domain + '.'
    ns1 = ns1.rstrip('. ') + '.'
    ns2 = ns2.rstrip('. ') + '.'

    ips = parse_ip_range(ip_range)
    if not ips:
        raise SystemExit("No IPs to process.")

    # reversed zone name (e.g. "12.11.10.in-addr.arpa")
    sample_octets = ips[0].split('.')
    reversed_zone = '.'.join(reversed(sample_octets[:-1])) + ".in-addr.arpa"

    # timezone-aware serial
    serial = datetime.now(timezone.utc).strftime("%Y%m%d01")

    header = (
        f"$TTL 3600\n"
        f"@   IN  SOA {ns1} hostmaster.{domain} (\n"
        f"        {serial} ; Serial\n"
        f"        3600     ; Refresh\n"
        f"        1800     ; Retry\n"
        f"        1209600  ; Expire\n"
        f"        86400 )  ; Minimum TTL\n"
        f";\n"
        f"    IN  NS  {ns1}\n"
        f"    IN  NS  {ns2}\n\n"
    )

    lines = [header]
    for ip in ips:
        o1, o2, o3, o4 = ip.split('.')
        label = build_label(label_template, o1, o2, o3, o4)
        # ensure fqdn ends with dot: label + '.' + domain (domain already has trailing dot)
        fqdn = f"{label}.{domain}"
        # left hand side for PTR should be last octet only (relative name)
        lines.append(f"{o4}\tIN\tPTR\t{fqdn}\n")

    output_file = f"{output_prefix}.{reversed_zone}.fqdn"
    with open(output_file, "w") as f:
        f.writelines(lines)

    print(f"Generated PTR zone: {output_file}  (records: {len(ips)})")
    return output_file

def main():
    parser = argparse.ArgumentParser(description="Generate reverse DNS (PTR) zone files.")
    parser.add_argument("--domain", required=True, help="Base domain, e.g. example.com")
    parser.add_argument("--ns1", required=True, help="Primary nameserver, e.g. ns1.example.com")
    parser.add_argument("--ns2", required=True, help="Secondary nameserver, e.g. ns2.example.com")
    parser.add_argument("--range", required=True, help="IP range: 10.11.12.1-25  OR 10.11.12.$  OR 10.11.12.0/24")
    parser.add_argument("--output", default="db", help="Output filename prefix (default: db)")
    parser.add_argument("--label-template", default="{o1}-{o2}-{o3}-$",
                        help="Label template. Use {o1},{o2},{o3},{last} for octets or use $ as last-octet placeholder. "
                             "Default: '{o1}-{o2}-{o3}-$' -> e.g. 10-11-12-1")

    args = parser.parse_args()

    try:
        generate_zone(args.domain, args.ns1, args.ns2, args.range, args.output, args.label_template)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()

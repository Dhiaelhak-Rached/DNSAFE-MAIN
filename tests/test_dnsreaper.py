r"""Quick standalone test for the DNSReaper integration.

Usage:
    .venv/Scripts/python.exe test_dnsreaper.py subdomain1 subdomain2 ...

Examples:
    # Test with a single domain (should return 0 findings for a healthy domain)
    .venv\Scripts\python.exe test_dnsreaper.py example.com

    # Test with the can-i-take-over.online lab (get targets from the lab UI)
    .venv\Scripts\python.exe test_dnsreaper.py s3-target.can-i-take-over.online

    # Test with your own intentionally vulnerable subdomain
    # (create a CNAME on your domain pointing to nonexistent-user.github.io)
    .venv\Scripts\python.exe test_dnsreaper.py vuln.yourdomain.com
"""

import sys
from website.dnsreaper import run_dnsreaper


def main():
    if len(sys.argv) < 2:
        print("Usage: python test_dnsreaper.py <subdomain1> [subdomain2] ...")
        print()
        print("Legal practice labs you can target:")
        print("  https://can-i-take-over.online/  (active, allows automated scanning)")
        print()
        print("DIY test:")
        print("  If you own a domain, create a CNAME like:")
        print("    test-subdomain.yourdomain.com -> nonexistent-12345.github.io")
        print("  Then run: python test_dnsreaper.py test-subdomain.yourdomain.com")
        sys.exit(1)

    subdomains = sys.argv[1:]
    print(f"[*] Scanning {len(subdomains)} subdomain(s) with DNSReaper...\n")

    result = run_dnsreaper(subdomains)

    print(f"Status : {result.status}")
    if result.error:
        print(f"Error  : {result.error}")
    print(f"Findings: {len(result.findings)}")

    if result.findings:
        print("\n--- DETAILS ---")
        for i, f in enumerate(result.findings, 1):
            print(f"\n[{i}]")
            print(f"  Domain      : {f.get('domain')}")
            print(f"  Signature   : {f.get('signature')}")
            print(f"  Confidence  : {f.get('confidence')}")
            print(f"  Info        : {f.get('info')}")
            print(f"  More Info   : {f.get('more_info_url')}")
    else:
        print("\nNo takeover vulnerabilities detected.")


if __name__ == "__main__":
    main()

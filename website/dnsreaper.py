from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field

# Pinned image (current `latest`). Use a digest pin for full immutability:
# "punksecurity/dnsreaper@sha256:6bd99203cf59f7137418f676d1dbf69cdc3193a808b2d91b420f5f9f33255649"
DNSREAPER_IMAGE = "punksecurity/dnsreaper:2.0.3"
DNSREAPER_TIMEOUT = 300  # seconds


@dataclass
class DnsReaperResult:
    """Outcome of a dnsReaper run.

    status is one of:
      "ok"             - dnsReaper ran; `findings` holds the parsed results.
      "error"          - dnsReaper failed or produced unparseable output.
      "timeout"        - the run exceeded the timeout.
      "docker_missing" - the docker executable was not found.
    """
    status: str
    findings: list = field(default_factory=list)
    error: str | None = None


def run_dnsreaper(subdomains, timeout=DNSREAPER_TIMEOUT):
    """Scan `subdomains` for subdomain-takeover risks with dnsReaper.

    dnsReaper runs in Docker and performs its own DNS resolution, so the raw
    subdomain list is all it needs. The input and output files both live in a
    single per-call temporary directory, which is the only path mounted into
    the container and is removed automatically when the call returns.

    Returns a DnsReaperResult. This function does not raise for the expected
    failure modes (docker missing, timeout, bad output) -- it reports them via
    the result's `status`/`error` fields instead.
    """
    if not subdomains:
        return DnsReaperResult(status="ok", findings=[])

    with tempfile.TemporaryDirectory(prefix="dnsreaper_") as scratch:
        # Input and output deliberately share the scratch directory: it is the
        # explicit, documented work area, not a hidden coupling on a caller path.
        input_path = os.path.join(scratch, "subdomains.txt")
        output_path = os.path.join(scratch, "findings.json")

        with open(input_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(subdomains) + "\n")

        cmd = [
            "docker", "run", "--rm",
            "-v", f"{scratch}:/data",
            DNSREAPER_IMAGE,
            "file",
            "--filename", "/data/subdomains.txt",
            "--out", "/data/findings.json",
            "--out-format", "json",
            "--nocolour",
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except FileNotFoundError:
            return DnsReaperResult(
                status="docker_missing",
                error="Docker is not installed or not in PATH.",
            )
        except subprocess.TimeoutExpired:
            return DnsReaperResult(status="timeout", error="dnsReaper timed out.")

        if result.returncode != 0:
            err = (result.stderr or result.stdout or "").strip()
            return DnsReaperResult(
                status="error",
                error=err or "dnsReaper exited with an error.",
            )

        # Clean exit but no output file means dnsReaper had nothing to report.
        if not os.path.exists(output_path):
            return DnsReaperResult(status="ok", findings=[])

        with open(output_path, "r", encoding="utf-8") as f:
            content = f.read().strip()

        # An empty file, or the lone "]" dnsReaper writes for zero findings,
        # both mean "ran fine, nothing found".
        if not content or content in ("]", "[]"):
            return DnsReaperResult(status="ok", findings=[])

        try:
            findings = json.loads(content)
        except json.JSONDecodeError:
            return DnsReaperResult(
                status="error",
                error="Could not parse dnsReaper JSON output.",
            )

        if isinstance(findings, dict):
            findings = [findings]
        return DnsReaperResult(status="ok", findings=findings)

from flask import Blueprint, render_template, request, flash
from flask_login import current_user, login_required
from . import db
from .models import TakeoverFinding
from .dnsreaper import run_dnsreaper
import subprocess
import re

views = Blueprint('views', __name__)

DOMAIN_REGEX = re.compile(r'^[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?)+$')
SUBDOMAIN_REGEX = re.compile(r'^[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?)*$')

# Upper bound on subdomains handed to dnsReaper in a single scan.
MAX_TAKEOVER_HOSTS = 500


@views.route('/', methods=['GET', 'POST'])
@views.route('/home', methods=['GET', 'POST'])
@login_required
def home():
    name = current_user.username
    domain = ""
    subdomains = []
    takeover_findings = []

    if request.method == 'POST':
        domain = request.form.get("domain", "").strip().lower()

        if not domain:
            flash("Please enter a domain.", category="error")
        elif not DOMAIN_REGEX.match(domain):
            flash("Invalid domain format.", category="error")
        else:
            # Step 1: Discover subdomains with subfinder
            try:
                result = subprocess.run(
                    ["subfinder", "-d", domain, "-silent"],
                    capture_output=True,
                    text=True,
                    timeout=120
                )
                if result.returncode != 0:
                    flash("Subfinder encountered an error.", category="error")
                    return render_template("home.html", name=name, domain=domain,
                                           subdomains=subdomains, takeover_findings=takeover_findings)

                subdomains = list(dict.fromkeys(
                    line.strip() for line in result.stdout.splitlines()
                    if line.strip() and SUBDOMAIN_REGEX.match(line.strip())
                ))
            except subprocess.TimeoutExpired:
                flash("Subfinder timed out. Try again later.", category="error")
                return render_template("home.html", name=name, domain=domain,
                                       subdomains=subdomains, takeover_findings=takeover_findings)
            except FileNotFoundError:
                flash("Subfinder is not installed or not in PATH.", category="error")
                return render_template("home.html", name=name, domain=domain,
                                       subdomains=subdomains, takeover_findings=takeover_findings)

            if not subdomains:
                flash("No subdomains found.", category="info")
                return render_template("home.html", name=name, domain=domain,
                                       subdomains=subdomains, takeover_findings=takeover_findings)

            # Step 2: Scan the full subdomain list for takeover risks with
            # dnsReaper. dnsReaper does its own DNS resolution, so the raw
            # subfinder output is fed straight in.
            if len(subdomains) > MAX_TAKEOVER_HOSTS:
                flash(f"Too many subdomains for takeover scan (max {MAX_TAKEOVER_HOSTS}). "
                      "Skipping dnsReaper.", category="warning")
            else:
                scan = run_dnsreaper(subdomains)

                if scan.status == "ok":
                    # Overwrite previous findings for this user + domain
                    TakeoverFinding.query.filter_by(
                        user_id=current_user.id, domain=domain
                    ).delete(synchronize_session=False)

                    for finding in scan.findings:
                        tf = TakeoverFinding(
                            user_id=current_user.id,
                            domain=domain,
                            subdomain=finding.get('domain'),
                            signature=finding.get('signature'),
                            info=finding.get('info'),
                            confidence=finding.get('confidence'),
                            more_info_url=finding.get('more_info_url')
                        )
                        db.session.add(tf)
                    db.session.commit()

                    takeover_findings = scan.findings
                elif scan.status == "timeout":
                    flash("dnsReaper timed out. Try again later.", category="error")
                elif scan.status == "docker_missing":
                    flash("Docker is not installed or not in PATH.", category="error")
                else:
                    flash(f"dnsReaper error: {scan.error}", category="error")

    return render_template("home.html", name=name, domain=domain,
                           subdomains=subdomains, takeover_findings=takeover_findings)

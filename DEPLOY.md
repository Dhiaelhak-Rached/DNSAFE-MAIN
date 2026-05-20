# Deploying DNSAFE to your VPS

This guide assumes:
- **VPS:** Ubuntu 22.04 or 24.04, with root SSH access
- **Domain:** `dnsafe.io` bought at Namecheap
- **Repo:** https://github.com/Dhiaelhak-Rached/DNSAFE-MAIN.git

---

## Step 1 — Point your Namecheap domain to your VPS

1. Note your **VPS public IPv4 address** (e.g. `203.0.113.42`).
2. Sign in to Namecheap → **Domain List** → next to `dnsafe.io` click **Manage**.
3. Open the **Advanced DNS** tab.
4. **Delete** the default "Parking Page" / CNAME records that Namecheap auto-creates.
5. Add these two records:

   | Type        | Host  | Value (your VPS IP) | TTL       |
   |-------------|-------|---------------------|-----------|
   | `A Record`  | `@`   | `203.0.113.42`      | Automatic |
   | `A Record`  | `www` | `203.0.113.42`      | Automatic |

6. Save. DNS usually propagates in 5–30 minutes. Verify from your laptop:

   ```bash
   dig +short dnsafe.io
   dig +short www.dnsafe.io
   ```

   Both should return your VPS IP. **Do not run the deploy script until they do** — Let's Encrypt will fail otherwise.

---

## Step 2 — Push your repo to GitHub

Make sure the code in this directory (with the new `requirements.txt`, `wsgi.py`, and `deploy.sh`) is pushed to:

```
https://github.com/Dhiaelhak-Rached/DNSAFE-MAIN.git
```

From this folder:

```bash
git add requirements.txt wsgi.py deploy.sh DEPLOY.md
git commit -m "Add VPS deployment script"
git push origin main
```

---

## Step 3 — Run the deploy script on your VPS

SSH into your VPS as root (or a sudo user):

```bash
ssh root@203.0.113.42
```

Then:

```bash
# Grab just the deploy script (it clones the rest of the repo itself)
curl -fsSL https://raw.githubusercontent.com/Dhiaelhak-Rached/DNSAFE-MAIN/main/deploy.sh -o deploy.sh
sudo bash deploy.sh
```

The script is **idempotent** — running it again pulls the latest code, restarts the service, and renews configuration without breaking anything.

When it finishes you should see:

```
[deploy] Deployment complete.
    Site: https://dnsafe.io
```

Open `https://dnsafe.io` in a browser — you should see your Flask app with a valid green padlock.

---

## Useful operations after deploy

```bash
# View live application logs
journalctl -u dnsafe -f

# Restart the app (e.g. after pulling new code)
sudo systemctl restart dnsafe

# Pull new code and restart
cd /opt/dnsafe && sudo git pull && sudo systemctl restart dnsafe

# Renew SSL manually (auto-renews via cron already)
sudo certbot renew

# Check nginx is OK
sudo nginx -t && sudo systemctl reload nginx
```

---

## Troubleshooting

**Certbot fails with "DNS problem".**
DNS hasn't propagated yet. Wait, verify with `dig`, then run:
```bash
sudo certbot --nginx -d dnsafe.io -d www.dnsafe.io --redirect
```

**`502 Bad Gateway` in browser.**
Gunicorn isn't running. Check:
```bash
sudo systemctl status dnsafe
journalctl -u dnsafe -n 100 --no-pager
```

**dnsReaper scans fail.**
The app runs `docker run punksecurity/dnsreaper`. The script adds the `dnsafe` user to the `docker` group, but if you just installed Docker you may need to restart the service so the group takes effect:
```bash
sudo systemctl restart dnsafe
```

**Need to change the domain later.**
Edit the top of `deploy.sh` and re-run it, or edit `/etc/nginx/sites-available/dnsafe` and run `sudo certbot --nginx -d newdomain`.

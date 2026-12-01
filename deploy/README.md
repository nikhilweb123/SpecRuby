# Test deployment on one server

For **client testing (UAT) only**. The application is not production ready:

- No email delivery: invitation and password-reset emails are not sent. Use the server commands below.
- Sign-up is open to anyone who has the address.
- Backups are manual, restore has not been rehearsed, and there is no monitoring.
- No virus scanning of uploads.

Do not upload confidential drawings unless their owner has agreed to this.

This setup has **not yet been run on a real server**, and the images have not been built on ARM64.

## 1. Server

Ubuntu 24.04 with a public IP. Allow at least 2 CPUs, 8 GB RAM and 50 GB disk (a recommendation, not a measured
minimum). A free option is an Oracle Cloud Always Free Ampere A1 (ARM64) machine; check the current free limits and
terms before creating it.

In the cloud provider's network rules, allow inbound TCP **80** and **443**. Keep SSH (22) as it is. Open nothing else.

## 2. Domain

Create a free subdomain (for example at duckdns.org) and point it to the server's public IP.

## 3. Install

```bash
git clone https://github.com/nikhilweb123/SpecRuby.git
cd SpecRuby
bash deploy/setup.sh your-name.duckdns.org
```

The script installs Docker if needed, creates `deploy/.env` with new secrets, builds and starts the application.
It does not load demo data (that is refused in production).

**Copy `deploy/.env` somewhere safe at once.** If `STORAGE_ENCRYPTION_KEY` is lost, uploaded files cannot be opened.

## 4. Accounts

Open `https://your-name.duckdns.org` and register the client's organisation. That account is the owner.

For the commands below, first set:

```bash
dc="sudo docker compose -f deploy/docker-compose.deploy.yml --env-file deploy/.env"
```

| Task | Command |
|---|---|
| Add a colleague | `$dc exec api python -m app.cli add-member owner@client.com user@client.com "Full Name" engineer` |
| Reset a password | `$dc exec api python -m app.cli reset-password user@client.com` |
| Make a platform admin (to change plans and credits) | `$dc exec api python -m app.cli make-platform-admin you@yourcompany.com` |

Roles: `org_owner`, `org_admin`, `engineer`, `estimator`, `viewer`. The first two commands print a generated password
once; send it to the person privately. The plan's user limit applies. Register your own account before making it a
platform admin.

A new organisation starts on a trial plan with limited users and credits. Check the limits on the organisation and plan
screen before the client starts.

## 5. Day to day

| Task | Command |
|---|---|
| Status | `$dc ps` |
| Logs | `$dc logs --tail 100 api worker` |
| Update to the latest code | `git pull && bash deploy/setup.sh` |
| Backup (then copy the files off the server) | `bash deploy/backup.sh` |
| Stop (data is kept) | `$dc down` |

Never run `down -v`: it deletes the database and all uploaded files.

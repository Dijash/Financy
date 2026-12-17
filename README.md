# FINANCY — Personal Monthly Money Tracker (Nepali BS + Neobrutalist UI)

**Financy** is a self-hosted, admin-only personal finance tracker built with Django and a custom Neobrutalist CSS design system. It runs natively on the **Nepali Bikram Sambat (BS)** calendar, tracks monthly salary, daily expenses, recurring EMIs/bills, third-party payers (IOUs), and generates **brutalist-styled monthly PDF statements** with automated end-of-month email delivery.

## Key Features

- **Nepali BS-Native Calendar & Month Navigation**: Full 7-column (`SUN`–`SAT`) Bikram Sambat calendar with Saturday holiday highlighting, AD date sub-labels, and clickable event markers (`Salary Received`, `Bill / Rent Due`, `Bonus / Extra Income`, `Reminder / Note`).
- **EMI & Fixed Commitments**: Track loan tenures (`INSTALLMENT X/Y • Z LEFT`), mark EMIs as paid/unpaid (auto-creating/undoing linked `EMI` expenses), and reserve unpaid EMIs from `REMAINING CASH`.
- **Payer Notes & IOU Person Ledger**: Record when someone else pays for an expense or EMI, aggregate unsettled debts per person (`MONEY YOU OWE // PERSON LEDGER`), and settle individually or all at once.
- **Analytics & Impulse Tracking**: Category breakdown with `TOP SPENDING LEAK` highlighting, impulse spend totals, daily spending pulse bar chart, and end-of-month spend projections.
- **Brutalist Monthly PDF Statements & Email**: Download a Neobrutalist PDF summary (`PDF REPORT`) or email it on demand (`EMAIL REPORT`) or automatically at the end of every BS month.
- **Strict Admin-Only Access**: Protected by `@admin_only` (`is_active` + `is_superuser`).

## Quick Start (Docker Compose)

1. **Configure environment variables** (edit `.env` with your `SECRET_KEY` and optional SMTP credentials):
   ```bash
   cp .env.example .env
   ```

2. **Build and start the container** (runs on port `8005` with persistent SQLite storage in `./data`):
   ```bash
   docker compose up -d --build
   ```

2. **Create your admin superuser**:
   ```bash
   docker compose exec financy python manage.py createsuperuser
   ```

3. *(Optional)* **Seed demo data** for the current BS month (and clear it later):
   ```bash
   docker compose exec financy python manage.py seed_demo
   # Wipe demo data when ready:
   docker compose exec financy python manage.py seed_demo --clear
   ```

4. Open `http://127.0.0.1:8005/` and log in with your superuser credentials.

## Local Development Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 8005
```

## Monthly Brutalist PDF & End-of-Month Email Setup

### 1. Configure SMTP Environment Variables
Set these environment variables (or place them in a `.env` file alongside `docker-compose.yml`):

```env
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
DEFAULT_FROM_EMAIL=your-email@gmail.com
FINANCY_REPORT_EMAIL=recipient@example.com
```

### 2. Send Manually or Test
```bash
# Send report for the current BS month
docker compose exec financy python manage.py send_monthly_report

# Send for a specific BS month and recipient
docker compose exec financy python manage.py send_monthly_report --bs-month 2083-08 --to you@example.com
```

### 3. Automate at the End of Every BS Month (Cron)
Because Nepali BS months vary between 29 and 32 days, schedule a daily cron job with `--only-if-month-end`. It automatically checks whether today is the last day of the active BS month and sends the PDF statement only on that day:

```cron
50 23 * * * cd /path/to/Financy && docker compose exec -T financy python manage.py send_monthly_report --only-if-month-end >> /var/log/financy_report.log 2>&1
```

## Auto-Deploy on Home Server & GitHub Actions

### Option A: Automatic Pull & Rebuild on Home Server (No Open Ports Required)
Run [deploy.sh](deploy.sh) on a cron schedule. Every 5 minutes it checks `origin/main`; if a new commit exists, it pulls the changes, rebuilds the Docker image (installing any new packages in `requirements.txt`), runs database migrations and `collectstatic`, and restarts `financy`:

```cron
*/5 * * * * /path/to/Financy/deploy.sh >> /var/log/financy_deploy.log 2>&1
```

You can also trigger a manual rebuild anytime with `./deploy.sh --force`.

### Option B: GitHub Actions CI/CD (`.github/workflows/ci-cd.yml`)
- Every push or PR to `main` automatically runs `manage.py check`, `makemigrations --check --dry-run`, `migrate`, and `collectstatic`.
- If you expose SSH on your home server and set GitHub repository secrets (`SERVER_HOST`, `SERVER_USER`, `SERVER_SSH_KEY`, and optional `APP_DIR`), GitHub Actions will also SSH in and run `./deploy.sh` immediately after tests pass.

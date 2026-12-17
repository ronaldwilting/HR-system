# Deploying to Azure

This is the plan for step 4 (test and go live). It assumes an Azure subscription exists
and that you can create app registrations in Microsoft Entra ID. Use region **West Europe** for everything.

## 1. Azure resources

Create one resource group (for example `rg-employee-portal`) with:

1. **Azure Database for PostgreSQL – Flexible Server**, version 16, smallest Burstable tier. Turn on automatic backups (default 7 days; set 30 days to match the design). Allow access from Azure services only, or use a private network.
2. **Storage account** (Standard, LRS or ZRS). Create a **private** blob container `portal-files`. Turn on blob versioning and soft delete.
3. **App Service plan** (Linux, B1 is enough for 50 users) and a **Web App** with runtime Python 3.13.
4. Optional: **Key Vault** for the secrets, referenced from the app's environment variables.

Data at rest is encrypted by Azure by default for both the database and storage.

## 2. Microsoft 365 sign-in (Entra ID app registration)

1. Entra admin centre > App registrations > New registration. Name: `Employee portal`. Supported account types: **this organisational directory only**.
2. Redirect URI (Web): `https://<your-host>/accounts/microsoft/login/callback/`
3. Certificates & secrets > new client secret. Put it in `ENTRA_CLIENT_SECRET`.
4. API permissions: Microsoft Graph, delegated `User.Read` (default).
5. Copy the tenant ID and client ID to `ENTRA_TENANT_ID` and `ENTRA_CLIENT_ID`.

## 3. Email through Microsoft 365

1. Create a shared mailbox, for example `hr-portal@<domain>`.
2. In the same (or a second) app registration add the **application** permission Microsoft Graph `Mail.Send` and grant admin consent.
3. Limit it to the shared mailbox with an Exchange application access policy, so the app cannot send as anyone else.
4. Set `EMAIL_BACKEND=core.email.GraphEmailBackend` and `GRAPH_MAIL_SENDER=hr-portal@<domain>`.

## 4. Configure and deploy the app

1. Set the environment variables from [configuration.md](configuration.md).
2. Startup command: `bash startup.sh` (runs migrations, then starts gunicorn).
3. Health check path: `/health/`.
4. Deploy from GitHub: Web App > Deployment Center > GitHub, branch `main`. Azure builds with `requirements.txt` and runs `collectstatic`.
5. Turn on "HTTPS only" and set a custom domain if wanted.

## 5. First-time setup

Open an SSH session to the Web App (Development Tools > SSH) and run:

```bash
python manage.py setup_initial_data            # entities, leave types, public holidays
```

Then create the first HR person, who adds everyone else in the portal:

```bash
python manage.py add_first_hr hr.person@<domain> First Last "Forefront RF BV" --start-date 2022-03-01
```

1. That person signs in with Microsoft 365 and checks their own record.
2. The internal maintainer gets an Employee record (added by HR), signs in once, and then gets the admin role with
   `python manage.py make_admin <email>`.
3. In `/system/` the admin checks the entities (HR email, retention periods), leave types and public holidays.
4. HR adds the other employees, then creates leave balances (per employee in the portal, or
   `python manage.py create_leave_balances <year>` for everyone).

## 6. Daily jobs

`python manage.py run_daily_jobs` sends policy reminders and checks retention. Run it once a day as a
scheduled (triggered) WebJob on the same Web App, using `jobs/daily/run.sh` with a CRON schedule such as
`0 0 6 * * *`. See Microsoft's tutorial: https://learn.microsoft.com/azure/app-service/tutorial-webjobs

## Before go-live

- DPIA completed and signed off; privacy notice for employees per entity.
- Retention periods confirmed; only then set `RETENTION_AUTO_DELETE=true`.
- Restore of a database backup tested once.
- Public holidays reviewed per country.

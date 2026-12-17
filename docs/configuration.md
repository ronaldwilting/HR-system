# Configuration

The app reads its settings from environment variables. On Azure App Service, set them under
**Settings > Environment variables**. Keep secrets in Azure Key Vault references where you can.

| Variable | Required | Example | Meaning |
| --- | --- | --- | --- |
| `DJANGO_SECRET_KEY` | yes | long random string | Signs sessions and forms. Generate with `python -c "import secrets; print(secrets.token_urlsafe(50))"`. |
| `DJANGO_DEBUG` | no | `false` | Never `true` on a server. |
| `DJANGO_ALLOWED_HOSTS` | yes | `portal.example.com,myapp.azurewebsites.net` | Host names the site answers on. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | yes | `https://portal.example.com` | Full origins, with `https://`. |
| `DATABASE_URL` | yes | `postgres://user:pass@server.postgres.database.azure.com:5432/portal?sslmode=require` | PostgreSQL connection. |
| `ENTRA_TENANT_ID` | yes | GUID | Your Microsoft 365 tenant. Restricts sign-in to your organisation. |
| `ENTRA_CLIENT_ID` | yes | GUID | App registration for sign-in. |
| `ENTRA_CLIENT_SECRET` | yes | secret | Client secret of that app registration. |
| `AZURE_STORAGE_ACCOUNT_NAME` | yes on Azure | `portalfiles` | Storage account for uploads. Without it, files go to the local `media/` folder. |
| `AZURE_STORAGE_ACCOUNT_KEY` | yes on Azure | key | Access key for that account. |
| `AZURE_STORAGE_CONTAINER` | no | `portal-files` | Private blob container name. |
| `EMAIL_BACKEND` | yes on Azure | `core.email.GraphEmailBackend` | Without it, emails are printed to the log. |
| `GRAPH_MAIL_SENDER` | with Graph | `hr-portal@example.com` | Shared mailbox the portal sends from. |
| `GRAPH_CLIENT_ID`, `GRAPH_CLIENT_SECRET` | no | | A separate app registration for sending mail. Defaults to the sign-in registration. |
| `DEFAULT_FROM_EMAIL` | no | `hr-portal@example.com` | Sender name shown in emails. |
| `PORTAL_BASE_URL` | yes | `https://portal.example.com` | Used for links in emails. |
| `RETENTION_AUTO_DELETE` | no | `false` | Set to `true` only after HR or legal counsel confirmed the retention periods. |
| `DJANGO_SECURE_SSL_REDIRECT` | no | `true` | Redirect HTTP to HTTPS. |
| `LOG_LEVEL` | no | `INFO` | Logging detail. |
| `DEV_LOGIN_ENABLED` | no | `true` | Local development only; has no effect unless `DJANGO_DEBUG=true`. |

## Settings in the app

Business rules are not environment variables but data, managed by the admin at `/system/`:

- **Entities**: HR email, statutory leave weeks, fit-note days, occupational health email, retention periods.
- **Leave types**: per entity, entitlement source, carry-over cap and expiry.
- **Public holidays**: per country; import a year with `python manage.py import_public_holidays <year>` and remove days the company works.
- **Employees**: role assignment (HR role per entity) for the first HR person. After that HR manages employees in the portal.

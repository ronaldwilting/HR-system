# Architecture

## Stack

- **Python 3.13 with Django 5.2 (LTS)**: web framework, database migrations, forms.
- **Django templates with HTMX** for the few interactive bits (approve leave without reloading, live hours preview). No separate JavaScript app. CSS is Pico CSS. Both are stored in `static/vendor/`, so nothing loads from outside sites.
- **PostgreSQL** in production (SQLite locally when `DATABASE_URL` is not set).
- **django-allauth** for Microsoft 365 (Entra ID) sign-in.
- **Azure Blob Storage** (through django-storages) for uploaded files in production.

## Code layout

| Folder | Contents |
| --- | --- |
| `config/` | Settings, URL routing, test settings. All environment-specific values come from environment variables. |
| `core/` | Entities, employees, roles and permissions (`permissions.py`), audit log (`audit.py`), sign-in rules (`auth.py`), email (`email.py`, `notify.py`), retention (`retention.py`), dashboard, management commands. |
| `people/` | Personnel files: personal details, emergency contacts, job history, documents, change requests, data export. |
| `leave/` | Leave types, public holidays, balances, requests, calculations (`services.py`), team calendar, payroll export. |
| `sickness/` | Absences, return-to-work notes, Poortwachter milestones. |
| `policies/` | Policies, versions, acknowledgements (read and signed), reminders. |
| `templates/` | Shared page layout and sign-in pages. Each app has its own templates too. |

Each app has `models.py` (data), `views.py` (pages), `urls.py` (addresses), templates and `tests.py`.

## Roles and permissions

All access rules are in `core/permissions.py`, so they can be reviewed in one place.

| Role | How someone gets it | What they see |
| --- | --- | --- |
| Employee | Has a current Employee record with their Microsoft 365 email | Their own file, leave, sickness and policies |
| Line manager | Is set as the manager of at least one employee | Basic details, leave and absence **dates** of direct reports; approves their leave. Never personal details, documents or HR notes. |
| HR | Has one or more entities ticked under "HR role for" | Everything for employees of those entities, plus the audit log for them |
| Admin | `python manage.py make_admin <email>` | System settings at `/system/` (entities, leave types, holidays, role assignment) and the full audit log. **No personnel data**: personal details, documents, sickness and leave records are deliberately not in the admin screens. |

Nobody approves their own leave or their own change requests.

## Sign-in

1. The person clicks "Sign in with Microsoft" and signs in with their work account (including MFA).
2. `core/auth.py` checks that a current Employee record exists with the same email. If not, or if the end date has passed, access is refused.
3. On the first sign-in the Microsoft account is linked to the Employee record.

Leavers lose access on their end date, even if IT has not yet disabled their Microsoft 365 account.

## Privacy and GDPR measures in the code

- **No diagnosis**: sickness records hold dates and status only. Notes carry a warning not to record medical details.
- **Need-to-know access**: see the roles table above. Managers see absence dates, never notes.
- **Audit log**: `AuditEvent` rows are written for every view, change, download and export of personal data, and for every sign-in. The model refuses edits and deletes. HR sees events about their entities; the admin sees all.
- **Files**: stored under random names in a private container, and only served through views that check permissions and write the audit log. Allowed types: PDF, Word, Excel, images, text; up to 15 MB.
- **Right of access**: employees download all their data as JSON from their personnel file page.
- **Retention**: per-entity periods (system settings). `apply_retention` deletes leavers' data once the period has passed and finally anonymises the record. It only reports until `RETENTION_AUTO_DELETE=true` is set, so nothing is deleted before HR or legal counsel confirms the periods.
- **Security settings**: HTTPS only, secure cookies, HSTS, sessions end after 8 hours or when the browser closes.

## Country rules

| Rule | Netherlands (BV) | UK (Ltd) |
| --- | --- | --- |
| Statutory leave | 4 × weekly hours | 5.6 weeks including bank holidays. Bank holidays are never deducted, so the entity is set to 4 weeks. |
| Extra leave | "Extra leave" type, from the employee's extra hours, expires after 5 years | "Extra contractual leave" type, no carry-over by default |
| Carry-over | Statutory leave expires 1 July of the next year | Up to 40 hours, used by 31 March (default; adjust to your policy) |
| Sickness | Poortwachter milestones; optional notification to the occupational health service | Fit note reminder after 7 calendar days |
| Retention (proposed) | 2 years after leaving; payroll documents 7 years | 6 years |

All of these are settings, not code: change them under `/system/`.

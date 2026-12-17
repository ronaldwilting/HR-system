# HR-system

The employee portal for Forefront RF Ltd (UK) and Forefront RF BV (Netherlands).
A Python/Django web app with a PostgreSQL database, to be hosted in Azure West Europe,
with sign-in through Microsoft 365 (Entra ID).

## What release 1 contains

| Module | What people can do |
| --- | --- |
| Sign-in and roles | Microsoft 365 sign-in only. Roles: employee, line manager, HR (per entity), admin (technical). |
| Personnel files | Employment details, personal details, emergency contacts, job history, documents. Employees request changes to their details; HR approves. Employees can download all their data (GDPR access request). |
| Leave | Request, approve or reject, balances in hours per leave type, public holidays per country, carry-over with expiry per leave type, team calendar, payroll CSV export. Email to the manager on a request and to the employee on the decision. |
| Sickness | Report sick and recovered (by the employee, their manager or HR). Dates only, never a diagnosis. HR-only return-to-work notes. UK fit-note reminder after 7 days, Dutch Gatekeeper (Poortwachter) milestones. |
| Policies | Versioned policies per audience (entity), read and signed tracking per version, re-sign on a new version, reminders. |
| Audit log | Every view and change of personal, sickness and document data, append-only. |

Onboarding, grant-project time tracking, anonymous suggestions and performance reviews come in later releases.

## Run it on your own computer

You need Python 3.13. No Microsoft 365 setup is needed locally: a development sign-in page lets you pick a person.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export DJANGO_DEBUG=true           # Windows PowerShell: $env:DJANGO_DEBUG="true"
python manage.py migrate
python manage.py load_demo_data    # made-up people, entities, leave types, holidays
python manage.py runserver
```

Open http://localhost:8000/dev-login/ and sign in as, for example, Hanna (HR), Mark (manager) or Sophie (employee).

## Run the tests

```bash
python manage.py test --settings=config.test_settings
```

GitHub Actions runs the same tests against PostgreSQL on every pull request.

## Documentation

- [docs/architecture.md](docs/architecture.md): how the code is organised, roles and permissions, privacy measures.
- [docs/configuration.md](docs/configuration.md): every environment variable.
- [docs/deployment-azure.md](docs/deployment-azure.md): setting up Azure and Microsoft 365 sign-in, and going live.
- [docs/operations.md](docs/operations.md): the yearly and daily routine (leave balances, carry-over, holidays, retention).

# Operations: the yearly and daily routine

Run commands on the server through an SSH session (Azure: Web App > SSH), from the app folder.

## Every day (automatic)

`python manage.py run_daily_jobs`, scheduled as a WebJob (see deployment-azure.md):

- reminds people about unsigned policies, at most once a week each;
- lists leavers' data whose retention period has ended, and deletes it if `RETENTION_AUTO_DELETE=true`.

## Every December

```bash
python manage.py import_public_holidays 2028     # next year's holidays
python manage.py create_leave_balances 2028      # next year's balances
```

Then check the holidays under `/system/` and remove days the company works.

## Every January

After the last leave of the old year has been approved:

```bash
python manage.py carry_over_leave 2027
```

This moves unused hours into the new year, with the cap and expiry date of each leave type.

## When someone joins

HR adds them under HR > Employees > Add employee, then clicks "Create missing balances" on their leave page.
Their entitlement for the first year is pro rata. They can sign in straight away with Microsoft 365.

## When someone leaves

HR sets the end date. From the day after, the person can no longer sign in. Their data is kept until the
retention period ends, then removed by the daily job.

## Changing a rule

Leave weeks, carry-over, fit-note days, occupational health email and retention periods are settings under
`/system/`, not code. Changes apply from the next calculation; existing balances are not recalculated
automatically (HR can adjust a balance by hand).

## Making a code change

1. Create a branch, change the code, add or update a test.
2. `python manage.py makemigrations` if you changed a model.
3. `python manage.py test --settings=config.test_settings`
4. Open a pull request; GitHub Actions runs the tests. Merge to `main` to deploy.

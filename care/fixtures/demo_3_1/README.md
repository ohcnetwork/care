# CARE 3.1 demo hospital

This fixture creates 144 fictional patients across Cedar Grove Community Hospital, Meridian Specialty Centre and Harborview Family Clinic. Their histories include 180 encounters, 116 referrals, 149 diagnostic reports, 117 invoices and 252 bookings. The 20 staff profiles include a presenter with access to all three facilities.

## Load the hospital

From a CARE backend checkout with its Python environment active, configure a dedicated local PostgreSQL database named `care31_demo` and the usual Redis service. The API, worker and management commands must use the same `DATABASE_URL`. Use non-production settings. The fixture creates a local superuser named `care31_presenter`.

For example, with CARE's stock Docker development services, you can create the database once with `docker compose exec db createdb -U postgres care31_demo`. For a host Python process, change the database name at the end of your development `DATABASE_URL` from `care` to `care31_demo`. For the Docker backend and worker, make that change to their local environment file and recreate both services. Run the following in the configured Python environment, from the repository root. Existing development installations can skip the initial database creation when replaying the fixture.

```bash
python manage.py migrate --noinput
python manage.py sync_permissions_roles
python manage.py sync_valueset

read -rs -p 'Choose a presenter password (12+ characters): ' CARE_DEMO_PASSWORD
echo
export CARE_DEMO_PASSWORD
python manage.py load_fixtures --path care/fixtures/demo_3_1/seed_care31.py
```

| Setting | Behavior |
| --- | --- |
| `CARE_DEMO_DATE` | The simulated clinic day. Defaults to `2026-12-03` in Asia/Kolkata. Set this before the first run to place the clinic on your presentation date. |
| `CARE_DEMO_PATIENTS` | Number of primary patients. Defaults to 144 and accepts 24 through 600. |
| `CARE_DEMO_PASSWORD` | Required presenter password. Other seeded accounts have unusable passwords. |
| `CARE_DEMO_FILES=1` | Generate synthetic referral PDFs and stored reports in local MinIO. Configure CARE's patient bucket and a loopback external endpoint first. With the default cohort this adds 24 referral PDFs and 63 stored reports. |

Replaying the same date and population refreshes the seeded scenarios and retains their record IDs. The command serializes concurrent runs and commits the database records together. Give a different date or population a fresh dedicated database. Object-store writes use stable keys, so an interrupted file-enabled run can be repeated. At completion the command prints the presenter, chart and facility IDs, and record counts by model.

## Walk through the cases

Sign in as `care31_presenter` and open **Cedar Grove Community Hospital → Maya Nair (CG-00001) → VIS-0001**. Her prior visit, active encounter, referral and outpatient account are linked.

| Open | What to demonstrate |
| --- | --- |
| Maya's chart and Visit and handover workspace | Compare encounters, observations and procedures. Open a clinical issue and its mitigation, a body-site diagnosis, and a medication order. |
| Maya's specialty referral | Open the attached records and questionnaire history. Read Meridian's reply to the community hospital and download the referral summary when files are enabled. |
| Diagnostics and immunizations | Follow specimen collection into results and diagnostic reports. Review completed immunizations, recommendations and facility policies. |
| Schedule and queues on the configured date | Switch among booked and available slots, department schedules and token queues. |
| Facility workspaces and forms | Open published workspaces, form drafts and responses, checklists, local value sets and the report templates. |
| Pharmacy and stores | Inspect stock lots, expiries and transfers, prescriptions, returns, dispensings and ward administrations. |
| Accounts and invoices | Compare Maya's partially paid account with paid, draft and outstanding cases. Open charge items, invoices and payment reconciliations. |

## Verify the API

With the seeded backend running locally, run the checker from the checkout root. It reads the presenter password from the environment or prompts for it. Use the backend URL exposed to the host.

```bash
python -m care.fixtures.demo_3_1.check_demo --base http://127.0.0.1:9000 --without-files
```

Omit `--without-files` after a file-enabled run to also verify the signed downloads of a referral PDF and a generated report. The checker exits with a nonzero status on a failed check.

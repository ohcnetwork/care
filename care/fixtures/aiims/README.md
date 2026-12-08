# AIIMS New Delhi demo

A demo hospital modelled on AIIMS New Delhi: four campuses (main campus, JPN Apex
Trauma Centre, NCI Jhajjar, CRHSP Ballabgarh), their centres and departments,
real ward names with demo-sized bed counts, a formulary and lab menu at AIIMS
charges, twelve department workspaces with one sign-in each, OPD clinic
schedules and 38 detailed patient charts, plus lighter admissions that fill the
wards to about 75%.

The data lives in the modules in this folder; `seed.py` loads it. Each record
is marked `verified`, `likely` or demo (illustrative). People, patients and
phone numbers are invented.

## Load it

The seed needs a fresh, migrated database. It refuses to run on a database that
already has patients, so load it into its own database rather than your
everyday one.

With the Docker services running (`docker compose up -d db redis minio`) and
Django on the host (see the repository's CLAUDE.md):

```bash
docker compose -f docker-compose.yaml -f docker-compose.local.yaml stop backend celery
docker compose exec db createdb -U postgres care_aiims

export DATABASE_URL=postgres://postgres:postgres@localhost:5433/care_aiims
pipenv run python manage.py migrate
pipenv run python manage.py load_fixtures --path care/fixtures/aiims/seed.py
pipenv run python manage.py runserver 0.0.0.0:9000
```

Loading takes about two minutes. Everything is dated relative to the moment
the seed runs, so load it on the day of the demo. To go back to your usual
data, unset `DATABASE_URL` (or point it at `care` again) and restart.

## Sign in

Every demo account uses the password `Aiims@2026`. Each opens on its own
workspace.

| Username | Who | Workspace |
| --- | --- | --- |
| `aiims-casualty` | Senior resident, Emergency Medicine | Casualty: triage and resuscitation |
| `aiims-casualty-nurse` | Nursing officer, Main Casualty | Casualty: triage and resuscitation |
| `aiims-medicine` | Professor, Medicine Unit II | OPD consultation |
| `aiims-medicine-jr` | Junior resident, Medicine | Ward round (unit rounds) |
| `aiims-icu` | Anaesthesiology and critical care | ICU flowsheet |
| `aiims-cardiology` | Cardiologist | CCU and cardiology |
| `aiims-oncology` | Medical oncologist | Oncology day care |
| `aiims-obgyn` | Senior resident, Obstetrics | Labour room and antenatal |
| `aiims-neonatology` | Neonatologist | NICU and paediatrics |
| `aiims-eye` | Senior resident, R.P. Centre | Eye OPD (R.P. Centre) |
| `aiims-nephrology` | Nephrologist | Haemodialysis unit |
| `aiims-ward-nurse` | Senior nursing officer, D-2 | Nursing station |
| `aiims-trauma` | Senior resident, JPNATC emergency | Trauma resuscitation (JPNATC) |
| `nci-oncology` | NCI Jhajjar oncologist | Oncology day care |
| `ballabgarh-mo` | Ballabgarh medical officer | OPD consultation |
| `aiims-admin` | Medical Superintendent (facility admin, all four campuses) | |
| `aiims-pharmacist`, `aiims-lab`, `aiims-registration` | Pharmacy, SmartLab, UHID counter | |

`people.py` has each persona's story, and `patients.py` the patient scenarios.

## Things to confirm with AIIMS

- Which departments use the AB, C and D wing wards today (from an older
  residents' manual).
- The e-Hospital UHID format. The demo uses nine digits and numbers new
  registrations automatically.
- JPNATC department names, SNOMED codes marked "to confirm", and the internal
  rate card.

Demo patients' phone numbers are in Australia's range reserved for fiction
(0491 570 006 to 159), because India has no such range and CARE validates
patient numbers. Staff numbers use the Ofcom drama range, as CARE's stock
fixture does.

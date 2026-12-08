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

On this branch the AIIMS seed is the default: a bare `load_fixtures` (and
`make load-fixtures`) loads it. The stock seed still loads with
`--path care/fixtures/scripts/default_fixtures.py`. Keep that default off
develop: care_fe's Playwright CI runs a bare `load_fixtures` and needs the stock
seed's accounts and wards.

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
pipenv run python manage.py load_fixtures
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

## What the seed sets up for the demo

- **Triage colour.** Every patient in a triage area (the casualty Red, Yellow
  and Green zones, and JPNATC's resuscitation bay, yellow area, green ED and
  burns emergency) is an emergency visit tagged `Triage: Red`, `Yellow` or
  `Green`. Each campus has these tags plus `MLC`, so staff can set them live.
- **MLC.** Every JPNATC visit carries the medico-legal tag.
- **Bed board.** Each ward is linked to its departments and their parent
  departments, and buildings to the facility's administration. Each persona's
  Encounters → Locations therefore opens on their own wards, and the Medical
  Superintendent's on whole campuses. CARE's location create endpoint accepts
  `organizations` but does not save them, so the seed links them afterwards.
- **Forms.** The 11 forms are linked to the staff role organizations, which is
  what lets staff see them (create ignores `organizations`). The 38 detailed
  charts carry 63 filled-in forms: triage, ATLS primary survey, daily ICU
  reviews, ward rounds, nursing admission, OPD, eye, chemotherapy and antenatal
  records (`form_responses.py`). Their vitals are the charted readings at that
  time, so each workspace's form widget agrees with the charts.
- **Rate-contract formulary.** `data/aiims_formulary.json` holds the 1,513
  products of the Hospital Stores rate-contract annexures (tenders 39/H, 29/H
  and 08/H, 2025-26), normalised into dosage forms, routes, ingredient
  strengths and 29 therapeutic categories, with each tender row, the strength
  as listed, the annual requirement and review notes on suspect source values
  (20 flagged, 17 corrected). `medicines.py` loads them as shared product
  definitions under an "AIIMS rate-contract formulary" category at the main
  campus, so doctors can prescribe them at every campus. Products whose name
  matches one of the 114 stocked items are skipped. They have no stock or
  price: only the stocked items can be dispensed.
- **Case mix.** Patients added to fill the wards get cases that fit the ward
  (fractures in orthopaedic trauma, cataracts in the eye ward, cancers at NCI),
  with SNOMED codes checked against the terminology server.

## Things to confirm with AIIMS

- Which departments use the AB, C and D wing wards today (from an older
  residents' manual).
- The e-Hospital UHID format. The demo uses nine digits and numbers new
  registrations automatically.
- JPNATC department names, SNOMED codes marked "to confirm", and the internal
  rate card.
- Whether every JPNATC admission is registered as an MLC, which colour the burns
  emergency triages to (the demo uses red), and whether the main casualty
  registers snake bites as MLCs (the demo does not).

Demo patients' phone numbers are in Australia's range reserved for fiction
(0491 570 006 to 159), because India has no such range and CARE validates
patient numbers. Staff numbers use the Ofcom drama range, as CARE's stock
fixture does.

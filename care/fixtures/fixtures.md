# CARE Fixture System

The default fixture builds a connected local hospital dataset for development, testing and demonstrations. It uses the existing CARE facilities, staff, patients and billing records alongside additional fictional patient histories, referral handovers, workspaces, immunizations, laboratory work, pharmacy, stock transfers and appointments.

The two hospitals open with occupied wards. **OHC General Hospital** has an emergency department, intensive care unit, medical, surgical, maternity and paediatric wards. **OHC Specialty Hospital** has an emergency department, cardiac care unit and specialty ward. About a third of the charts are current or recently discharged admissions. Each follows one illness from the presenting symptoms to the diagnosis, investigations, treatment and ward-round notes.

## Load the default data

With the standard development stack running and migrations applied:

```bash
make load-fixtures
```

From a configured backend Python environment, the equivalent command is `python manage.py load_fixtures`. It uses the configured development database and runs the permission, role and valueset setup. The default fixture requires `DEBUG=True` and a non-production configuration.

Sign in with the standard fixture accounts. The additional consultants, ward nurses and technicians appear in care teams, rosters and schedules. They have no password; an administrator can set one from **Users**. To sign in as them, for example in automated browser tests, set `CARE_FIXTURE_STAFF_PASSWORD` when you load the fixtures. Each run then gives these staff and the `care-fixture-staff-*` accounts of the other two facilities that password, replacing one set from **Users**. The integration service account never gets a password. Pharmacists (`care-pharm-*`) hold the Pharmacist role. A fresh installation creates the local `admin` account with password `admin`. An existing fixture administrator keeps their password. Open **OHC General Hospital** for the primary site and **OHC Specialty Hospital** for its referral destination. Search for **Maya Nair** to follow a visit through clinical findings, a documented issue and its referral. The ten original stock charts retain their identities and encounter links, including the existing billing history.

| Optional first-run setting | Effect |
| --- | --- |
| `CARE_DEMO_PATIENTS` | Number of patients across all three facilities, including the ten original fixture patients. Defaults to 144, with 24–600 supported. |
| `CARE_DEMO_DATE` | Clinic day in `YYYY-MM-DD` format, from 1983 through 9998 inclusive. Defaults to the local date in CARE’s configured timezone. |

For example, to load a smaller cohort in a fresh development database:

```bash
docker compose exec -e CARE_DEMO_PATIENTS=24 backend python manage.py load_fixtures
```

Run the ordinary command again to replay the same cohort. The fixture retains the date, patient count and links chosen on its first run. Explicitly choosing a different date or population on an existing cohort raises an error. Use a separate development database to try a different cohort. An installation that already contains the original default dataset can run the same command to add the new records to those facilities and patients.

When upgrading the original stock fixture or replaying a compatible cohort, the loader renames the bundled facilities in place. Existing links to patients, appointments and referrals keep the same facility IDs. You can give a seeded facility a local name in **Facility Settings** and replay the cohort with that name. Replay also preserves edited patient details, questionnaire revisions, booking assignments and posted invoices, receipts and credits.

On an upgrade, CARE identifies the original two facilities and ten visits together. A partial or ambiguous match stops the transaction and leaves the database untouched. A database previously filled by the standalone Care 3.1 demo seed also keeps its existing hospital. Use a separate development database for a hospital seeded by the standalone demo or an unversioned preview of this PR. Those previews attached posted charges to clinical orders and dispensings that have since changed.

To include downloadable synthetic PDFs, configure local MinIO or LocalStack patient and report buckets, then run the same command with `CARE_DEMO_FILES=1`. You can enable files on a later run. Re-rendering keeps the archive state of existing documents. The default run seeds the clinical and operational records without requiring object storage.

### Walk through the seeded records

On a fresh load, **OHC General Hospital** is the community hospital in Kadavanthra. Its General Medicine team includes Dr Anjana Varma (`care-doctor`) and Nisha Joseph (`care-nurse`). **Latha Kurian** and **Suresh Balan** are the first two stock patients and each has an existing billing history. Previously seeded installations retain their original patient and staff names. **OHC Specialty Hospital** receives specialty referrals in Kakkanad, and **OHC Family Clinic** provides community care in Mattancherry.

| In CARE | What to open |
| --- | --- |
| Wards and beds | Under **Encounters**, open **Search by Location**. Each ward lists its occupied and free beds with the admitting consultant. The Intensive Care Unit and Emergency Department beds have a bedside monitor attached. |
| An admission | At the primary hospital, open **Nila George** (`CG-00019`) in the Female Medical Ward. Her chart has the fever, vomiting and headache she reported, a positive dengue antigen, a daily blood count with a falling and recovering platelet count, eight-hourly observations and the ward-round notes. **Biju Panicker** (`CG-00016`) shows the same for pneumonia with a falling C-reactive protein. |
| Cardiac care | At the secondary hospital, open **Ravi Rajan** (`CG-00014`) in the Cardiac Care Unit to follow serial troponin results, the recorded consent and the coronary intervention. |
| Today's clinic | Open **Appointments** on the clinic day. Patients already seen have a completed consultation linked to their booking. The booking and consultation identify the same patient and clinician. Each department's consultant also has an afternoon clinic open for new bookings. |
| Patient chart and referrals | Search for **Maya Nair**, identifier `CG-00001`, at the primary hospital. Open **Mobility and rehabilitation review** to read the referring note, linked diagnostic report and reply from the specialty team. |
| Specimen and results | From Maya’s referral, open **Complete Blood Count (CBC) Panel**. Accession `LAB-1-0EC06834` links the specimen to the order. Read the preliminary hemoglobin of **11.6 g/dL** in the report conclusion, then open the final report to see the amended measurement of **13.7 g/dL** and the other four results. In the facility worklist, compare this with an order awaiting collection and a specimen marked unsatisfactory. |
| Pharmacy | Open Maya’s prescription `DEMO-ORDER-0000`, then her completed collection `DEMO-RX-1001`. Both show the directions for paracetamol. The collection identifies the issuing location and lot. |
| Product catalogue | At the primary pharmacy, look up **Amoxicillin 500 mg capsule**. Inspect its oral route, capsule unit and historical batch `AMX-2026-001`. The batch links to the original **Amoxicillin 500mg Capsule** charge definition. |
| Questionnaires | In the facility’s questionnaire settings, open **Shift handover** to inspect its questions and revisions. |
| Appointments | Choose the seeded clinic day and open **Outpatient clinic** or **Specialty review**. Compare the day’s appointments with future bookings. |
| Billing | Open Maya’s account to see the laboratory charge linked to her ordered CBC. In the original stock accounts, compare a balanced invoice and its payment with a draft or cancelled invoice. |

## Fixture system

| Component | Responsibility |
| --- | --- |
| `care/fixtures/scripts/default_fixtures.py` | Coordinates the bundled dataset and links its clinical and operational records. |
| `care/fixtures/base.py` | Provides the shared `CareFixtureBase` API client and resource helpers for fixture scripts. |
| `care/fixtures/context.py` | Provides an authenticated development client and transaction boundaries. |
| `care/fixtures/constants.py` | Contains reusable codes, price and container builders, and stock catalogue definitions. |
| `care/fixtures/scripts/cohort.py` | Keeps the bundled dataset’s identities, dates and historical records stable on replay. |
| `care/fixtures/scripts/casebook.py` | Lists the outpatient presentations, admissions, treatment courses, wards and procedure rooms. Add a presentation or an admission here. |
| `care/fixtures/scripts/charting.py` | Writes ward observations, progress notes, daily results, allergies, consents and bedside equipment for admitted patients. |
| `care/fixtures/billing.py` | Creates stock accounts, charge items, invoices and reconciled payments through the API. |

The resource creation helpers use Django REST Framework’s `APIClient`, invoking normal viewset validation and side effects. The default fixture also writes related historical records with stable identifiers through the ORM, so records and links can be found again on replay.

## Run a custom fixture

Pass the path to your Python script to run it in place of the bundled dataset. The loader executes the file as `__main__` via `runpy.run_path`. Both relative and absolute paths are supported. The production guard also applies to custom scripts.

```bash
python manage.py load_fixtures --path /path/to/your_fixture.py
```

## Authoring a new fixture file

A fixture file is just a normal Python file. The contract is:

1. It opens its own `care_fixture_context()`.
2. Inside the context, it calls `base.create_*` methods (and/or constants/helpers from `constants.py`) to create whatever data it needs.

The simplest possible file:

```python
# care/fixtures/scripts/minimal.py
from care.fixtures.context import care_fixture_context

if __name__ == "__main__":
    with care_fixture_context() as base:
        org = base.create_organization(name="My Hospital Network")
        facility = base.create_facility(org.id, name="City Hospital")
        base.create_patient(org.id)
```

Run it:

```bash
python manage.py load_fixtures --path care/fixtures/scripts/minimal.py
```

> The `if __name__ == "__main__":` guard works because `runpy.run_path`
> executes the file with `__name__ == "__main__"`. You can omit the
> guard and put the `with` block at the top level — both are fine.

### CI-injected fixtures

Because `--path` accepts an absolute path and the file doesn't need to
live inside any Python package, a CI workflow can drop a `.py` file
anywhere and load it:

```yaml
- name: Seed PR-specific fixtures
  run: |
    cp ./ci/seed_for_this_pr.py /tmp/
    python manage.py load_fixtures --path /tmp/seed_for_this_pr.py
```

No changes to the loader, no registration, no manifest.

---

## CareFixtureBase API

A class that wraps `APIClient` with named methods for every resource.
Each method builds the request payload, calls the API, and returns an
`AttributeDict` that supports both attribute access
(`org.id`) and key access (`org["id"]`).

### Core resources

- `create_organization(...)` — geo / role / supplier orgs
- `create_facility(...)` — facility tied to a geo org (auto-creates an `Administration` facility-organization)
- `create_facility_organization(...)` — departments inside a facility
- `create_location(...)` — wards, beds, rooms
- `create_device(...)`
- `create_user(...)` — with role/role-org assignments
- `create_patient(...)` — Faker-generated demographics
- `create_encounter(...)`

### Lab & observation

- `create_specimen_definition(...)`
- `create_observation_definition(...)`
- `create_charge_item_definition(...)`
- `create_activity_definition(...)`
- `create_lab_test(...)` — composite that wires specimen → observation → charge → activity in one call

### Billing

- `create_account(facility_id, patient_id, **kwargs)` — a patient billing account (defaults to `status="active"`, `billing_status="open"`).
- `update_account(facility_id, account, **kwargs)` — PATCH an account; used to set `primary_encounter` (an update-only field the create spec does not accept).
- `create_charge_item(facility_id, account_id, patient_id, title, quantity=1, base_amount=500, **kwargs)` — an ad-hoc `billable` charge item (hand-priced via `build_price_components`, no catalogue link).
- `apply_charge_item_defs(facility_id, requests)` — create one or more catalogue-backed charge items from existing charge item definitions. Each request is `{"quantity", "charge_item_definition" (slug), "patient", "account", "performer_actor"?}`. Returns `{}` (no ids) — recover them with `list_charge_items`.
- `list_charge_items(facility_id, account_id, status="billable")` — list an account's charge items (used to collect ids after `apply_charge_item_defs`).
- `create_invoice(facility_id, account_id, charge_items, created_date=None, **kwargs)` — an invoice linking `billable` charge items on the account.
  - The invoice is created through the API as `draft` (the viewset forces `draft` and marks the linked charge items `billed`, then syncs totals).
  - **`created_date` caveat:** the API stamps `created_date` to `now`. When `created_date` is passed, the helper backdates it via a direct ORM `update()` after creation — a deliberate exception to the API-only fixture rule, needed so the invoice list date-range filter has data spread across known dates.
- `issue_invoice(facility_id, invoice, issue_date=None)` — transitions a draft invoice to `issued` (snapshots line items and totals). Pass an ISO datetime string to backdate `issue_date` alongside backdated fixture invoices.
- `balance_invoice(facility_id, invoice)` — transitions an issued invoice to `balanced` (marks its charge items `paid`).
- `cancel_invoice(facility_id, invoice, reason="cancelled")` — voids an invoice via the cancel action; `reason` is `cancelled` or `entered_in_error` (reverts its charge items to `billable`).
- `set_invoice_expression(facility_id, expression)` — sets the facility's invoice-number expression (e.g. `"f'#INV-{invoice_count + 100}-{current_year_yy}'"`, evaluated as a Python f-string) so generated invoices get numbers.
- `create_payment_reconciliation(facility_id, account_id, tendered_amount, returned_amount=0, target_invoice=None, **kwargs)` — records a payment against an account (and optionally a specific invoice); the net `amount` is computed server-side as `tendered − returned`.

The default fixture uses the shared `load_billing(base, facility_id, patients, encounters)` helper to create the original billing examples. Accounts link to primary encounters, catalogue charge items cover lab tests, medicines and consumables, and numbered invoices cover draft, issued, balanced, cancelled and entered-in-error states. Balanced invoices have payments. The default script links later consultations, orders and pharmacy transactions to their visit accounts in `care/fixtures/scripts/billing.py`.

### Inventory

- `create_product_knowledge(...)`
- `create_product(...)`
- `create_request_order(...)` — purchase or transfer order header (`destination` required, optional `origin` for internal transfers)
- `create_supply_request(...)` — line item against a request order; `item` is a `ProductKnowledge` external id
- `create_delivery_order(...)`
- `create_supply_delivery(...)` — defaults to `status="in_progress"`; pass `supplied_item` for external receipts or `supplied_inventory_item` for internal transfers
- `update_supply_delivery(delivery_id, **kwargs)` — PATCH (used to transition `in_progress → completed`)
- `list_inventory_items(facility_id, location_id, **params)` — fetch the current inventory at a location (used to reference the source `InventoryItem` for transfers)
- `create_facility_product(...)` — composite that wires `product_knowledge → charge_item → product` (returns `(product, product_knowledge)`); accepts optional `product_extras` for batch / expiry / purchase price / pack size

### Scheduling

- `add_user_to_facility_organization(...)` — required before scheduling for a practitioner
- `create_schedule(...)`
- `get_slots_for_day(...)` — generates and returns token slots for a given day
- `create_appointment(...)`
- `create_token_queue(...)`, `create_token_sub_queue(...)`, `create_token_category(...)`

### Managing org

- `link_managing_org(...)`
- `assign_org_role(...)`
- `get_role_org_roles()`
- `get_user(username)`

### Reports

- `create_template(...)` — report template (facility-scoped or global).
- `load_templates_from_file(...)` — bulk-load report templates from a JSON file.

### Utilities

- `create_resource_category(...)` — categories for grouping resources
- `create_healthcare_service(...)` — lab or pharmacy services
- `create_questionnaire(...)`
- `load_questionnaires_from_file(...)` — bulk-load from JSON
- `get_roles()`
- `get_facility_organizations(facility_id)`
- `get(...)/post(...)` - if utility unavailable make one can use these to load data

Every `create_*` method accepts `**kwargs` for any additional fields
the API supports.

---

## constants.py — reusable data

### Medical code constants

```python
UCUM_ML        = {"code": "mL",   "system": "http://unitsofmeasure.org",      "display": "milliliter"}
UCUM_G_DL      = {"code": "g/dL", "system": "http://unitsofmeasure.org",      "display": "gram per deciliter"}
LOINC_FASTING_GLUCOSE = {"code": "1558-6",   "system": "http://loinc.org",                                       "display": "Fasting glucose"}
SNOMED_VENIPUNCTURE   = {"code": "28520004", "system": "http://snomed.info/sct",                                 "display": "Venipuncture"}
HL7_BLOOD             = {"code": "BLD",      "system": "http://terminology.hl7.org/CodeSystem/v2-0487",         "display": "Whole blood"}
```

### Builder helpers

```python
build_price_components(600.0, include_defaults=True)
# → [{"amount": 600.0, "monetary_component_type": "base"}, ...default tax/discount entries...]

make_range("Normal", low=70, high=99)
simple_ranges(70, 99, 100)        # → normal / borderline / high
make_container(name="Red top tube", cap="red", ...)
make_type_tested(specimen_type=..., container=..., ...)
```

### Data arrays

- `LAB_TESTS` — each entry creates a full lab test (specimen → observation → charge → activity) via `base.create_lab_test`.
- `INVENTORY_ITEMS` — each entry creates `product_knowledge → charge_item → product` via `base.create_facility_product`. May include a `product_extras` dict (`batch`, `expiration_date`, `purchase_price`, `standard_pack_size`) forwarded to the Product API.
- `MANAGING_ORG_USERS` — `{"action": "create"|"assign", "username": ..., "role": ...}` entries.
- `FACILITY_DEPARTMENTS` — list of department names seeded inside the default facility (20 medical specialties).
- `DEFAULT_AVAILABILITY` — week-long availability (Mon–Sun 09:30–18:30, 18-min slots, 3 tokens/slot) for `create_schedule`.

---

## Bundled report templates

Report templates are seeded from a single JSON file:

```
data/template_fixtures.json
```

Each entry contains the full template body inline as `template_data`,
along with metadata (`name`, `slug_value`, `template_type`, `context`,
`default_format`, `status`, optional `description` / `options`):

```json
[
  {
    "name": "Treatment Summary",
    "slug_value": "treatment-summary",
    "template_type": "encounter_report",
    "context": "encounter_base",
    "default_format": "pdf",
    "status": "active",
    "template_data": "{% set report_title = \"Treatment Summary\" %}\n..."
  }
]
```

`default_fixtures.py` loads the JSON templates through `base.load_templates_from_file(facility=facility_id)` during facility setup.
Add a new template by appending an entry to the JSON file.

---

## Fixture context

```python
care_fixture_context(base_cls: type[CareFixtureBase] = CareFixtureBase)
```

A context manager that handles all setup and teardown:

- Authenticates the fixture administrator via `APIClient.force_authenticate()`. An existing fixture administrator keeps their password.
- Wraps everything in `transaction.atomic()` — if any `create_*` call raises, **everything rolls back**.
- Replaces the patient and facility encounter creation locks while the fixture transaction runs.
- Bypasses valueset validation (so fixtures aren't blocked by external code-system lookups).
- Suppresses naive-datetime warnings emitted by internal scheduling code.
- Runs `sync_permissions_roles` and `sync_valueset` before yielding `base`.

Usage is identical inside fixture files and standalone scripts:

```python
from care.fixtures.context import care_fixture_context

with care_fixture_context() as base:
    base.create_organization(name="…")
```

Pass `base_cls=YourSubclass` when you want `base` to be an instance of
a subclass. This can be used for loading fixtures from a plugin:

```python
from care.fixtures.base import CareFixtureBase
from care.fixtures.context import care_fixture_context


class PluginFixture(CareFixtureBase):
    def create_plugin_data(self, facility_id, **kwargs):
        return self.post("/api/v1/plugin-resource/", {"facility": facility_id, **kwargs})


with care_fixture_context(base_cls=PluginFixture) as base:
    base.create_plugin_data(facility_id)
```



---

## Tips

- **Atomic by default** — any failure rolls back the entire run.
- **`base.fake`** is a `Faker` instance for randomized data (`base.fake.company()`, etc.).
- **Use spec enums** (e.g. `OrganizationTypeChoices.govt.value`) instead of hardcoded strings — they survive renames.
- **Need to look up a role ID?** `base.get_roles()` returns a name→role dict.
- **Need to add data after creation?** Just call more `base.create_*` / API methods inside the same `with` block.

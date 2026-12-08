"""Load the AIIMS New Delhi demo into a fresh, migrated database.

    python manage.py load_fixtures --path care/fixtures/aiims/seed.py

Structure (geography, facilities, departments, locations, staff, forms,
workspaces, catalogue and schedules) goes through the API, so it is validated
as a user's input would be. Clinical history (vitals series, diagnoses,
prescriptions, orders and notes) is written directly, as the stock fixture
does, so charts can show days of readings. Everything is anchored to the time
the seed runs.

Run it on its own database: it refuses to run twice, and the stock Kerala
fixture is not needed.
"""

from datetime import timedelta
from itertools import cycle
from uuid import NAMESPACE_URL, uuid5

from django.core.management import CommandError
from django.db.models import F
from django.utils import timezone

from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.condition import Condition
from care.emr.models.encounter import Encounter
from care.emr.models.location import FacilityLocation, FacilityLocationEncounter
from care.emr.models.medication_request import (
    MedicationRequest,
    MedicationRequestPrescription,
)
from care.emr.models.notes import NoteMessage, NoteThread
from care.emr.models.observation import Observation
from care.emr.models.patient import Patient
from care.emr.models.product_knowledge import ProductKnowledge
from care.emr.models.service_request import ServiceRequest
from care.emr.models.tag_config import TagConfig
from care.emr.models.workspace import WorkSpaceUserDefault
from care.facility.models import Facility
from care.fixtures.aiims import (
    departments,
    diagnostics,
    form_responses,
    forms,
    formulary,
    locations,
    medicines,
    opd,
    patients,
    people,
    plugin_forms,
    sites,
    workspaces,
)
from care.fixtures.constants import LAB_TESTS as STOCK_LAB_TESTS
from care.fixtures.constants import build_price_components
from care.fixtures.context import care_fixture_context
from care.users.models import User

LOINC = "http://loinc.org"
SNOMED = "http://snomed.info/sct"
UCUM = "http://unitsofmeasure.org"
LOCAL = "https://demo.care/aiims"
CATEGORY = "http://terminology.hl7.org/CodeSystem/observation-category"
FEATURES = {label: index for index, label in enumerate(sites.ALL_FEATURES, 1)}
ROLE_NAMES = (
    "Doctor",
    "Nurse",
    "Staff",
    "Pharmacist",
    "Administrator",
    "Facility Admin",
    "Volunteer",
)
UHID_START = 104260001
BLOOD_GROUPS = (
    "B_positive",
    "O_positive",
    "A_positive",
    "AB_positive",
    "B_negative",
    "O_negative",
)
OCCUPANCY = 0.75
FEEDS_START_HOUR = 12
PRESCHOOL_AGE = 6
SHORT_STAY_OCCUPANCY = 0.5
SHORT_STAY_WORDS = (
    "Zone",
    "Day Care",
    "Dialysis",
    "Haemodialysis",
    "Labour",
    "Emergency",
)
# AIIMS Triage Protocol colours, as encounter tags under a "Triage" parent so a
# visit carries one colour (CARE allows one child per parent tag).
TRIAGE_COLOURS = (
    ("Red", "#dc2626", "Immediate: resuscitation and continuous monitoring."),
    ("Yellow", "#d97706", "Urgent: seen by a doctor within the hour."),
    ("Green", "#16a34a", "Non-urgent: ambulatory, seen in turn."),
)
# Areas that receive triaged patients. Everyone placed here is an emergency
# visit tagged with the area's colour.
TRIAGE_AREAS = {
    "Red Zone": "Red",
    "Yellow Zone": "Yellow",
    "Green Zone": "Green",
    "Trauma Resuscitation Bay": "Red",
    "Trauma Yellow Area": "Yellow",
    "Green ED": "Green",
    "Burns Emergency": "Red",
}
MLC_COLOUR = "#7c3aed"
# JPNATC registers its injury cases as medico-legal (police intimation).
MLC_SITES = ("trauma",)


def log(message):
    print(message)  # noqa: T201


def coding(system, code, display):
    return {"system": system, "code": code, "display": display}


def phone(number):
    # Ofcom's reserved drama range, as the stock fixture uses: no real subscriber.
    return f"+447700900{number % 1000:03}"


def patient_phone(number):
    # India has no range reserved for fiction, and patient numbers must pass
    # libphonenumber, which rejects the Ofcom range. ACMA reserves 0491 570 006 to
    # 0491 570 159 for fiction, so no real subscriber can be messaged.
    return f"+61491570{6 + number % 154:03}"


def split_name(full):
    prefix = "Dr" if full.startswith("Dr ") else None
    parts = full.removeprefix("Dr ").split()
    first, last = parts[0], " ".join(parts[1:]) or "."
    return prefix, first, last


# ---------------------------------------------------------------------------
# Clinical content for the 38 detailed charts.

ATT = coding(
    f"{LOCAL}/formulary",
    "att-fdc",
    "Isoniazid 75 mg + Rifampicin 150 mg + Pyrazinamide 400 mg + Ethambutol 275 mg (FDC)",
)

# Condition code -> (formulary key or coding, dose count, every N hours, directions).
THERAPY = {
    "401303003": (
        ("aspirin-75mg", 1, 24, "75 mg once daily after food"),
        ("clopidogrel-75mg", 1, 24, "75 mg once daily"),
        ("atorvastatin-40mg", 2, 24, "80 mg at night"),
        ("enoxaparin-40mg", 1, 12, "1 mg/kg subcutaneously every 12 hours"),
        ("metoprolol-50mg", 1, 12, "25-50 mg twice daily if no heart failure"),
    ),
    "195951007": (
        ("budesonide-formoterol", 2, 12, "2 puffs twice daily with spacer"),
        ("salbutamol-mdi", 2, 4, "2 puffs every 4 hours as needed"),
        ("hydrocortisone-100mg", 1, 8, "100 mg IV every 8 hours"),
        ("azithromycin-500mg", 1, 24, "500 mg once daily for 5 days"),
    ),
    "217656007": (
        ("atropine-0-6mg", 1, 6, "0.6 mg IV with neostigmine if ptosis worsens"),
        ("ns-500", 1, 8, "500 mL IV every 8 hours"),
    ),
    "38362002": (
        ("paracetamol-650mg", 1, 6, "650 mg every 6 hours if fever"),
        ("ns-500", 1, 6, "Titrate to haematocrit and urine output"),
    ),
    "284549007": (
        ("lignocaine-2pc", 1, 24, "Local infiltration before suturing"),
        ("paracetamol-650mg", 1, 8, "650 mg every 8 hours for pain"),
    ),
    "422504002": (
        ("aspirin-75mg", 4, 24, "300 mg loading, then 75 mg once daily"),
        ("atorvastatin-40mg", 2, 24, "80 mg at night"),
    ),
    "154283005": ((ATT, 3, 24, "3 tablets once daily before breakfast"),),
    "385093006": (
        ("ceftriaxone-1g", 2, 24, "2 g IV once daily"),
        ("azithromycin-500mg", 1, 24, "500 mg once daily for 5 days"),
        ("paracetamol-650mg", 1, 6, "650 mg every 6 hours if fever"),
    ),
    "4834000": (
        ("ceftriaxone-1g", 2, 12, "2 g IV every 12 hours"),
        ("paracetamol-650mg", 1, 6, "650 mg every 6 hours if fever"),
    ),
    "420422005": (
        ("insulin-soluble-40", 1, 1, "0.1 U/kg/h infusion as per DKA protocol"),
        ("ns-500", 2, 1, "1 L in the first hour, then by protocol"),
        ("kcl-concentrate", 1, 8, "20 mmol per litre if K+ 3.3-5.2"),
    ),
    "42343007": (
        ("furosemide-inj-20mg", 2, 12, "40 mg IV every 12 hours"),
        ("metoprolol-50mg", 1, 24, "Continue home dose once daily"),
        ("enoxaparin-40mg", 1, 24, "40 mg SC once daily (DVT prophylaxis)"),
    ),
    "67782005": (
        ("midazolam-5mg", 1, 1, "Infusion 1-4 mg/h to RASS -2"),
        ("fentanyl-100mcg", 1, 1, "Infusion 50-100 mcg/h"),
        ("meropenem-1g", 1, 8, "1 g IV every 8 hours"),
        ("pantoprazole-inj-40mg", 1, 24, "40 mg IV once daily"),
        ("enoxaparin-40mg", 1, 24, "40 mg SC once daily"),
    ),
    "76571007": (
        ("noradrenaline-2mg", 1, 1, "Titrate to MAP above 65 mmHg"),
        ("piptaz-4-5g", 1, 6, "4.5 g IV every 6 hours"),
        ("vancomycin-1g", 1, 12, "Loading 25 mg/kg, then by levels"),
        ("hydrocortisone-100mg", 1, 6, "50 mg IV every 6 hours"),
        ("pantoprazole-inj-40mg", 1, 24, "40 mg IV once daily"),
    ),
    "49436004": (
        ("metoprolol-50mg", 1, 12, "25-50 mg twice daily for rate control"),
        ("enoxaparin-40mg", 1, 12, "1 mg/kg SC every 12 hours"),
    ),
    "254837009": (
        ("paclitaxel-100mg", 1, 168, "80 mg/m2 IV weekly"),
        ("trastuzumab-440mg", 1, 504, "6 mg/kg IV every 3 weeks"),
        ("ondansetron-inj-4mg", 2, 12, "8 mg IV before chemotherapy"),
        ("dexamethasone-8mg", 1, 24, "8 mg IV before chemotherapy"),
    ),
    "92818009": (("imatinib-400mg", 1, 24, "400 mg once daily with food"),),
    "363354003": (
        ("cisplatin-50mg", 1, 168, "40 mg/m2 IV weekly with radiotherapy"),
        ("ondansetron-inj-4mg", 2, 12, "8 mg IV before chemotherapy"),
        ("dexamethasone-8mg", 1, 24, "8 mg IV before chemotherapy"),
    ),
    "363386008": (
        ("piptaz-4-5g", 1, 8, "4.5 g IV every 8 hours"),
        ("paracetamol-inj-1g", 1, 6, "1 g IV every 6 hours"),
        ("tramadol-inj-100mg", 1, 8, "50 mg IV every 8 hours if needed"),
    ),
    "398254007": (
        (
            "magsulf-50pc",
            1,
            24,
            "Pritchard regimen: 4 g IV + 10 g IM, then 5 g IM 4-hourly",
        ),
        (
            "labetalol-inj-20mg",
            1,
            1,
            "20 mg IV if BP above 160/110, repeat by protocol",
        ),
        ("nifedipine-10mg", 1, 8, "10 mg orally every 8 hours"),
    ),
    "72892002": (("oxytocin-5iu", 2, 24, "10 IU IM after delivery of the baby"),),
    "46775006": (
        ("d5-500", 1, 24, "60 mL/kg/day IV (10% dextrose by protocol)"),
        ("amikacin-500mg", 1, 24, "15 mg/kg IV once daily"),
    ),
    "5505005": (("paracetamol-syrup", 1, 6, "15 mg/kg every 6 hours if fever"),),
    "193570009": (
        ("tropicamide-1pc", 1, 24, "1 drop every 10 minutes x 3 before examination"),
    ),
    "77075001": (
        ("latanoprost", 1, 24, "1 drop at night in both eyes"),
        ("timolol-0-5pc", 1, 12, "1 drop twice daily in both eyes"),
    ),
    "4855003": (("metformin-500mg", 2, 12, "1 g twice daily (continuing)"),),
    "433146000": (
        ("epo-4000", 1, 168, "4000 IU SC weekly after dialysis"),
        ("iron-sucrose-100mg", 1, 168, "100 mg IV during dialysis, weekly"),
        ("heparin-5000", 1, 24, "Per-session circuit anticoagulation"),
    ),
    "44054006": (
        ("metformin-500mg", 2, 12, "1 g twice daily with meals"),
        ("glimepiride-1mg", 1, 24, "1 mg before breakfast"),
        ("teneligliptin-20mg", 1, 24, "20 mg once daily"),
    ),
    "38341003": (("telmisartan-40mg", 1, 24, "40 mg once daily"),),
    "40930008": (
        ("levothyroxine-50mcg", 1, 24, "50 mcg empty stomach, 30 min before breakfast"),
    ),
    "87522002": (("iron-sucrose-100mg", 2, 72, "200 mg IV on alternate days x 5"),),
    "262519004": (
        ("rl-500", 2, 1, "1 L warm Ringer's lactate, then reassess"),
        ("fentanyl-100mcg", 1, 1, "25-50 mcg IV as needed for pain"),
        ("ceftriaxone-1g", 2, 24, "2 g IV once daily"),
    ),
    "82271004": (
        ("levetiracetam-inj-500mg", 1, 12, "500 mg IV every 12 hours"),
        ("paracetamol-inj-1g", 1, 6, "1 g IV every 6 hours"),
    ),
    "10132008": (
        ("rl-500", 2, 1, "Parkland: 4 mL/kg/%TBSA over 24 h, half in 8 h"),
        ("ssd-1pc", 1, 24, "Apply to burns daily after dressing"),
        ("morphine-10mg", 1, 4, "2-4 mg IV every 4 hours as needed"),
    ),
}

ORDERS = {
    "401303003": (
        "hs-Troponin I",
        "Kidney function test (KFT)",
        "ECG (12-lead)",
        "2D echocardiography",
    ),
    "195951007": (
        "Arterial blood gas with lactate",
        "Complete Blood Count (CBC)",
        "X-ray chest PA",
    ),
    "38362002": ("Dengue NS1 antigen", "Complete Blood Count (CBC)"),
    "422504002": ("CT head with contrast", "PT / INR", "Lipid profile"),
    "154283005": ("Xpert MTB/RIF (CBNAAT)", "Liver function test (LFT)"),
    "385093006": (
        "Blood culture and sensitivity",
        "C-reactive protein",
        "X-ray chest PA",
    ),
    "4834000": ("Blood culture and sensitivity", "Widal"),
    "420422005": ("Arterial blood gas with lactate", "Kidney function test (KFT)"),
    "42343007": ("NT-proBNP", "Kidney function test (KFT)", "2D echocardiography"),
    "67782005": ("Arterial blood gas with lactate", "Procalcitonin"),
    "76571007": (
        "Blood culture and sensitivity",
        "Procalcitonin",
        "Arterial blood gas with lactate",
    ),
    "49436004": ("TSH", "PT / INR"),
    "398254007": (
        "Complete Blood Count (CBC)",
        "Liver function test (LFT)",
        "Urine routine and microscopy",
    ),
    "44054006": ("HbA1c", "Fasting plasma glucose"),
    "38341003": ("Kidney function test (KFT)", "Lipid profile"),
    "40930008": ("TSH",),
    "87522002": ("Complete Blood Count (CBC)",),
    "433146000": ("Kidney function test (KFT)", "Complete Blood Count (CBC)"),
    "82271004": ("Complete Blood Count (CBC)", "PT / INR"),
    "262519004": (
        "Blood group and Rh(D)",
        "Complete Blood Count (CBC)",
        "CECT whole abdomen",
    ),
}

# Severity: how far first readings sit from normal, easing over the stay.
ACUTE = {
    "401303003": {"pulse": 34, "sbp": -20, "spo2": -4, "rr": 6},
    "195951007": {"pulse": 28, "spo2": -10, "rr": 14, "temp": 0.6},
    "38362002": {"pulse": 22, "sbp": -18, "temp": 1.8},
    "422504002": {"sbp": 48, "dbp": 20},
    "385093006": {"pulse": 26, "spo2": -7, "rr": 10, "temp": 1.9},
    "4834000": {"pulse": 16, "temp": 2.2},
    "420422005": {"pulse": 30, "sbp": -15, "rr": 12},
    "42343007": {"pulse": 24, "spo2": -6, "rr": 10, "sbp": 18},
    "67782005": {"pulse": 32, "spo2": -12, "rr": 16, "temp": 1.2},
    "76571007": {"pulse": 40, "sbp": -40, "dbp": -25, "temp": 2.1, "rr": 10},
    "49436004": {"pulse": 52},
    "398254007": {"sbp": 50, "dbp": 30},
    "217656007": {"spo2": -5, "rr": 6},
    "262519004": {"pulse": 42, "sbp": -35, "dbp": -20, "rr": 10, "spo2": -6},
    "82271004": {"sbp": 30, "pulse": -10},
    "10132008": {"pulse": 36, "sbp": -12, "rr": 8},
    "46775006": {"rr": 25, "spo2": -8},
}

VENTILATED = {"67782005", "76571007", "82271004"}


# ---------------------------------------------------------------------------


class AiimsSeed:
    def __init__(self, api, now):
        self.api = api
        self.now = now
        self.geo = {}
        self.role_orgs = {}
        self.roles = {}
        self.suppliers = []
        self.facilities = {}
        self.facility_rows = {}
        self.depts = {}
        self.parents = {}
        self.locations = {}
        self.wards = {}
        self.free_beds = {}
        self.users = {}
        self.dept_doctors = {}
        self.dept_nurses = {}
        self.questionnaires = {}
        self.products = {}
        self.knowledge = {}
        self.activities = {}
        self.uhid_config = None
        self.uhid = UHID_START
        self.phone = 100
        self.observations = []

    # -- structure ---------------------------------------------------------

    def geography(self):
        for area in sites.GEO_AREAS:
            self.geo[area.key] = self.api.create_organization(
                org_type="govt",
                name=area.name,
                parent=self.geo[area.parent].id if area.parent else None,
                metadata={
                    "country": "India",
                    "govt_org_type": area.level,
                    "govt_org_children_type": area.children_level,
                },
            )
        for name in ROLE_NAMES:
            self.role_orgs[name] = self.api.create_organization(
                org_type="role", name=name
            )
        self.roles = self.api.get_roles()
        self.suppliers = [
            self.api.create_organization(org_type="product_supplier", name=name)
            for name in sites.SUPPLIERS
        ]
        log("Geography, role organizations and suppliers created")

    def facilities_and_departments(self):
        for site in sites.SITES:
            facility = self.api.create_facility(
                self.geo[site.geo].id,
                name=site.name,
                description=site.description,
                facility_type=site.facility_type,
                address=site.address,
                pincode=site.pincode,
                latitude=site.latitude,
                longitude=site.longitude,
                features=[FEATURES[f] for f in site.features],
                phone_number=phone(self.next_phone()),
                is_public=True,
            )
            self.facilities[site.key] = facility
            self.facility_rows[site.key] = Facility.objects.get(external_id=facility.id)
            depts = {}
            self.parents[site.key] = {}
            for dept, parent, _depth in departments.walk(
                departments.DEPARTMENTS[site.key]
            ):
                self.parents[site.key][dept.name] = parent
                depts[dept.name] = self.api.create_facility_organization(
                    facility.id,
                    name=dept.name,
                    org_type=dept.org_type,
                    description=dept.description,
                    parent=depts[parent].id if parent else None,
                )
            self.depts[site.key] = depts
            log(f"{site.name}: {len(depts)} departments and teams")

    def location_tree(self):
        for site_key, tree in locations.LOCATIONS.items():
            facility_id = self.facilities[site_key].id
            depts = self.depts[site_key]
            # Buildings and floors with no department of their own belong to the
            # facility's administration, so the administrator's bed board starts there.
            admin_org = self.facility_rows[
                site_key
            ].default_internal_organization.external_id
            made, parent_orgs = {}, {}
            wards = {}
            beds = 0
            for loc, parent, _depth in locations.walk(tree):
                # The bed board lists locations linked to the user's own departments.
                # A parent department already covers its divisions' patients, so link
                # the ward to those parents too (the NICU is Pediatrics' as well).
                names = list(loc.departments)
                for name in loc.departments:
                    names += [
                        a for a in self.ancestors(site_key, name) if a not in names
                    ]
                orgs = [depts[name].id for name in names]
                orgs = orgs or parent_orgs.get(parent) or [admin_org]
                parent_orgs[loc.name] = orgs
                made[loc.name] = self.api.create_location(
                    facility_id,
                    name=loc.name,
                    description=loc.description,
                    form=loc.form,
                    mode="instance" if loc.instance else "kind",
                    parent=made[parent].id if parent else None,
                    organizations=[],
                    inventory_usage=loc.inventory_usage,
                    operational_status="U" if loc.instance else "O",
                )
                # The create endpoint validates `organizations` but does not save
                # them, so link the departments explicitly. Linking before the beds
                # exist lets each bed inherit the ward's access when it is created.
                for org in orgs:
                    self.api.add_organization_to_location(
                        facility_id, made[loc.name].id, org
                    )
                if loc.beds:
                    ward_beds = []
                    for number in range(1, loc.beds + 1):
                        ward_beds.append(
                            self.api.create_location(
                                facility_id,
                                name=f"{loc.bed_prefix}{number}",
                                description=f"Bed {number} in {loc.name}.",
                                form="bd",
                                mode="instance",
                                parent=made[loc.name].id,
                                organizations=[],
                                operational_status="U",
                            ).id
                        )
                    wards[loc.name] = (loc, ward_beds)
                    beds += loc.beds
            self.locations[site_key] = made
            self.wards[site_key] = wards
            self.free_beds[site_key] = {
                name: list(
                    FacilityLocation.objects.filter(external_id__in=ids).order_by("id")
                )
                for name, (_loc, ids) in wards.items()
            }
            log(f"{site_key}: {len(made)} locations and {beds} beds")

    def staff(self):
        shared = {ws.key: ws for ws in workspaces.WORKSPACES}
        for persona in people.PERSONAS:
            # The workspace's teams are the persona's patients too: an intensivist
            # covers every ICU, a nursing officer every ward.
            names = [persona.department]
            ws = shared.get(persona.workspace)
            if ws and ws.facility == persona.facility:
                names += [name for name in ws.departments if name not in names]
            self.add_user(
                persona.username,
                persona.name,
                persona.gender,
                persona.role,
                persona.facility,
                persona.department,
                self.topmost(persona.facility, names),
            )
        for dept, names in people.FACULTY.items():
            for name in names:
                plain = name.split(" (")[0]
                if any(p.name == plain for p in people.PERSONAS):
                    continue
                username = "aiims-" + "-".join(
                    plain.removeprefix("Dr ").lower().replace(".", "").split()
                )
                gender = "female" if plain.split()[1] in FEMALE_FACULTY else "male"
                self.add_user(username, plain, gender, "Doctor", "main", dept, [dept])
        # The administrator runs the whole hospital from the facility's root.
        admin = self.users["aiims-admin"]
        for site_key in self.facilities:
            root = self.facility_rows[site_key].default_internal_organization
            self.api.add_user_to_facility_organization(
                self.facilities[site_key].id,
                root.external_id,
                admin.id,
                self.roles["Facility Admin"].id,
            )
        log(f"{len(self.users)} staff accounts created")

    def ancestors(self, site_key, name):
        parents = self.parents[site_key]
        while parents.get(name):
            name = parents[name]
            yield name

    def topmost(self, site_key, names):
        """Keep departments whose parent is not also listed: CARE grants a parent's
        members its children's patients and refuses a second, nested membership."""
        return [
            n for n in names if not any(a in names for a in self.ancestors(site_key, n))
        ]

    def add_user(self, username, name, gender, role, site_key, dept, memberships):
        prefix, first, last = split_name(name)
        user = self.api.create_user(
            self.geo[self.site_geo(site_key)].id,
            role_orgs=[
                {
                    "organization": self.role_orgs[role].id,
                    "role": self.roles[role].id,
                }
            ],
            username=username,
            first_name=first,
            last_name=last,
            prefix=prefix,
            email=f"{username}@demo.care.test",
            password=people.DEMO_PASSWORD,
            phone_number=phone(self.next_phone()),
            gender=gender,
        )
        self.users[username] = user
        for member_of in memberships:
            self.api.add_user_to_facility_organization(
                self.facilities[site_key].id,
                self.depts[site_key][member_of].id,
                user.id,
                self.roles[role].id,
            )
        row = User.objects.get(external_id=user.id)
        if role == "Doctor":
            self.dept_doctors.setdefault((site_key, dept), []).append(row)
        if role == "Nurse":
            self.dept_nurses.setdefault(site_key, []).append(row)

    def site_geo(self, site_key):
        return next(s.geo for s in sites.SITES if s.key == site_key)

    def next_phone(self):
        self.phone += 1
        return self.phone

    # -- forms and workspaces ---------------------------------------------

    def questionnaire_forms(self):
        organizations = [org.id for org in self.role_orgs.values()]
        for form in forms.FORMS:
            questions = [
                self.question(form.slug, q, str(i))
                for i, q in enumerate(form.questions, 1)
            ]
            record = self.api.create_questionnaire(
                organizations,
                {
                    "slug": form.slug,
                    "title": form.title,
                    "description": form.description,
                    "status": "active",
                    "subject_type": "encounter",
                    "version": "1.0",
                    "questions": questions,
                    "tags": [],
                },
            )
            # Create ignores `organizations`, and staff only see forms linked to
            # their role organizations, so link them explicitly.
            self.api.post(
                f"/api/v1/questionnaire/{record.id}/set_organizations/",
                {"organizations": organizations},
            )
            self.questionnaires[form.slug] = record
        log(f"{len(self.questionnaires)} forms created")

    def question(self, slug, q, link):
        data = {
            "id": str(uuid5(NAMESPACE_URL, f"{LOCAL}/forms/{slug}/{link}")),
            "link_id": link,
            "text": q.text,
            "type": q.type,
            "required": q.required,
        }
        if q.type == "group":
            data["questions"] = [
                self.question(slug, child, f"{link}.{i}")
                for i, child in enumerate(q.options, 1)
            ]
        elif q.type == "choice":
            data["answer_option"] = [{"value": option} for option in q.options]
        if q.type == "structured":
            data["structured_type"] = q.structured
        if q.code:
            data["code"] = coding(LOINC, q.code, q.text)
        if q.unit:
            data["unit"] = coding(UCUM, q.unit, q.unit)
        return data

    def clinical_workspaces(self):
        defaults = {}
        for persona in people.PERSONAS:
            if persona.workspace:
                defaults.setdefault(persona.workspace, []).append(persona)
        count = 0
        for ws in workspaces.WORKSPACES:
            template = self.with_form_ids(ws.template)
            placed = {ws.facility: list(ws.departments)}
            for persona in defaults.get(ws.key, ()):
                if persona.facility != ws.facility:
                    placed.setdefault(persona.facility, []).append(persona.department)
            for site_key, dept_names in placed.items():
                record = self.api.post(
                    "/api/v1/workspace/",
                    {
                        "name": ws.name,
                        "description": ws.description,
                        "template": template,
                        "status": "active",
                        "auth_context": "facility",
                        "facility": self.facilities[site_key].id,
                        "inherited": False,
                    },
                )
                self.api.post(
                    f"/api/v1/workspace/{record.id}/set_facility_organizations/",
                    {
                        "facility_organizations": [
                            self.depts[site_key][name].id for name in dept_names
                        ]
                    },
                )
                count += 1
                for persona in defaults.get(ws.key, ()):
                    if persona.facility != site_key:
                        continue
                    WorkSpaceUserDefault.objects.create(
                        workspace_id=self.workspace_pk(record.id),
                        user=User.objects.get(username=persona.username),
                        attribute="scope",
                        value="all",
                    )
        log(f"{count} workspaces created")

    @staticmethod
    def workspace_pk(external_id):
        from care.emr.models.workspace import Workspace

        return Workspace.objects.get(external_id=external_id).pk

    def with_form_ids(self, node):
        if isinstance(node, dict):
            out = {key: self.with_form_ids(value) for key, value in node.items()}
            slug = out.get("questionnaire_slug")
            if slug:
                out["questionnaire"] = self.questionnaires[slug].id
            return out
        if isinstance(node, list):
            return [self.with_form_ids(value) for value in node]
        return node

    def identifiers(self):
        for spec in opd.PATIENT_IDENTIFIERS:
            # Auto-maintained configs are reserved for CARE itself, so the UHID is a
            # normal identifier whose default value numbers new registrations.
            config = {
                "use": "official" if spec["display"] == "UHID" else "secondary",
                "description": spec["description"],
                "system": spec["system"],
                "required": False,
                "unique": spec["unique"],
                "regex": spec["regex"],
                "display": spec["display"],
                "auto_maintained": False,
                "retrieve_config": {"retrieve_partial_search": True},
            }
            if spec["auto_maintained"]:
                config["default_value"] = f'f"{{{UHID_START - 1} + patient_count + 1}}"'
            record = self.api.post(
                "/api/v1/patient_identifier_config/",
                {"config": config, "status": "active"},
            )
            if spec["display"] == "UHID":
                self.uhid_config = record
        log("UHID and ABHA identifier configuration created")

    def encounter_tags(self):
        """AIIMS Triage Protocol colours and the medico-legal flag."""
        self.triage_tags, self.mlc_tags = {}, {}

        def tag(site_key, display, category, description, priority, **extra):
            """Create a tag config through the API; return its row, whose pk is what
            an encounter's `tags` holds."""
            record = self.api.post(
                "/api/v1/tag_config/",
                {
                    "facility": self.facilities[site_key].id,
                    "resource": "encounter",
                    "status": "active",
                    "display": display,
                    "category": category,
                    "description": description,
                    "priority": priority,
                    **extra,
                },
            )
            return TagConfig.objects.get(external_id=record.id)

        for site_key in self.facilities:
            triage = tag(
                site_key,
                "Triage",
                "clinical",
                "AIIMS Triage Protocol colour, set at the triage desk.",
                10,
            )
            self.triage_tags[site_key] = {}
            for rank, (colour, hex_code, meaning) in enumerate(TRIAGE_COLOURS, 1):
                self.triage_tags[site_key][colour] = tag(
                    site_key,
                    colour,
                    "clinical",
                    meaning,
                    rank,
                    parent=str(triage.external_id),
                    metadata={"color": hex_code},
                ).pk
            self.mlc_tags[site_key] = tag(
                site_key,
                "MLC",
                "admin",
                "Medico-legal case: police intimation sent.",
                20,
                metadata={"color": MLC_COLOUR},
            ).pk
        log("Triage colour and MLC encounter tags created")

    # -- catalogue -----------------------------------------------------------

    def categories(self, facility_id, *titles):
        out = {}
        for title in titles:
            out[title] = {
                "product_knowledge": self.api.create_resource_category(
                    facility_id,
                    title,
                    "product_knowledge",
                    slug_value=self.slug("pk", title),
                ).slug,
                "charge_item_definition": self.api.create_resource_category(
                    facility_id,
                    title,
                    "charge_item_definition",
                    slug_value=self.slug("ci", title),
                ).slug,
            }
        return out

    def pharmacy(self):
        for site_key, stores in formulary.STORES.items():
            facility_id = self.facilities[site_key].id
            stocked = {}
            for scope in stores.values():
                for item in self.store_items(scope):
                    stocked.setdefault(item.key, item)
            items = list(stocked.values())
            cats = self.categories(
                facility_id, *sorted({self.category(item) for item in items})
            )
            products = {}
            for item in items:
                payload = self.product_payload(item)
                category = cats[self.category(item)]
                knowledge = self.knowledge.get(item.key)
                if knowledge:
                    # Product knowledge is shared by every facility: price and stock it here.
                    charge = self.api.create_charge_item_definition(
                        facility_id,
                        category=category["charge_item_definition"],
                        **payload["charge_item_definition"],
                    )
                    product = self.api.create_product(
                        facility_id,
                        product_knowledge_slug=knowledge,
                        charge_item_definition=charge.slug,
                        **payload["product_extras"],
                    )
                else:
                    product, created = self.api.create_facility_product(
                        facility_id, payload, category
                    )
                    self.knowledge[item.key] = created.slug
                products[item.key] = product
            self.products[site_key] = products
            supplier = cycle(self.suppliers)
            lines = 0
            for store_name, scope in stores.items():
                store = self.locations[site_key][store_name]
                vendor = next(supplier)
                request = self.api.create_request_order(
                    facility_id,
                    name=f"Opening stock: {store_name}",
                    destination=store.id,
                    supplier=vendor.id,
                )
                delivery = self.api.create_delivery_order(
                    facility_id,
                    name=f"Opening stock delivery: {store_name}",
                    destination=store.id,
                    supplier=vendor.id,
                )
                for item in self.store_items(scope):
                    quantity = self.opening_quantity(item, scope)
                    product = products[item.key]
                    supply = self.api.create_supply_request(
                        order=request.id,
                        item=product.product_knowledge["id"],
                        quantity=quantity,
                    )
                    received = self.api.create_supply_delivery(
                        order=delivery.id,
                        supplied_item=product.id,
                        supplied_item_quantity=quantity,
                        supply_request=supply.id,
                    )
                    self.api.update_supply_delivery(
                        received.id, status="completed", order=delivery.id
                    )
                    lines += 1
            log(f"{site_key}: {len(products)} products, {lines} opening stock lines")

    @staticmethod
    def store_items(scope):
        everything = [*formulary.MEDICINES, *formulary.SUPPLIES]
        if scope == "all":
            return everything
        if scope == "outpatient":
            return [
                m
                for m in formulary.MEDICINES
                if formulary.ROUTES.get(m.route.split("/")[0], ("",))[0] == "26643006"
                or m.route in {"Ophthalmic", "Topical", "Inhalation"}
            ]
        return [item for item in everything if item.category in scope]

    @staticmethod
    def opening_quantity(item, scope):
        if isinstance(item, formulary.Supply):
            return item.pack * (2 if item.category == "Implants" else 20)
        multiplier = 30 if scope == "all" else 10
        return max(item.pack, 10) * multiplier

    @staticmethod
    def category(item):
        return item.category

    @staticmethod
    def unit(item):
        name = item.unit
        return {
            "system": UCUM,
            "code": "{" + name.replace(" ", "-") + "}",
            "display": name,
        }

    def product_payload(self, item):
        is_medicine = isinstance(item, formulary.Medicine)
        unit = self.unit(item)
        knowledge = {
            "name": item.name,
            "slug_value": f"aiims-{item.key}"[:36],
            "alternate_identifier": item.key.upper(),
            "product_type": "medication" if is_medicine else "consumable",
            "base_unit": unit,
            "names": [],
        }
        if is_medicine:
            knowledge["definitional"] = {
                "dosage_form": self.dose_form(item.form),
                "intended_routes": self.routes(item.route),
                "ingredients": [],
            }
            knowledge["storage_guidelines"] = [
                {
                    "note": item.storage,
                    "stability_duration": {
                        "unit": coding(UCUM, "a", "year"),
                        "value": 2,
                    },
                }
            ]
        per_unit = round(item.mrp / max(item.pack, 1), 2)
        notes = []
        if is_medicine:
            notes.append(f"NLEM {item.nlem}")
            if item.schedule:
                notes.append(f"Schedule {item.schedule}")
        notes.append(f"MRP source: {item.price_source}")
        return {
            "product_knowledge": knowledge,
            "charge_item_definition": {
                "title": item.name,
                "slug_value": f"aiims-{item.key}"[:36],
                "description": f"{item.name}. {item.pack_label}. {'; '.join(notes)}.",
                "price_components": build_price_components(per_unit),
            },
            "product_extras": {
                "purchase_price": str(round(per_unit * 0.8, 2)),
                "standard_pack_size": item.pack,
                "batch": {"lot_number": f"AI-{item.key[:10].upper()}-26"},
                "expiration_date": "2028-03-31T00:00:00Z",
            },
        }

    @staticmethod
    def dose_form(form):
        aliases = {
            "Dispersible tablet": "Tablet",
            "Prolonged-release tablet": "Tablet",
            "Sublingual tablet": "Tablet",
            "Concentrate for infusion": "Solution for infusion",
            "Powder for infusion": "Powder for injection",
            "Emulsion for injection": "Solution for injection",
            "Powder for oral solution": "Oral solution",
            "Powder for oral suspension": "Oral suspension",
        }
        code = formulary.DOSE_FORMS.get(aliases.get(form, form))
        if not code:
            return None
        return coding(SNOMED, code[0], code[1])

    @staticmethod
    def routes(route):
        out = []
        for part in route.replace(" (diluted)", "").split("/"):
            code = formulary.ROUTES.get(part.strip())
            if code and code[0] not in [r["code"] for r in out]:
                out.append(coding(SNOMED, code[0], code[1]))
        return out

    def services_and_tests(self):
        site_key = "main"
        facility_id = self.facilities[site_key].id
        depts = self.depts[site_key]
        locs = self.locations[site_key]
        services = {}
        for name, kind, dept, rooms, description in diagnostics.SERVICES:
            services[name] = self.api.create_healthcare_service(
                facility_id,
                name=name,
                extra_details=description,
                managing_organization=depts[dept].id,
                internal_type=kind,
                styling_metadata={},
                locations=[locs[room].id for room in rooms],
            )
        charge_lab = self.api.create_resource_category(
            facility_id, "Laboratory", "charge_item_definition", slug_value="ci-lab"
        )
        activity_lab = self.api.create_resource_category(
            facility_id, "Laboratory", "activity_definition", slug_value="ad-lab"
        )
        stock = {}
        for test in STOCK_LAB_TESTS:
            stock[test["observation"]["title"]] = test
            stock[test["activity"]["title"]] = test
        for test in diagnostics.LAB_TESTS:
            payload = self.lab_payload(test, stock.get(test.reuse))
            service = services[test.service]
            room = next(iter(service.locations), None)
            self.api.create_lab_test(
                facility_id,
                payload,
                service_id=service.id,
                location_id=room["id"] if room else locs["SmartLab"].id,
                charge_category_slug=charge_lab.slug,
                activity_category_slug=activity_lab.slug,
            )
        for kind in ("imaging", "surgical_procedure"):
            charge_cat = self.api.create_resource_category(
                facility_id,
                kind.replace("_", " ").title(),
                "charge_item_definition",
                slug_value=self.slug("ci", kind),
            )
            activity_cat = self.api.create_resource_category(
                facility_id,
                kind.replace("_", " ").title(),
                "activity_definition",
                slug_value=self.slug("ad", kind),
            )
            for proc in diagnostics.PROCEDURES:
                if proc.classification != kind:
                    continue
                charge = self.api.create_charge_item_definition(
                    facility_id,
                    title=proc.title,
                    slug_value=self.slug("chg", proc.title),
                    description=self.price_note(proc),
                    price_components=build_price_components(proc.patient_charge),
                    category=charge_cat.slug,
                )
                service = services.get(proc.service)
                self.api.create_activity_definition(
                    facility_id,
                    title=proc.title,
                    slug_value=self.slug("act", proc.title),
                    code=coding(
                        f"{LOCAL}/procedures", self.slug("", proc.title)[1:], proc.title
                    ),
                    classification=kind,
                    description=proc.note or proc.title,
                    usage=proc.note or proc.title,
                    locations=[locs[proc.location].id],
                    specimen_requirements=[],
                    observation_result_requirements=[],
                    charge_item_definitions=[charge.slug],
                    healthcare_service=service.id if service else None,
                    category=activity_cat.slug,
                )
        ward_cat = self.api.create_resource_category(
            facility_id,
            "Registration and ward",
            "charge_item_definition",
            slug_value="ci-ward",
        )
        for title, amount, source in diagnostics.WARD_CHARGES:
            self.api.create_charge_item_definition(
                facility_id,
                title=title,
                slug_value=self.slug("ward", title),
                description=f"AIIMS charge ({source}).",
                price_components=build_price_components(amount),
                category=ward_cat.slug,
            )
        self.activities = {
            row.title: row
            for row in ActivityDefinition.objects.filter(
                facility=self.facility_rows[site_key]
            )
        }
        log(
            f"{len(services)} services, {len(diagnostics.LAB_TESTS)} lab tests, "
            f"{len(diagnostics.PROCEDURES)} procedures and ward charges created"
        )

    @staticmethod
    def slug(prefix, title):
        text = "".join(c if c.isalnum() else "-" for c in title.lower())
        text = "-".join(part for part in text.split("-") if part)
        return f"{prefix}-{text}"[:36].rstrip("-")

    @staticmethod
    def price_note(item):
        charge = item.patient_charge
        if charge == 0 and item.list_price:
            return (
                f"List price Rs {item.list_price:g} ({item.price_source}); free at AIIMS "
                f"(investigations up to Rs {diagnostics.WAIVER_LIMIT} are not charged)."
            )
        return f"AIIMS charge Rs {charge:g} ({item.price_source})."

    def lab_payload(self, test, stock):
        charge = {
            "title": test.title,
            "slug_value": self.slug("lab", test.title),
            "price_components": build_price_components(test.patient_charge),
            "description": self.price_note(test),
            "purpose": test.analytes,
        }
        if stock:
            return {
                "specimen": {
                    **stock["specimen"],
                    "title": f"{test.title} specimen",
                    "slug_value": self.slug("spec", test.title),
                },
                "observation": {
                    **stock["observation"],
                    "title": test.title,
                    "slug_value": self.slug("obs", test.title),
                },
                "charge_item_definition": charge,
                "activity": {
                    **stock["activity"],
                    "title": test.title,
                    "slug_value": self.slug("lab", test.title),
                },
            }
        loinc = (
            coding(LOINC, test.loinc, test.title)
            if test.loinc
            else coding(f"{LOCAL}/tests", self.slug("", test.title)[1:], test.title)
        )
        return {
            "specimen": {
                "title": f"{test.title} specimen",
                "slug_value": self.slug("spec", test.title),
                "description": f"{test.specimen} in {test.container}.",
                "type_collected": coding(
                    f"{LOCAL}/specimen", self.slug("", test.specimen)[1:], test.specimen
                ),
            },
            "observation": {
                "title": test.title,
                "slug_value": self.slug("obs", test.title),
                "category": "laboratory",
                "description": test.analytes,
                "code": loinc,
                "permitted_data_type": "string",
                "qualified_ranges": [],
            },
            "charge_item_definition": charge,
            "activity": {
                "title": test.title,
                "slug_value": self.slug("lab", test.title),
                "code": loinc,
                "description": f"{test.analytes}. Turnaround {test.tat}.",
                "usage": f"{test.specimen}, {test.container}. Turnaround {test.tat}.",
                "diagnostic_report_codes": [loinc],
            },
        }

    def clinics(self):
        tomorrow = self.now.date() + timedelta(days=1)
        valid_to = self.now.date() + timedelta(days=28)
        for site_key in self.facilities:
            for name, short in opd.TOKEN_CATEGORIES:
                self.api.create_token_category(
                    self.facilities[site_key].id,
                    resource_type="location",
                    name=name,
                    shorthand=short,
                )
        for clinic in opd.CLINICS:
            site_key = self.site_of_location(clinic.room)
            facility_id = self.facilities[site_key].id
            room = self.locations[site_key][clinic.room]
            self.api.create_schedule(
                facility_id,
                resource_type="location",
                resource_id=room.id,
                name=clinic.name,
                valid_from=f"{self.now.date()}T00:00:00",
                valid_to=f"{valid_to}T23:59:59",
                availabilities=[
                    {
                        "name": clinic.name,
                        "slot_type": "appointment",
                        "slot_size_in_minutes": clinic.slot_minutes,
                        "tokens_per_slot": clinic.tokens_per_slot,
                        "reason": f"{clinic.department} ({clinic.source})",
                        "availability": [
                            {
                                "day_of_week": day,
                                "start_time": clinic.start,
                                "end_time": clinic.end,
                            }
                            for day in clinic.days
                        ],
                    }
                ],
            )
        log(f"{len(opd.CLINICS)} OPD clinic schedules created (from {tomorrow})")

    def site_of_location(self, name):
        return next(key for key, made in self.locations.items() if name in made)

    # -- patients ------------------------------------------------------------

    def detailed_patients(self):
        seen = {}
        ordered = sorted(
            patients.SCENARIOS, key=lambda s: (s.facility != "ballabgarh", -s.day)
        )
        for index, scenario in enumerate(ordered):
            key = (scenario.name, scenario.age)
            if key not in seen:
                seen[key] = self.register(scenario, index)
            self.admit(scenario, seen[key], index, detailed=True)
        log(
            f"{len(patients.SCENARIOS)} detailed charts written for {len(seen)} patients"
        )

    def register(
        self, scenario, index, name=None, age=None, gender=None, locality=None
    ):
        site = next(s for s in sites.SITES if s.key == scenario.facility)
        age = scenario.age if age is None else age
        dob = self.now.date() - timedelta(days=age * 365 + 30 + (index * 47) % 300)
        if age == 0:
            dob = self.now.date() - timedelta(days=scenario.day + 1)
        self.uhid += 1
        return self.api.create_patient(
            self.geo[site.geo].id,
            name=name or scenario.name,
            gender=gender or scenario.gender,
            phone_number=patient_phone(index),
            address=f"{locality or scenario.locality}, {self.district(site)}",
            pincode=site.pincode,
            date_of_birth=dob.isoformat(),
            blood_group=BLOOD_GROUPS[index % len(BLOOD_GROUPS)],
            identifiers=[{"config": self.uhid_config.id, "value": str(self.uhid - 1)}],
        )

    @staticmethod
    def district(site):
        return next(g.name for g in sites.GEO_AREAS if g.key == site.geo)

    def admit(self, scenario, patient, index, detailed):
        site_key = scenario.facility
        dept = self.depts[site_key][scenario.department]
        hours = (index * 7) % 11 + 1
        if scenario.encounter_class == "amb":
            hours = 1 + index % 3
        start = self.now - timedelta(days=scenario.day, hours=hours, minutes=index % 50)
        status = "in_progress"
        end = None
        # A patient first seen at Ballabgarh was referred onwards the day before.
        if site_key == "ballabgarh" and any(
            s.name == scenario.name and s.facility != "ballabgarh"
            for s in patients.SCENARIOS
        ):
            start = self.now - timedelta(days=1, hours=5)
            end = start + timedelta(hours=2)
            status = "completed"
        encounter_class = scenario.encounter_class
        priority = {"emer": "emergency", "imp": "urgent"}.get(
            encounter_class, "routine"
        )
        # Admission adds the ward's teams, so the unit's staff can see the patient.
        ward = self.wards[site_key].get(scenario.location)
        organizations = [dept.id]
        for name in ward[0].departments if ward else ():
            org = self.depts[site_key][name].id
            if org not in organizations:
                organizations.append(org)
        record = self.api.create_encounter(
            patient.id,
            self.facilities[site_key].id,
            organizations=organizations,
            status=status,
            encounter_class=encounter_class,
            priority=priority,
            period={"start": start.isoformat()},
            hospitalization={
                "admit_source": "emd" if encounter_class in {"emer", "imp"} else "outp",
                "re_admission": False,
                "diet_preference": "vegetarian" if index % 3 else "none",
            },
            external_identifier=f"IP-{self.now:%y}-{index + 1:05}"
            if encounter_class == "imp"
            else None,
        )
        encounter = Encounter.objects.get(external_id=record.id)
        doctor = self.attending(site_key, scenario.department)
        nurse = self.nurse(site_key)
        history = [{"status": status, "moved_at": start.isoformat()}]
        encounter.status_history = {"history": history}
        encounter.care_team = [
            {
                "user_id": doctor.pk,
                "role": coding(SNOMED, "158965000", "Medical practitioner"),
            }
        ]
        encounter.created_by = encounter.updated_by = nurse or doctor
        encounter.tags = self.tags_for(site_key, scenario)
        if end:
            encounter.period = {"start": start.isoformat(), "end": end.isoformat()}
        encounter.save(
            update_fields=[
                "status_history",
                "care_team",
                "period",
                "created_by",
                "updated_by",
                "tags",
            ]
        )
        Encounter.objects.filter(pk=encounter.pk).update(created_date=start)
        if status == "in_progress":
            self.assign_bed(site_key, scenario.location, encounter, start)
        code = scenario.code
        self.condition(encounter, scenario, code, start, doctor)
        if not detailed:
            self.vitals(encounter, code, start, nurse or doctor, sets=1)
            return encounter
        self.vitals(encounter, code, start, nurse or doctor)
        if (
            encounter.current_location
            and "ICU" in encounter.current_location.parent.name
        ):
            self.icu_charts(encounter, code, start, nurse or doctor)
        if "NICU" in scenario.location:
            self.neonatal_charts(encounter, start, nurse or doctor)
        if "Haemodialysis" in scenario.location:
            self.dialysis_charts(encounter, start, nurse or doctor)
        self.prescribe(encounter, scenario, code, start, doctor)
        self.order(encounter, code, start, doctor)
        self.note(encounter, scenario, start, doctor)
        return encounter

    def tags_for(self, site_key, scenario):
        tags = []
        colour = TRIAGE_AREAS.get(scenario.location)
        if colour and scenario.encounter_class == "emer":
            tags.append(self.triage_tags[site_key][colour])
        if site_key in MLC_SITES:
            tags.append(self.mlc_tags[site_key])
        return tags

    def attending(self, site_key, dept_name):
        doctors = self.dept_doctors.get((site_key, dept_name))
        if doctors:
            return doctors[0]
        org = self.depts[site_key][dept_name]
        parent = org.get("parent") or {}
        while parent:
            for (key, name), users in self.dept_doctors.items():
                if key == site_key and self.depts[site_key][name].id == parent.get(
                    "id"
                ):
                    return users[0]
            parent = parent.get("parent") or {}
        fallback = {
            "main": "aiims-medicine",
            "trauma": "aiims-trauma",
            "nci": "nci-oncology",
            "ballabgarh": "ballabgarh-mo",
        }[site_key]
        return User.objects.get(username=fallback)

    def nurse(self, site_key):
        nurses = self.dept_nurses.get(site_key)
        return nurses[0] if nurses else None

    def assign_bed(self, site_key, ward_name, encounter, start):
        beds = self.free_beds[site_key].get(ward_name)
        if not beds:
            return None
        bed = beds.pop(0)
        FacilityLocationEncounter.objects.create(
            encounter=encounter,
            location=bed,
            status="active",
            start_datetime=start,
            created_by=encounter.created_by,
            updated_by=encounter.created_by,
        )
        encounter.current_location = bed
        encounter.save(update_fields=["current_location"])
        bed.current_encounter = encounter
        bed.operational_status = "O"
        bed.save(update_fields=["current_encounter", "operational_status"])
        return bed

    def condition(self, encounter, scenario, code, start, doctor):
        system = SNOMED if scenario.code else f"{LOCAL}/conditions"
        chronic = encounter.encounter_class == "amb" and code in {
            "44054006",
            "38341003",
            "40930008",
            "433146000",
            "77075001",
        }
        row = Condition.objects.create(
            patient=encounter.patient,
            encounter=encounter,
            clinical_status="active",
            verification_status="confirmed" if scenario.code else "provisional",
            category="chronic_condition" if chronic else "encounter_diagnosis",
            severity="severe" if encounter.encounter_class == "emer" else "moderate",
            onset={"onset_datetime": start.isoformat()},
            recorded_date=start,
            code=coding(system, code or "uncoded", scenario.condition),
            note=scenario.story,
            created_by=doctor,
            updated_by=doctor,
        )
        Condition.objects.filter(pk=row.pk).update(
            created_date=start + timedelta(minutes=15)
        )

    # -- observations ----------------------------------------------------------

    def reading(
        self, encounter, at, code, display, value, unit, author, category="vital-signs"
    ):
        self.observations.append(
            Observation(
                patient=encounter.patient,
                encounter=encounter,
                status="final",
                value_type="quantity",
                value={"value": str(value), "unit": coding(UCUM, unit[0], unit[1])},
                subject_type="encounter",
                subject_id=encounter.external_id,
                effective_datetime=at,
                main_code=coding(LOINC, code, display),
                category=coding(CATEGORY, category, category.replace("-", " ").title()),
                performer={"type": "user", "id": str(author.external_id)},
                data_entered_by=author,
                created_by=author,
                updated_by=author,
                note="",
            )
        )

    def vitals(self, encounter, code, start, author, sets=None):
        age = self.age(encounter)
        base = self.baseline(age)
        acute = ACUTE.get(code, {})
        in_icu = bool(
            encounter.current_location
            and "ICU"
            in (
                encounter.current_location.parent.name
                if encounter.current_location.parent
                else ""
            )
        )
        hours = (
            2 if in_icu else 4 if encounter.encounter_class in {"imp", "emer"} else 0
        )
        span = self.now - start
        if sets is None:
            sets = (
                1
                if not hours
                else max(2, min(int(span.total_seconds() // (hours * 3600)) + 1, 48))
            )
        step = span / max(sets - 1, 1) if sets > 1 else timedelta(0)
        for n in range(sets):
            at = start + timedelta(minutes=5) + step * n
            if at > self.now:
                at = self.now - timedelta(minutes=5)
            ease = 1 - (n / max(sets - 1, 1)) * 0.7
            wobble = ((encounter.pk * 7 + n * 5) % 9) - 4
            values = {
                "pulse": base["pulse"] + acute.get("pulse", 0) * ease + wobble,
                "sbp": base["sbp"] + acute.get("sbp", 0) * ease + wobble * 1.5,
                "dbp": base["dbp"] + acute.get("dbp", 0) * ease + wobble,
                "rr": base["rr"] + acute.get("rr", 0) * ease + wobble / 3,
                "spo2": min(
                    100, base["spo2"] + acute.get("spo2", 0) * ease + (wobble % 2)
                ),
                "temp": base["temp"] + acute.get("temp", 0) * ease + wobble / 20,
            }
            for key, (loinc, display, unit, digits) in VITAL_CODES.items():
                value = round(values[key], digits) if digits else round(values[key])
                self.reading(encounter, at, loinc, display, value, unit, author)
            if code in {"420422005", "44054006", "4855003"}:
                glucose = (380 if code == "420422005" else 190) * ease + 110 * (
                    1 - ease
                )
                self.reading(
                    encounter,
                    at,
                    "2339-0",
                    "Glucose [Mass/volume] in Blood",
                    round(glucose),
                    ("mg/dL", "mg/dL"),
                    author,
                )

    def icu_charts(self, encounter, code, start, author):
        span_hours = int((self.now - start).total_seconds() // 3600)
        severe = code in VENTILATED
        for hour in range(2, span_hours, 6):
            at = start + timedelta(hours=hour)
            ease = hour / max(span_hours, 1)
            ph = 7.24 + 0.16 * ease if severe else 7.36 + 0.04 * ease
            self.lab(
                encounter,
                at,
                "2744-1",
                "pH of Arterial blood",
                round(ph, 2),
                ("[pH]", "pH"),
                author,
            )
            self.lab(
                encounter,
                at,
                "2019-8",
                "Carbon dioxide [Partial pressure] in Arterial blood",
                round(52 - 12 * ease if severe else 40),
                ("mm[Hg]", "mmHg"),
                author,
            )
            self.lab(
                encounter,
                at,
                "2703-7",
                "Oxygen [Partial pressure] in Arterial blood",
                round(58 + 32 * ease),
                ("mm[Hg]", "mmHg"),
                author,
            )
            self.lab(
                encounter,
                at,
                "1960-4",
                "Bicarbonate [Moles/volume] in Arterial blood",
                round(17 + 6 * ease, 1),
                ("mmol/L", "mmol/L"),
                author,
            )
            self.lab(
                encounter,
                at,
                "2518-9",
                "Lactate [Moles/volume] in Arterial blood",
                round(4.6 - 3.2 * ease if code == "76571007" else 2.1 - ease, 1),
                ("mmol/L", "mmol/L"),
                author,
            )
        for hour in range(1, span_hours, 4):
            at = start + timedelta(hours=hour)
            ease = hour / max(span_hours, 1)
            if severe:
                self.reading(
                    encounter,
                    at,
                    "3150-0",
                    "Inhaled oxygen concentration",
                    round(80 - 40 * ease),
                    ("%", "%"),
                    author,
                )
                self.reading(
                    encounter,
                    at,
                    "76248-4",
                    "PEEP Respiratory system",
                    round(12 - 4 * ease),
                    ("cm[H2O]", "cmH2O"),
                    author,
                )
                self.reading(
                    encounter,
                    at,
                    "76531-3",
                    "Peak inspiratory pressure",
                    round(30 - 6 * ease),
                    ("cm[H2O]", "cmH2O"),
                    author,
                )
                self.reading(
                    encounter,
                    at,
                    "76222-9",
                    "Tidal volume setting",
                    420,
                    ("mL", "mL"),
                    author,
                )
            self.reading(
                encounter,
                at,
                "8975-5",
                "Fluid intake intravascular",
                250 + (hour % 3) * 50,
                ("mL", "mL"),
                author,
            )
            self.reading(
                encounter,
                at,
                "8953-2",
                "Fluid intake enteral tube",
                150 if hour > FEEDS_START_HOUR else 0,
                ("mL", "mL"),
                author,
            )
            self.reading(
                encounter,
                at,
                "9187-6",
                "Urine output",
                round(120 + 80 * ease),
                ("mL", "mL"),
                author,
            )

    def lab(self, encounter, at, *args):
        self.reading(encounter, at, *args, category="laboratory")

    def neonatal_charts(self, encounter, start, author):
        days = max(1, (self.now - start).days + 1)
        for day in range(days + 1):
            at = min(
                start + timedelta(days=day, hours=1), self.now - timedelta(minutes=30)
            )
            self.reading(
                encounter,
                at,
                "29463-7",
                "Body weight",
                round(1.82 - 0.03 * day + 0.01 * max(0, day - 2), 2),
                ("kg", "kg"),
                author,
            )
        for hour in range(2, int((self.now - start).total_seconds() // 3600), 3):
            at = start + timedelta(hours=hour)
            self.reading(
                encounter,
                at,
                "8953-2",
                "Fluid intake enteral tube",
                8 + hour // 6,
                ("mL", "mL"),
                author,
            )
            self.reading(
                encounter,
                at,
                "8975-5",
                "Fluid intake intravascular",
                12,
                ("mL", "mL"),
                author,
            )
            self.reading(
                encounter,
                at,
                "9187-6",
                "Urine output",
                9 + hour % 4,
                ("mL", "mL"),
                author,
            )

    def dialysis_charts(self, encounter, start, author):
        for n, (sbp, dbp, pulse) in enumerate(
            ((168, 96, 92), (150, 88, 88), (138, 82, 84), (132, 80, 82))
        ):
            at = start + timedelta(minutes=10 + n * 70)
            if at > self.now:
                break
            self.reading(
                encounter,
                at,
                "8480-6",
                "Systolic blood pressure",
                sbp,
                ("mm[Hg]", "mmHg"),
                author,
            )
            self.reading(
                encounter,
                at,
                "8462-4",
                "Diastolic blood pressure",
                dbp,
                ("mm[Hg]", "mmHg"),
                author,
            )
            self.reading(
                encounter,
                at,
                "8867-4",
                "Heart rate",
                pulse,
                ("/min", "beats/min"),
                author,
            )
        self.reading(
            encounter,
            start + timedelta(minutes=5),
            "29463-7",
            "Body weight",
            68.4,
            ("kg", "kg"),
            author,
        )

    @staticmethod
    def age(encounter):
        patient = encounter.patient
        if patient.date_of_birth:
            return (timezone.localdate() - patient.date_of_birth).days // 365
        return timezone.localdate().year - (patient.year_of_birth or 1980)

    @staticmethod
    def baseline(age):
        if age < 1:
            return {
                "pulse": 142,
                "sbp": 66,
                "dbp": 40,
                "rr": 46,
                "spo2": 96,
                "temp": 36.8,
            }
        if age < PRESCHOOL_AGE:
            return {
                "pulse": 110,
                "sbp": 94,
                "dbp": 58,
                "rr": 26,
                "spo2": 97,
                "temp": 36.9,
            }
        return {"pulse": 80, "sbp": 124, "dbp": 78, "rr": 16, "spo2": 98, "temp": 36.8}

    def flush_observations(self):
        Observation.objects.bulk_create(self.observations, batch_size=1000)
        Observation.objects.filter(
            pk__in=[o.pk for o in self.observations if o.pk]
        ).update(
            created_date=F("effective_datetime"), modified_date=F("effective_datetime")
        )
        log(f"{len(self.observations)} observations recorded")
        self.observations = []

    # -- prescriptions, orders, notes -------------------------------------------

    def prescribe(self, encounter, scenario, code, start, doctor):
        lines = THERAPY.get(code)
        if not lines:
            return
        site_key = scenario.facility
        products = self.products.get(site_key, {})
        prescription = MedicationRequestPrescription.objects.create(
            encounter=encounter,
            patient=encounter.patient,
            name=f"{scenario.condition}: initial orders",
            note=f"Started by {doctor.first_name} {doctor.last_name}.",
            status="active",
            prescribed_by=doctor,
            created_by=doctor,
            updated_by=doctor,
        )
        at = start + timedelta(minutes=40)
        for item, count, hours, text in lines:
            product = None
            medication = item if isinstance(item, dict) else None
            route = None
            unit = coding(UCUM, "{tablet}", "tablet")
            if not medication:
                medicine = next(m for m in formulary.MEDICINES if m.key == item)
                unit = self.unit(medicine)
                routes = self.routes(medicine.route)
                route = routes[0] if routes else None
                api_product = products.get(item) or self.products["main"].get(item)
                if api_product:
                    product = ProductKnowledge.objects.get(
                        external_id=api_product.product_knowledge["id"]
                    )
                else:
                    medication = coding(f"{LOCAL}/formulary", item, medicine.name)
            instruction = {
                "sequence": 1,
                "text": text,
                "patient_instruction": text,
                "as_needed_boolean": "as needed" in text or "if " in text,
                "dose_and_rate": {
                    "type": "ordered",
                    "dose_quantity": {"value": str(count), "unit": unit},
                },
                "timing": {
                    "repeat": {
                        "frequency": 1,
                        "period": hours,
                        "period_unit": "h",
                        "bounds_duration": {"value": 7, "unit": "d"},
                    }
                },
            }
            if route:
                instruction["route"] = route
            row = MedicationRequest.objects.create(
                encounter=encounter,
                patient=encounter.patient,
                prescription=prescription,
                requester=doctor,
                requested_product=product,
                medication=medication,
                status="active",
                intent="order",
                category="outpatient"
                if encounter.encounter_class == "amb"
                else "inpatient",
                priority="stat" if encounter.encounter_class == "emer" else "routine",
                do_not_perform=False,
                authored_on=at,
                dosage_instruction=[instruction],
                note=scenario.condition,
                dispense_status="incomplete",
                created_by=doctor,
                updated_by=doctor,
            )
            MedicationRequest.objects.filter(pk=row.pk).update(created_date=at)

    def order(self, encounter, code, start, doctor):
        if encounter.facility_id != self.facility_rows["main"].pk:
            return
        for n, title in enumerate(ORDERS.get(code, ("Complete Blood Count (CBC)",))):
            activity = self.activities.get(title)
            if not activity:
                continue
            at = start + timedelta(minutes=30 + n * 5)
            row = ServiceRequest.objects.create(
                facility=encounter.facility,
                patient=encounter.patient,
                encounter=encounter,
                title=activity.title,
                category=activity.classification,
                intent="order",
                priority="urgent" if encounter.encounter_class != "amb" else "routine",
                status="active",
                occurance=at,
                code=activity.code,
                locations=activity.locations,
                healthcare_service=activity.healthcare_service,
                activity_definition=activity,
                requester=doctor,
                note="",
                created_by=doctor,
                updated_by=doctor,
            )
            ServiceRequest.objects.filter(pk=row.pk).update(created_date=at)

    def note(self, encounter, scenario, start, doctor):
        thread = NoteThread.objects.create(
            thread_type="patient",
            patient=encounter.patient,
            encounter=encounter,
            title="Admission note"
            if encounter.encounter_class == "imp"
            else "Clinical note",
            created_by=doctor,
            updated_by=doctor,
        )
        message = NoteMessage.objects.create(
            thread=thread,
            message=scenario.story,
            created_by=doctor,
            updated_by=doctor,
        )
        at = start + timedelta(minutes=45)
        NoteMessage.objects.filter(pk=message.pk).update(
            created_date=at, modified_date=at
        )

    # -- occupancy -------------------------------------------------------------

    def fill_wards(self):
        made = 0
        names = cycle(FILLER_NAMES)
        for site_key, wards in self.wards.items():
            for ward_name, (loc, _ids) in wards.items():
                free = self.free_beds[site_key][ward_name]
                share = (
                    SHORT_STAY_OCCUPANCY
                    if any(w in ward_name for w in SHORT_STAY_WORDS)
                    else OCCUPANCY
                )
                target = round(loc.beds * share) - (loc.beds - len(free))
                dept = (loc.departments or ("Medicine",))[0]
                if dept not in self.depts[site_key]:
                    dept = next(iter(self.depts[site_key]))
                emergency = ward_name in TRIAGE_AREAS
                pool = (
                    AREA_CASES.get(ward_name)
                    or FILLER_CASES.get(dept)
                    or FILLER_CASES["default"]
                )
                for n in range(max(target, 0)):
                    name, gender, locality = next(names)
                    case_code, case_name, age = pool[(made + n) % len(pool)]
                    if "NICU" in ward_name or "Neonatal" in ward_name:
                        name, age = f"Baby of {name.split()[0]}", 0
                    elif "Paediatric" in ward_name or "PICU" in ward_name:
                        age = 2 + (made + n) % 10
                    elif any(
                        w in ward_name
                        for w in ("Labour", "Antenatal", "Postnatal", "Maternity")
                    ):
                        gender = "female"
                        age = 21 + (made + n) % 12
                    scenario = patients.Scenario(
                        name=name,
                        age=age,
                        gender=gender,
                        locality=locality,
                        facility=site_key,
                        encounter_class="emer" if emergency else "imp",
                        location=ward_name,
                        department=dept,
                        condition=case_name,
                        code=case_code,
                        code_source="casebook",
                        story=(
                            f"Brought to {ward_name} with {case_name.lower()}."
                            if emergency
                            else f"Admitted to {ward_name} with {case_name.lower()}."
                        ),
                        # An emergency visit is today's; ward stays run up to a week.
                        day=0 if emergency else 1 + (made + n) % 6,
                    )
                    patient = self.register(scenario, 1000 + made + n)
                    self.admit(scenario, patient, 1000 + made + n, detailed=False)
                made += max(target, 0)
            log(f"{site_key}: wards filled")
        log(
            f"{made} further admissions bring the wards to about {OCCUPANCY:.0%} occupancy"
        )


VITAL_CODES = {
    "pulse": ("8867-4", "Heart rate", ("/min", "beats/min"), 0),
    "sbp": ("8480-6", "Systolic blood pressure", ("mm[Hg]", "mmHg"), 0),
    "dbp": ("8462-4", "Diastolic blood pressure", ("mm[Hg]", "mmHg"), 0),
    "rr": ("9279-1", "Respiratory rate", ("/min", "breaths/min"), 0),
    "spo2": (
        "59408-5",
        "Oxygen saturation in Arterial blood by Pulse oximetry",
        ("%", "%"),
        0,
    ),
    "temp": ("8310-5", "Body temperature", ("Cel", "°C"), 1),
}

FEMALE_FACULTY = {
    "Kavita",
    "Neha",
    "Lata",
    "Ritu",
    "Smita",
    "Ananya",
    "Priya",
    "Geeta",
    "Nandini",
}

FIRST_MALE = (
    "Rajesh",
    "Sunil",
    "Anil",
    "Mahesh",
    "Ravi",
    "Ashok",
    "Pawan",
    "Naresh",
    "Vijay",
    "Sanjay",
    "Manoj",
    "Deepak",
    "Amit",
    "Rakesh",
    "Satish",
    "Yogesh",
    "Jitender",
    "Mohit",
    "Arif",
    "Harpreet",
)
FIRST_FEMALE = (
    "Sunita",
    "Kiran",
    "Pooja",
    "Anita",
    "Rekha",
    "Seema",
    "Neelam",
    "Kavita",
    "Usha",
    "Poonam",
    "Shabnam",
    "Manju",
    "Suman",
    "Rita",
    "Asha",
    "Babita",
    "Sarita",
    "Komal",
    "Nisha",
    "Gurpreet",
)
SURNAMES = (
    "Sharma",
    "Verma",
    "Yadav",
    "Kumar",
    "Singh",
    "Gupta",
    "Chauhan",
    "Rawat",
    "Negi",
    "Ansari",
    "Khan",
    "Jain",
    "Bansal",
    "Saini",
    "Tiwari",
    "Mishra",
    "Pandey",
    "Bhatia",
    "Malik",
    "Dahiya",
)
LOCALITIES = (
    "Sarojini Nagar",
    "Govindpuri",
    "Sangam Vihar",
    "Kotla Mubarakpur",
    "Munirka",
    "Madangir",
    "Badarpur",
    "Okhla",
    "Trilokpuri",
    "Seelampur",
    "Ghaziabad",
    "Noida",
    "Gurugram",
    "Faridabad",
    "Sonipat",
    "Meerut",
    "Aligarh",
    "Muzaffarpur",
    "Patna",
    "Bareilly",
)


def _filler_names():
    out = []
    for n in range(400):
        male = n % 2 == 0
        first = (FIRST_MALE if male else FIRST_FEMALE)[(n * 7) % 20]
        last = SURNAMES[(n * 11 + n // 20) % 20]
        out.append(
            (f"{first} {last}", "male" if male else "female", LOCALITIES[(n * 3) % 20])
        )
    return out


FILLER_NAMES = _filler_names()

C = (
    ("385093006", "Community acquired pneumonia", 54),
    ("38362002", "Dengue", 31),
    ("42343007", "Congestive heart failure", 68),
    ("420422005", "Diabetic ketoacidosis", 41),
    ("154283005", "Pulmonary tuberculosis", 36),
    ("36689008", "Acute pyelonephritis", 47),
    ("449711005", "Cellulitis of lower leg", 52),
    ("87522002", "Iron deficiency anemia", 29),
)
FILLER_CASES = {
    "default": C,
    "Medicine": C,
    "Surgical Disciplines": (
        ("17329003", "Ureteric colic", 44),
        ("449711005", "Cellulitis of lower leg", 38),
        ("85189001", "Acute appendicitis", 26),
        ("235919008", "Cholelithiasis", 49),
    ),
    "Orthopaedics": (
        ("5913000", "Fracture of neck of femur", 74),
        ("284549007", "Laceration of hand", 32),
    ),
    "Cardiology": (
        ("401314000", "Non-ST elevation myocardial infarction", 61),
        ("49436004", "Atrial fibrillation", 66),
        ("42343007", "Congestive heart failure", 70),
    ),
    "Neurology": (("422504002", "Ischemic stroke", 67),),
    "Neurosurgery": (("82271004", "Injury of head", 38),),
    "Emergency Medicine": C,
    "Obstetrics & Gynaecology": (
        ("72892002", "Normal pregnancy", 26),
        ("398254007", "Pre-eclampsia", 27),
    ),
    "Division of Neonatology": (
        ("46775006", "Respiratory distress syndrome in the newborn", 0),
        ("387712008", "Neonatal jaundice", 0),
    ),
    "Pediatrics": (("5505005", "Acute bronchiolitis", 2), ("38362002", "Dengue", 9)),
    "Medical Oncology": (
        ("254837009", "Malignant neoplasm of breast", 49),
        ("92818009", "Chronic myeloid leukaemia", 42),
    ),
    "Nephrology": (("433146000", "Chronic kidney disease stage 5", 52),),
    "Geriatric Medicine": (
        ("42343007", "Congestive heart failure", 78),
        ("385093006", "Community acquired pneumonia", 81),
    ),
    "Anaesthesiology, Pain Medicine & Critical Care": (
        ("76571007", "Septic shock", 59),
        ("67782005", "Acute respiratory distress syndrome", 51),
    ),
    "Gastroenterology & Human Nutrition": (
        ("197456007", "Acute pancreatitis", 46),
        ("19943007", "Cirrhosis of liver", 52),
        ("37372002", "Upper gastrointestinal bleeding", 58),
        ("40468003", "Viral hepatitis, type A", 24),
    ),
    "Haematology": (
        ("91861009", "Acute myeloid leukemia", 34),
        ("306058006", "Aplastic anemia", 22),
        ("65959000", "Beta thalassemia", 12),
    ),
    "Endocrinology, Metabolism & Diabetes": (
        ("420422005", "Diabetic ketoacidosis", 23),
        ("90739004", "Thyrotoxicosis", 38),
        ("371087003", "Diabetic foot ulcer", 61),
    ),
    "Psychiatry": (
        ("58214004", "Schizophrenia", 29),
        ("13746004", "Bipolar disorder", 34),
        ("370143000", "Major depressive disorder", 41),
        ("191480000", "Alcohol withdrawal", 45),
    ),
    "Urology": (
        ("17329003", "Ureteric colic", 39),
        ("266569009", "Benign prostatic hyperplasia", 68),
        ("95570007", "Kidney stone", 44),
    ),
    "Dermatology & Venereology": (
        ("49420001", "Pemphigus vulgaris", 52),
        ("73442001", "Stevens-Johnson syndrome", 31),
        ("9014002", "Psoriasis", 46),
    ),
    "Otorhinolaryngology": (
        ("15033003", "Peritonsillar abscess", 24),
        ("21186006", "Chronic otitis media", 19),
    ),
    "Cardiac Anaesthesia & Critical Care": (
        ("53741008", "Coronary arteriosclerosis", 58),
        ("86466006", "Rheumatic mitral stenosis", 32),
        ("60573004", "Aortic valve stenosis", 64),
    ),
    "Neuroanaesthesiology & Neurocritical Care": (
        ("21454007", "Subarachnoid hemorrhage", 49),
        ("274100004", "Cerebral hemorrhage", 57),
        ("82271004", "Injury of head", 33),
    ),
    "Ophthalmology": (
        ("193570009", "Cataract", 66),
        ("42059000", "Retinal detachment", 47),
        ("23986001", "Glaucoma", 59),
        ("91514001", "Corneal ulcer", 38),
    ),
    "Surgical Oncology": (
        ("363402007", "Malignant tumor of esophagus", 58),
        ("363406005", "Malignant tumor of colon", 55),
        ("363353009", "Malignant tumor of gallbladder", 52),
        ("254837009", "Malignant neoplasm of breast", 47),
    ),
    "Onco-Anaesthesia & Palliative Medicine": (
        ("409089005", "Febrile neutropenia", 44),
        ("76571007", "Septic shock", 57),
    ),
    "Paediatric Surgery": (
        ("85189001", "Acute appendicitis", 9),
        ("49723003", "Intussusception of intestine", 1),
        ("416010008", "Hypospadias", 3),
        ("396232000", "Inguinal hernia", 4),
    ),
    # JPN Apex Trauma Centre
    "Trauma Surgery & Critical Care": (
        ("262519004", "Multiple injuries", 27),
        ("23589004", "Injury of spleen", 31),
        ("39400004", "Injury of liver", 36),
        ("42458003", "Traumatic hemothorax", 42),
        ("90070003", "Traumatic pneumothorax", 25),
    ),
    "Neurosurgery (Trauma)": (
        ("82271004", "Injury of head", 29),
        ("262949005", "Traumatic intracranial extradural haematoma", 34),
        ("35486000", "Subdural hemorrhage", 63),
        ("90584004", "Spinal cord injury", 38),
    ),
    "Orthopaedics (Trauma)": (
        ("71620000", "Fracture of femur", 31),
        ("31978002", "Fracture of tibia", 26),
        ("77493009", "Fracture of pelvis", 44),
        ("5913000", "Fracture of neck of femur", 72),
        ("12676007", "Fracture of radius", 35),
    ),
    "Burns & Plastic Surgery": (
        ("10132008", "Burns of multiple sites", 28),
        ("405571006", "Electrical burn", 32),
        ("423858006", "Scald of skin", 6),
        ("125666000", "Burn", 41),
    ),
    # National Cancer Institute, Jhajjar
    "Medical Oncology (NCI)": (
        ("254837009", "Malignant neoplasm of breast", 51),
        ("363358000", "Malignant tumor of lung", 62),
        ("118601006", "Non-Hodgkin's lymphoma", 47),
        ("92818009", "Chronic myeloid leukaemia", 39),
    ),
    "Surgical Oncology (NCI)": (
        ("363386008", "Malignant tumor of buccal mucosa", 49),
        ("363349007", "Malignant tumor of stomach", 58),
        ("363406005", "Malignant tumor of colon", 54),
        ("363354003", "Malignant tumour of cervix", 48),
    ),
    "Onco-Anaesthesia & Palliative Medicine (NCI)": (
        ("409089005", "Febrile neutropenia", 46),
        ("63363004", "Superior vena cava syndrome", 61),
        ("363358000", "Malignant tumor of lung", 66),
    ),
    "Emergency Medicine (NCI)": (
        ("409089005", "Febrile neutropenia", 53),
        ("277605001", "Tumor lysis syndrome", 41),
        ("63363004", "Superior vena cava syndrome", 58),
    ),
}


# Ballabgarh's wards share AIIMS' obstetric and neonatal case mix.
FILLER_CASES["Obstetrics (Ballabgarh)"] = FILLER_CASES["Obstetrics & Gynaecology"]
FILLER_CASES["Paediatrics & Neonatal Unit (Ballabgarh)"] = FILLER_CASES[
    "Division of Neonatology"
]

# Triage areas take cases that match their colour rather than their department's.
AREA_CASES = {
    "Red Zone": (
        ("76571007", "Septic shock", 63),
        ("420422005", "Diabetic ketoacidosis", 34),
        ("401314000", "Non-ST elevation myocardial infarction", 58),
        ("422504002", "Ischemic stroke", 71),
    ),
    "Yellow Zone": (
        ("38362002", "Dengue", 27),
        ("385093006", "Community acquired pneumonia", 61),
        ("36689008", "Acute pyelonephritis", 39),
        ("281239006", "Acute asthma", 33),
        ("42343007", "Congestive heart failure", 66),
    ),
    "Green Zone": (
        ("284549007", "Laceration of hand", 28),
        ("25374005", "Gastroenteritis", 24),
        ("44465007", "Sprain of ankle", 31),
        ("449711005", "Cellulitis of lower leg", 45),
    ),
    "Trauma Resuscitation Bay": (
        ("262519004", "Multiple injuries", 24),
        ("82271004", "Injury of head", 31),
        ("42458003", "Traumatic hemothorax", 38),
    ),
    "Trauma Yellow Area": (
        ("71620000", "Fracture of femur", 29),
        ("33737001", "Fracture of rib", 46),
        ("12676007", "Fracture of radius", 34),
        ("77493009", "Fracture of pelvis", 52),
    ),
    "Green ED": (
        ("284549007", "Laceration of hand", 26),
        ("44465007", "Sprain of ankle", 22),
        ("274164006", "Minor head injury", 19),
    ),
}


def load(api):
    now = timezone.localtime().replace(second=0, microsecond=0)
    if Facility.objects.filter(name=sites.SITES[0].name).exists():
        raise CommandError(
            "The AIIMS demo is already loaded. Use a fresh database to load it again."
        )
    if Patient.objects.exists():
        raise CommandError(
            "This database already has patients. Load the AIIMS demo into a fresh database."
        )
    seed = AiimsSeed(api, now)
    seed.geography()
    seed.facilities_and_departments()
    seed.location_tree()
    seed.staff()
    seed.identifiers()
    seed.encounter_tags()
    seed.questionnaire_forms()
    organizations = [org.id for org in seed.role_orgs.values()]
    log(f"{plugin_forms.create(seed.api, organizations)} plugin forms created")
    seed.clinical_workspaces()
    seed.pharmacy()
    # After the stocked formulary, so its names are skipped rather than duplicated.
    made = medicines.load(seed.api, seed.facilities["main"].id)
    log(f"{made} AIIMS rate-contract formulary products")
    seed.services_and_tests()
    seed.clinics()
    seed.detailed_patients()
    seed.flush_observations()
    seed.fill_wards()
    seed.flush_observations()
    # Forms read the charted vitals, so they come after the observations exist.
    log(f"{form_responses.fill(now)} filled-in forms on the detailed charts")
    log(
        f"AIIMS demo loaded for {now:%A %d %B %Y}. Sign in as aiims-casualty, "
        f"aiims-medicine or any persona in care/fixtures/aiims/people.py with "
        f"password {people.DEMO_PASSWORD}."
    )


if __name__ == "__main__":
    with care_fixture_context() as base:
        load(base)

"""Clinical workspaces: department-specific encounter screens.

A workspace is a CARE encounter layout (template schema_version 2): custom tabs
made of widget columns (spans add up to 12 or less), plus standard system tabs.
Widget types and their config follow care_fe
src/types/workspace/widgetConfigSchemas.ts; charts either pick chart
ids from care_fe public/config/plots.json (vital signs only) or define
their own charts inline. ``questionnaire_slug`` points at a form in
``forms.py``; the seed adds the questionnaire id.

Each workspace is facility-scoped and shared with the listed departments;
demo personas get it as their default (``people.py``).
"""

from typing import NamedTuple


class Workspace(NamedTuple):
    key: str
    name: str
    description: str
    facility: str
    departments: tuple[str, ...]
    template: dict


def w(kind, title=None, **config):
    widget = {"type": kind}
    if title:
        widget["title"] = title
    if config:
        widget["config"] = config
    return widget


def col(span, *widgets):
    return {"span": span, "widgets": list(widgets)}


def tab(key, title, icon, *columns):
    return {
        "key": key,
        "kind": "custom",
        "title": title,
        "icon": icon,
        "columns": list(columns),
    }


def system(*keys):
    return [{"key": key, "kind": "system"} for key in keys]


def form(slug, title):
    return w("questionnaire_responses", title, questionnaire_slug=slug, limit=5)


LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"


def chart(title, *groups, height=260):
    """Charts from the shipped vital-sign set, by chart id."""
    config = {"plot": "primary-parameters", "height": height}
    if groups:
        config["groups"] = list(groups)
    return w("observation_chart", title, **config)


def charts(title, *definitions, height=240, columns=None):
    """Charts the widget defines itself, so they do not depend on plots.json."""
    config = {"charts": list(definitions), "height": height}
    if columns:
        config["columns"] = columns
    return w("observation_chart", title, **config)


def unit(code, display):
    return {"system": UCUM, "code": code, "display": display}


def series(label, *codes, role=None):
    data = {
        "label": label,
        "codes": [{"system": LOINC, "code": c, "display": label} for c in codes],
    }
    if role:
        data["role"] = role
    return data


def plot(key, title, units, *measurements, kind="line", low=None, high=None, **extra):
    data = {"id": key, "title": title, "type": kind, "unit": units}
    if low is not None or high is not None:
        data["yAxis"] = {
            k: v for k, v in (("min", low), ("max", high)) if v is not None
        }
    data["series"] = list(measurements)
    return {**data, **extra}


MMHG = unit("mm[Hg]", "mmHg")
BLOOD_PRESSURE = plot(
    "blood-pressure",
    "Blood pressure",
    MMHG,
    series("Systolic", "8480-6", role="high"),
    series("Diastolic", "8462-4", role="low"),
    kind="range",
    low=40,
    high=200,
)
PULSE = plot(
    "pulse", "Pulse", unit("/min", "bpm"), series("Pulse", "8867-4"), low=40, high=180
)
RESP = plot(
    "respiratory-rate",
    "Respiratory rate",
    unit("/min", "breaths/min"),
    series("Respiratory rate", "9279-1"),
    low=0,
    high=70,
)
SPO2 = plot(
    "spo2",
    "SpO2",
    unit("%", "%"),
    series("SpO2", "59408-5", "2708-6"),
    low=80,
    high=100,
)
TEMPERATURE = plot(
    "temperature",
    "Temperature",
    unit("Cel", "°C"),
    series("Temperature", "8310-5"),
    low=35,
    high=40,
    precision=1,
)
WEIGHT = plot(
    "body-weight",
    "Body weight",
    unit("kg", "kg"),
    series("Body weight", "29463-7", "3141-9"),
    precision=2,
)
ABG = (
    plot(
        "ph",
        "pH",
        unit("[pH]", "pH"),
        series("pH", "2744-1", "11558-4"),
        low=7.0,
        high=7.7,
        precision=2,
    ),
    plot("pco2", "PaCO2", MMHG, series("PaCO2", "2019-8"), low=20, high=80),
    plot("po2", "PaO2", MMHG, series("PaO2", "2703-7"), low=40, high=200),
    plot(
        "hco3",
        "HCO3",
        unit("mmol/L", "mmol/L"),
        series("HCO3", "1960-4"),
        low=10,
        high=35,
    ),
    plot(
        "lactate",
        "Lactate",
        unit("mmol/L", "mmol/L"),
        series("Lactate", "2518-9", "32693-4", "2524-7"),
        low=0,
        high=6,
        precision=1,
    ),
)
CMH2O = unit("cm[H2O]", "cmH2O")
VENTILATOR = (
    plot(
        "fio2",
        "FiO2",
        unit("%", "%"),
        series("FiO2", "3150-0", "19996-8"),
        low=21,
        high=100,
    ),
    plot("peep", "PEEP", CMH2O, series("PEEP", "76248-4"), low=0, high=20),
    plot(
        "pip",
        "Peak pressure",
        CMH2O,
        series("Peak pressure", "76531-3", "60951-1"),
        low=0,
        high=40,
    ),
    plot(
        "tidal-volume",
        "Tidal volume",
        unit("mL", "mL"),
        series("Tidal volume", "76222-9"),
        low=200,
        high=700,
    ),
)
IV, ORAL, ENTERAL = (
    series("IV fluids", "8975-5", "8974-8", role="intake"),
    series("Oral", "9000-1", "8999-5", role="intake"),
    series("Enteral feeds", "8953-2", "8952-4", role="intake"),
)
URINE, DRAIN, GASTRIC = (
    series("Urine", "9187-6", role="output"),
    series("Wound drain", "9203-1", role="output"),
    series("Gastric tube", "9149-6", role="output"),
)


def balance(key, title, *measurements, hours=24):
    return plot(
        key, title, unit("mL", "mL"), *measurements, kind="balance", bucketHours=hours
    )


def template(*pages, history=None):
    data = {"schema_version": 2, "pages": [*pages]}
    if history:
        data["history_pages"] = history
    return data


ED_CODES = [
    {"system": "http://loinc.org", "code": code, "display": display}
    for code, display in (
        ("8867-4", "Pulse"),
        ("8480-6", "Systolic BP"),
        ("8462-4", "Diastolic BP"),
        ("9279-1", "Respiratory rate"),
        ("59408-5", "SpO2"),
        ("2339-0", "GRBS"),
    )
]

WORKSPACES = (
    Workspace(
        "emergency-triage",
        "Casualty: triage and resuscitation",
        "AIIMS Triage Protocol colour, zone and bay, first vitals and stat orders for the Main Casualty.",
        "main",
        ("Emergency Medicine",),
        template(
            tab(
                "triage",
                "Triage",
                "activity",
                col(
                    8,
                    w("vitals", "Vitals", codes=ED_CODES),
                    form("aiims-triage", "Triage"),
                    w("diagnosis"),
                    w("outstanding_orders", "Stat orders", include_on_hold=True),
                ),
                col(
                    4,
                    w("quick_actions"),
                    w("encounter_tags", "Triage colour"),
                    w("locations", "Zone and bay"),
                    w("care_team"),
                    w("encounter_actions"),
                ),
            ),
            *system(
                "medicines",
                "service_requests",
                "diagnostic_reports",
                "notes",
                "consents",
                "files",
            ),
        ),
    ),
    Workspace(
        "opd-consultation",
        "OPD consultation",
        "High-volume outpatient visit: case record, vitals, prescription and orders on one screen, with past visits alongside.",
        "main",
        (
            "Medicine",
            "Surgical Disciplines",
            "Endocrinology, Metabolism & Diabetes",
            "Dermatology & Venereology",
            "Psychiatry",
            "Otorhinolaryngology",
            "Orthopaedics",
            "Rheumatology",
        ),
        template(
            tab(
                "visit",
                "Consultation",
                "heart-pulse",
                col(
                    8,
                    w("favorite_forms"),
                    form("aiims-opd-case-record", "Case record"),
                    w("vitals"),
                    w("diagnosis"),
                    w("symptoms"),
                ),
                col(
                    4,
                    w("current_medications", sources="both"),
                    w("allergies"),
                    w(
                        "recent_encounters",
                        "Previous visits",
                        encounter_class="amb",
                        exclude_current=True,
                        limit=5,
                    ),
                    w("referrals", limit=5),
                ),
            ),
            *system(
                "medicines", "service_requests", "diagnostic_reports", "notes", "files"
            ),
        ),
    ),
    Workspace(
        "ward-round",
        "Ward round (unit rounds)",
        "Daily unit round on the general wards: trends, active problems, pending orders and the SOAP note.",
        "main",
        (
            "Medicine",
            "Surgical Disciplines",
            "Geriatric Medicine",
            "Nephrology",
            "Gastroenterology & Human Nutrition",
            "Neurology",
            "Neurosurgery",
        ),
        template(
            tab(
                "rounds",
                "Round",
                "stethoscope",
                col(
                    8,
                    chart(
                        "Vitals trend",
                        "blood-pressure",
                        "pulse",
                        "temperature",
                        "spo2",
                    ),
                    w("diagnosis"),
                    form("aiims-ward-round", "Progress notes"),
                    w("outstanding_orders", "Pending orders"),
                ),
                col(
                    4,
                    w("quick_actions"),
                    w("draft_forms"),
                    w("current_medications", sources="prescriptions"),
                    w("hospitalization"),
                    w("locations"),
                    w("care_team"),
                ),
            ),
            *system(
                "medicines",
                "service_requests",
                "diagnostic_reports",
                "plots",
                "notes",
                "consents",
                "files",
            ),
        ),
    ),
    Workspace(
        "icu-flowsheet",
        "ICU flowsheet",
        "Hourly vitals, ABG, ventilator and fluid balance charts with the FAST HUGS BID review for medical, surgical and neuro ICUs.",
        "main",
        (
            "Anaesthesiology, Pain Medicine & Critical Care",
            "Pulmonary, Critical Care & Sleep Medicine",
            "Neuroanaesthesiology & Neurocritical Care",
            "Cardiac Anaesthesia & Critical Care",
        ),
        template(
            tab(
                "flowsheet",
                "Flowsheet",
                "activity",
                col(
                    8,
                    chart("Haemodynamics"),
                    charts("Ventilator", *VENTILATOR, columns=2),
                    charts("ABG", *ABG, columns=2),
                    charts(
                        "Intake and output",
                        balance(
                            "icu-balance",
                            "Fluid balance by shift",
                            IV,
                            ENTERAL,
                            URINE,
                            DRAIN,
                            GASTRIC,
                            hours=8,
                        ),
                    ),
                ),
                col(
                    4,
                    w("quick_actions"),
                    w("detected_issues"),
                    w("outstanding_orders"),
                    w("current_medications", sources="prescriptions"),
                    w("care_team"),
                ),
            ),
            tab(
                "review",
                "Daily review",
                "clipboard-list",
                col(
                    8,
                    form("aiims-icu-daily", "FAST HUGS BID"),
                    w("diagnosis"),
                    w("procedures"),
                ),
                col(4, w("draft_forms"), w("locations"), w("encounter_actions")),
            ),
            *system(
                "medicines",
                "service_requests",
                "diagnostic_reports",
                "devices",
                "plots",
                "notes",
                "consents",
            ),
        ),
    ),
    Workspace(
        "ccu-cardiology",
        "CCU and cardiology",
        "Chest pain to cath lab: troponin and ECG results, antiplatelets, procedures and consent at the Cardio-Neuro Centre.",
        "main",
        ("Cardiology", "Cardiothoracic & Vascular Surgery"),
        template(
            tab(
                "cardiac",
                "Cardiac",
                "heart-pulse",
                col(
                    8,
                    w("vitals"),
                    w("diagnosis"),
                    w("procedures", "Cath lab procedures"),
                    w("service_requests", "Investigations"),
                    chart("Trend", "blood-pressure", "pulse"),
                ),
                col(
                    4,
                    w("current_medications", sources="both"),
                    w("allergies"),
                    w("recent_encounters", "Previous admissions", limit=5),
                    w("referrals"),
                    w("care_team"),
                ),
            ),
            *system(
                "diagnostic_reports", "medicines", "consents", "plots", "notes", "files"
            ),
        ),
    ),
    Workspace(
        "oncology-daycare",
        "Oncology day care",
        "Chemotherapy cycle check, counts, regimen orders and billing for IRCH and NCI day care.",
        "main",
        ("Medical Oncology", "Radiation Oncology", "Surgical Oncology", "Haematology"),
        template(
            tab(
                "cycle",
                "Cycle",
                "clipboard-list",
                col(
                    8,
                    form("aiims-chemo-cycle", "Chemotherapy cycles"),
                    w("vitals"),
                    w(
                        "outstanding_orders",
                        "Pre-chemo labs",
                        category="laboratory",
                        include_completed=True,
                    ),
                    w("diagnosis"),
                ),
                col(
                    4,
                    w("current_medications", sources="prescriptions"),
                    w("recent_encounters", "Previous cycles", limit=6),
                    w("account", "Billing"),
                    w("care_team"),
                ),
            ),
            *system("medicines", "diagnostic_reports", "consents", "notes", "files"),
        ),
    ),
    Workspace(
        "labour-room",
        "Labour room and antenatal",
        "Antenatal record, maternal vitals, fetal heart rate and delivery for the Mother & Child Block.",
        "main",
        ("Obstetrics & Gynaecology",),
        template(
            tab(
                "labour",
                "Labour",
                "heart-pulse",
                col(
                    8,
                    form("aiims-antenatal-visit", "Antenatal record"),
                    w("vitals"),
                    w("diagnosis"),
                    w("procedures", "Delivery"),
                ),
                col(
                    4,
                    w("quick_actions"),
                    w("locations"),
                    w("care_team"),
                    w("outstanding_orders"),
                ),
            ),
            *system(
                "medicines",
                "service_requests",
                "diagnostic_reports",
                "plots",
                "consents",
                "notes",
            ),
        ),
    ),
    Workspace(
        "nicu-paediatrics",
        "NICU and paediatrics",
        "Weight-based dosing, growth and feeds for the NICU, PICU and paediatric wards.",
        "main",
        ("Pediatrics", "Division of Neonatology", "Paediatric Surgery"),
        template(
            tab(
                "baby",
                "Baby",
                "heart-pulse",
                col(
                    8,
                    charts(
                        "Vitals and weight",
                        WEIGHT,
                        PULSE,
                        RESP,
                        SPO2,
                        TEMPERATURE,
                        columns=2,
                    ),
                    charts(
                        "Feeds and output",
                        balance("feeds", "Feeds and urine", ENTERAL, IV, URINE),
                    ),
                    w("diagnosis"),
                ),
                col(
                    4,
                    w("quick_actions"),
                    w("current_medications", sources="prescriptions"),
                    w("outstanding_orders"),
                    w("care_team"),
                ),
            ),
            *system(
                "medicines",
                "immunizations",
                "service_requests",
                "diagnostic_reports",
                "notes",
            ),
        ),
    ),
    Workspace(
        "eye-opd",
        "Eye OPD (R.P. Centre)",
        "Refraction, visual acuity, IOP and surgical listing for the R.P. Centre clinics and Eye Casualty.",
        "main",
        ("Ophthalmology", "Eye Casualty"),
        template(
            tab(
                "eye",
                "Eye exam",
                "layout-dashboard",
                col(
                    8,
                    form("aiims-eye-exam", "Eye examination"),
                    w("diagnosis"),
                    w("procedures"),
                ),
                col(
                    4,
                    w("favorite_forms"),
                    w("current_medications"),
                    w("recent_encounters", "Previous visits", limit=5),
                    w("service_requests"),
                ),
            ),
            *system("medicines", "diagnostic_reports", "consents", "notes", "files"),
        ),
    ),
    Workspace(
        "trauma-resus",
        "Trauma resuscitation (JPNATC)",
        "Primary survey, GCS, eFAST, imaging and disposition for the trauma resuscitation bay.",
        "trauma",
        (
            "Emergency Medicine (Trauma)",
            "Trauma Surgery & Critical Care",
            "Neurosurgery (Trauma)",
            "Orthopaedics (Trauma)",
            "Burns & Plastic Surgery",
        ),
        template(
            tab(
                "survey",
                "Primary survey",
                "activity",
                col(
                    8,
                    form("aiims-trauma-primary-survey", "Primary survey"),
                    w("vitals", "Vitals", codes=ED_CODES),
                    w("diagnosis", "Injuries"),
                    w("service_requests", "Imaging and labs"),
                ),
                col(
                    4,
                    w("quick_actions"),
                    w("encounter_tags", "Triage colour and MLC"),
                    w("locations"),
                    w("care_team"),
                    w("encounter_actions"),
                ),
            ),
            *system("medicines", "diagnostic_reports", "consents", "notes", "files"),
        ),
    ),
    Workspace(
        "dialysis",
        "Haemodialysis unit",
        "Session-by-session dialysis chart, fluid removal and renal medicines for the AB-4 unit.",
        "main",
        ("Nephrology",),
        template(
            tab(
                "session",
                "Session",
                "activity",
                col(
                    8,
                    charts("Session", BLOOD_PRESSURE, PULSE, WEIGHT),
                    w("vitals"),
                    w("outstanding_orders", category="laboratory"),
                ),
                col(
                    4,
                    w("current_medications"),
                    w("recent_encounters", "Previous sessions", limit=8),
                    w("account", "Billing"),
                ),
            ),
            *system("medicines", "diagnostic_reports", "plots", "notes"),
        ),
    ),
    Workspace(
        "nursing-station",
        "Nursing station",
        "Nursing officer view: vitals due, medicine administration, intake and output, lines and handover.",
        "main",
        ("Nursing Services", "Medicine", "Surgical Disciplines"),
        template(
            tab(
                "nursing",
                "Shift",
                "clipboard-list",
                col(
                    8,
                    w("vitals"),
                    charts(
                        "Intake and output",
                        balance(
                            "ward-balance", "Fluid balance", IV, ORAL, URINE, DRAIN
                        ),
                    ),
                    form("aiims-nursing-admission", "Nursing assessment"),
                    w("outstanding_orders"),
                ),
                col(
                    4,
                    w("quick_actions"),
                    w("current_medications", sources="prescriptions"),
                    w("locations"),
                    w("care_team"),
                    w("encounter_tags"),
                ),
            ),
            *system("medicines", "devices", "notes", "plots"),
        ),
    ),
)

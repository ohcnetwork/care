"""Clinical workspaces: department-specific encounter screens.

A workspace is a CARE encounter layout (template schema_version 2): custom tabs
made of widget columns (spans add up to 12 or less), plus standard system tabs.
Widget types and their config follow care_fe
src/types/workspace/widgetConfigSchemas.ts; chart ``plot`` ids come from
care_fe public/config/plots.json. ``questionnaire_slug`` points at a form in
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


def chart(plot, title, *groups, height=260):
    config = {"plot": plot, "height": height}
    if groups:
        config["groups"] = list(groups)
    return w("observation_chart", title, **config)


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
                        "primary-parameters",
                        "Vitals trend",
                        "Blood Pressure",
                        "Pulse",
                        "Temperature",
                        "SpO2",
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
                    chart("primary-parameters", "Haemodynamics"),
                    chart("ventilation", "Ventilator"),
                    chart("abg-analysis", "ABG"),
                    chart("nutrition", "Intake and output"),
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
                    chart("primary-parameters", "Trend", "Blood Pressure", "Pulse"),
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
                    chart(
                        "primary-parameters",
                        "Vitals and weight",
                        "Body weight",
                        "Pulse",
                        "Respiratory Rate",
                        "SpO2",
                        "Temperature",
                    ),
                    chart("nutrition", "Feeds and output"),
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
                    chart("dialysis", "Dialysis"),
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
        ("Nursing Services",),
        template(
            tab(
                "nursing",
                "Shift",
                "clipboard-list",
                col(
                    8,
                    w("vitals"),
                    chart("nutrition", "Intake and output"),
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

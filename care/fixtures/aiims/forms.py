"""Clinical forms (questionnaires) that the demo workspaces surface.

Numeric vitals use the LOINC codes in CARE's chart configuration
(public/config/plots.json in care_fe), so values recorded through these forms
appear on the observation charts. Forms are facility-scoped to the department
that owns them unless ``scope`` says ``instance``.
"""

from typing import NamedTuple


class Q(NamedTuple):
    text: str
    type: str  # string | text | integer | decimal | boolean | choice | date | dateTime | quantity | group | structured
    options: tuple = ()
    code: str = ""  # LOINC for observations
    unit: str = ""
    required: bool = False
    structured: str = ""  # symptom | diagnosis | medication_request | service_request | procedure | allergy_intolerance


class Form(NamedTuple):
    slug: str
    title: str
    owner: str
    description: str
    questions: tuple
    scope: str = "facility"


def vital(text, code, unit, required=False):
    return Q(text, "decimal", code=code, unit=unit, required=required)


HR = vital("Pulse", "8867-4", "/min", required=True)
RR = vital("Respiratory rate", "9279-1", "/min", required=True)
SPO2 = vital("SpO2", "59408-5", "%", required=True)
SBP = vital("Systolic BP", "8480-6", "mm[Hg]", required=True)
DBP = vital("Diastolic BP", "8462-4", "mm[Hg]", required=True)
TEMP = vital("Temperature", "8310-5", "Cel")
GRBS = vital("GRBS", "2339-0", "mg/dL")
WEIGHT = vital("Weight", "29463-7", "kg")
HEIGHT = vital("Height", "3137-7", "cm")
FIO2 = vital("FiO2", "3150-0", "%")
VITALS = (HR, SBP, DBP, RR, SPO2, TEMP)
GCS = Q(
    "Glasgow Coma Scale",
    "group",
    (
        Q("Eye opening (E)", "choice", ("4", "3", "2", "1"), "9267-6"),
        Q("Verbal response (V)", "choice", ("5", "4", "3", "2", "1", "T"), "9270-0"),
        Q("Motor response (M)", "choice", ("6", "5", "4", "3", "2", "1"), "9268-4"),
    ),
)

FORMS = (
    Form(
        "aiims-triage",
        "AIIMS Triage Protocol",
        "Emergency Medicine",
        "Triage at the casualty desk into red, yellow or green zones under the AIIMS Triage Protocol.",
        (
            Q(
                "Arrival mode",
                "choice",
                (
                    "Walk-in",
                    "Ambulance (CATS/108)",
                    "Referred from another hospital",
                    "Police case",
                ),
            ),
            Q("Chief complaint", "string", required=True),
            *VITALS,
            GRBS,
            GCS,
            Q(
                "Red criteria present",
                "choice",
                (
                    "Airway compromise",
                    "Respiratory distress / SpO2 < 90%",
                    "Shock (SBP < 90)",
                    "GCS ≤ 8 or active seizure",
                    "Chest pain with ECG changes",
                    "Acute stroke within the thrombolysis window",
                    "Major trauma / burns > 20%",
                    "None",
                ),
                required=True,
            ),
            Q("Triage category", "choice", ("Red", "Yellow", "Green"), required=True),
            Q("Zone allocated", "choice", ("Red Zone", "Yellow Zone", "Green Zone")),
            Q("Medico-legal case", "boolean"),
        ),
    ),
    Form(
        "aiims-opd-case-record",
        "OPD Case Record",
        "Medicine",
        "New or follow-up consultation in the general and specialty OPDs.",
        (
            Q(
                "Visit type",
                "choice",
                ("New", "Follow-up", "Referred from specialty OPD"),
            ),
            Q("Presenting complaints", "structured", structured="symptom"),
            Q("History of present illness", "text"),
            Q(
                "Past history",
                "choice",
                (
                    "Diabetes",
                    "Hypertension",
                    "Tuberculosis",
                    "CAD",
                    "CKD",
                    "Asthma/COPD",
                    "Thyroid disease",
                    "None",
                ),
            ),
            WEIGHT,
            HEIGHT,
            HR,
            SBP,
            DBP,
            SPO2,
            Q("General and systemic examination", "text"),
            Q(
                "Provisional diagnosis",
                "structured",
                structured="diagnosis",
                required=True,
            ),
            Q("Investigations advised", "structured", structured="service_request"),
            Q("Prescription", "structured", structured="medication_request"),
            Q("Advice and follow-up", "text"),
            Q("Next visit", "date"),
        ),
        scope="instance",
    ),
    Form(
        "aiims-ward-round",
        "Ward Round Progress Note (SOAP)",
        "Medicine",
        "Daily unit round note by the resident, countersigned by the consultant.",
        (
            Q("Subjective", "text"),
            *VITALS,
            Q("Intake (mL, last 24 h)", "integer"),
            Q("Output (mL, last 24 h)", "integer"),
            Q("Examination", "text"),
            Q("Assessment", "structured", structured="diagnosis"),
            Q("Plan", "text", required=True),
            Q("Orders", "structured", structured="service_request"),
            Q("Consultant reviewed", "boolean"),
        ),
        scope="instance",
    ),
    Form(
        "aiims-icu-daily",
        "ICU Daily Review (FAST HUGS BID)",
        "Anaesthesiology, Pain Medicine & Critical Care",
        "Daily ICU checklist used on the MICU, SICU, CTVS and neuro ICU rounds.",
        (
            *VITALS,
            FIO2,
            Q(
                "Ventilation mode",
                "choice",
                ("Room air", "NIV", "SIMV", "PC-AC", "VC-AC", "PSV", "T-piece"),
            ),
            Q("PEEP", "decimal", unit="cm[H2O]"),
            GCS,
            Q("RASS", "choice", ("+2", "+1", "0", "-1", "-2", "-3", "-4", "-5")),
            Q("Feeding", "choice", ("NPO", "Ryles tube feeds", "Oral", "TPN")),
            Q("Analgesia adequate", "boolean"),
            Q("Sedation hold done", "boolean"),
            Q("DVT prophylaxis", "boolean"),
            Q("Head of bed ≥ 30°", "boolean"),
            Q("Ulcer prophylaxis", "boolean"),
            Q("Glucose control (GRBS 140-180)", "boolean"),
            Q("Bowel care", "boolean"),
            Q("Indwelling catheters reviewed", "boolean"),
            Q("De-escalation of antibiotics considered", "boolean"),
            Q("Plan for the day", "text", required=True),
        ),
    ),
    Form(
        "aiims-trauma-primary-survey",
        "Trauma Primary Survey (ATLS)",
        "Emergency Medicine (Trauma)",
        "Primary survey and adjuncts at the JPNATC resuscitation bay.",
        (
            Q(
                "Mechanism of injury",
                "choice",
                (
                    "Road traffic injury",
                    "Fall from height",
                    "Assault",
                    "Railway injury",
                    "Burns",
                    "Other",
                ),
            ),
            Q(
                "Airway with C-spine protection",
                "choice",
                ("Patent", "Threatened", "Intubated"),
            ),
            Q("Breathing", "text"),
            Q("Circulation and haemorrhage control", "text"),
            GCS,
            Q(
                "Pupils",
                "choice",
                ("Equal and reactive", "Unequal", "Fixed and dilated"),
            ),
            Q("Exposure findings", "text"),
            *VITALS,
            Q(
                "eFAST",
                "choice",
                (
                    "Negative",
                    "Positive: abdomen",
                    "Positive: pericardium",
                    "Positive: pneumothorax",
                    "Not done",
                ),
            ),
            Q("Injuries", "structured", structured="diagnosis"),
            Q("Imaging and blood orders", "structured", structured="service_request"),
            Q(
                "Disposition",
                "choice",
                (
                    "Emergency OT",
                    "Polytrauma ICU",
                    "Neurotrauma ICU",
                    "Burns ICU",
                    "Ward",
                    "Green ED",
                ),
            ),
        ),
    ),
    Form(
        "aiims-antenatal-visit",
        "Antenatal Visit",
        "Obstetrics & Gynaecology",
        "Antenatal clinic and labour-room admission record.",
        (
            Q("Gravida / Para / Live / Abortion", "string", required=True),
            Q("LMP", "date"),
            Q("EDD", "date"),
            Q("Period of gestation (weeks)", "integer"),
            WEIGHT,
            SBP,
            DBP,
            Q("Fundal height", "decimal", code="11881-0", unit="cm"),
            Q("Fetal heart rate", "integer", code="55283-6", unit="/min"),
            Q(
                "Presentation",
                "choice",
                ("Cephalic", "Breech", "Transverse", "Not assessed"),
            ),
            Q("Haemoglobin", "decimal", unit="g/dL"),
            Q(
                "High-risk factors",
                "choice",
                ("Pre-eclampsia", "GDM", "Anaemia", "Previous LSCS", "Twins", "None"),
            ),
            Q("Plan", "text"),
        ),
    ),
    Form(
        "aiims-chemo-cycle",
        "Chemotherapy Cycle",
        "Medical Oncology",
        "Pre-chemotherapy check and cycle record in the IRCH and NCI day care.",
        (
            Q("Regimen", "string", required=True),
            Q("Cycle number", "integer", required=True),
            WEIGHT,
            HEIGHT,
            Q("Body surface area", "decimal", unit="m2"),
            Q("ECOG performance status", "choice", ("0", "1", "2", "3", "4")),
            Q(
                "Pre-chemo counts adequate (ANC ≥ 1500, platelets ≥ 100,000)",
                "boolean",
                required=True,
            ),
            Q("Toxicities since last cycle (CTCAE grade)", "text"),
            Q("Premedication given", "boolean"),
            Q("Chemotherapy orders", "structured", structured="medication_request"),
            Q("Next cycle due", "date"),
        ),
    ),
    Form(
        "aiims-eye-exam",
        "Ophthalmic Examination",
        "Ophthalmology",
        "Refraction and clinic examination at the Dr. R.P. Centre.",
        (
            Q(
                "Visual acuity, right eye (Snellen)",
                "choice",
                (
                    "6/6",
                    "6/9",
                    "6/12",
                    "6/18",
                    "6/24",
                    "6/36",
                    "6/60",
                    "CF",
                    "HM",
                    "PL+",
                    "PL-",
                ),
            ),
            Q(
                "Visual acuity, left eye (Snellen)",
                "choice",
                (
                    "6/6",
                    "6/9",
                    "6/12",
                    "6/18",
                    "6/24",
                    "6/36",
                    "6/60",
                    "CF",
                    "HM",
                    "PL+",
                    "PL-",
                ),
            ),
            Q("IOP, right eye", "decimal", unit="mm[Hg]"),
            Q("IOP, left eye", "decimal", unit="mm[Hg]"),
            Q("Anterior segment", "text"),
            Q("Fundus", "text"),
            Q("Diagnosis", "structured", structured="diagnosis"),
            Q(
                "Plan",
                "choice",
                (
                    "Glasses",
                    "Medical management",
                    "Listed for surgery",
                    "Laser",
                    "Review",
                ),
            ),
        ),
    ),
    Form(
        "aiims-pac",
        "Pre-Anaesthetic Check-up",
        "Anaesthesiology, Pain Medicine & Critical Care",
        "PAC clinic assessment before elective surgery.",
        (
            Q("Proposed surgery", "string", required=True),
            Q("ASA grade", "choice", ("I", "II", "III", "IV", "V", "E")),
            Q("Mallampati", "choice", ("I", "II", "III", "IV")),
            Q("Comorbidities", "text"),
            Q("Allergies", "structured", structured="allergy_intolerance"),
            Q(
                "Fit for anaesthesia",
                "choice",
                ("Fit", "Fit with high risk consent", "Not fit, optimise first"),
            ),
            Q("Instructions (NPO, medicines to continue or stop)", "text"),
        ),
    ),
    Form(
        "aiims-nursing-admission",
        "Nursing Admission Assessment",
        "Nursing Services",
        "Nursing officer assessment within an hour of admission.",
        (
            *VITALS,
            WEIGHT,
            Q(
                "Morse fall risk",
                "choice",
                ("Low (0-24)", "Moderate (25-44)", "High (≥ 45)"),
            ),
            Q(
                "Braden pressure-ulcer risk",
                "choice",
                (
                    "No risk (19-23)",
                    "Mild (15-18)",
                    "Moderate (13-14)",
                    "High (10-12)",
                    "Very high (≤ 9)",
                ),
            ),
            Q(
                "Lines and drains",
                "choice",
                (
                    "Peripheral IV",
                    "Central line",
                    "Foley catheter",
                    "Ryles tube",
                    "Drain",
                    "None",
                ),
            ),
            Q("Allergies", "structured", structured="allergy_intolerance"),
            Q(
                "Diet ordered",
                "choice",
                ("Normal", "Diabetic", "Renal", "Liquid", "NPO"),
            ),
        ),
    ),
    Form(
        "aiims-surgical-safety",
        "WHO Surgical Safety Checklist",
        "Surgical Disciplines",
        "Sign in, time out and sign out in every OT.",
        (
            Q(
                "Sign in: identity, site, procedure and consent confirmed",
                "boolean",
                required=True,
            ),
            Q("Site marked", "boolean"),
            Q("Anaesthesia safety check complete", "boolean"),
            Q(
                "Time out: team introduced, antibiotic prophylaxis within 60 min",
                "boolean",
                required=True,
            ),
            Q(
                "Sign out: instrument, sponge and needle counts correct",
                "boolean",
                required=True,
            ),
            Q("Specimen labelled", "boolean"),
            Q("Procedure performed", "structured", structured="procedure"),
        ),
        scope="instance",
    ),
)

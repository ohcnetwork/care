"""Clinical presentations, admissions and ward layout used across the default cohort.

Each chart follows one presentation from complaint to diagnosis, investigation and
treatment. Outpatient charts rotate through ``PRESENTATIONS``. Inpatient and
emergency charts follow a ``Stay`` with its own ward, length of stay and course.
"""

from typing import NamedTuple

from care.fixtures.constants import (
    SNOMED_IV_ROUTE,
    SNOMED_ORAL_ROUTE,
    SNOMED_RESPIRATORY_ROUTE,
    SNOMED_SUBCUTANEOUS_ROUTE,
)

SNOMED = "http://snomed.info/sct"

BODY = ("38266002", "Entire body")
HEART = ("80891009", "Heart")
LUNG = ("39607008", "Lung structure")
STOMACH = ("69695003", "Stomach structure")
HEAD = ("69536005", "Head structure")
KNEE = ("72696002", "Knee region")
KIDNEY = ("64033007", "Kidney structure")
BRAIN = ("12738006", "Brain structure")
LOWER_LIMB = ("61685007", "Lower limb structure")

COUGH = ("49727002", "Cough")
FEVER = ("386661006", "Fever")
VOMITING = ("422400008", "Vomiting")
DYSPNEA = ("267036007", "Dyspnea")
CHEST_PAIN = ("29857009", "Chest pain")
ABDOMINAL_PAIN = ("21522001", "Abdominal pain")
HEADACHE = ("25064002", "Headache")
NAUSEA = ("422587007", "Nausea")
FATIGUE = ("84229001", "Fatigue")


class Presentation(NamedTuple):
    code: str
    label: str
    site_code: str
    site: str
    note: str
    referral: str
    # Symptoms the patient actually reported at this encounter.
    symptoms: tuple = ()
    chronic: bool = False
    paediatric: bool = False
    severity: str = "mild"
    temperature: float = 36.8
    oxygen: int = 98
    breaths: int = 16
    pulse: int = 0
    onset: str = ""


# The first six entries, and their order, are the original walkthrough charts.
PRESENTATIONS = (
    Presentation(
        "30989003",
        "Knee pain",
        *KNEE,
        "Mobility review after several weeks of knee discomfort.",
        "Mobility and rehabilitation review",
        onset="Several weeks before the visit",
    ),
    Presentation(
        *FEVER,
        *BODY,
        "Return visit after a recent febrile illness.",
        "Post-illness review",
        paediatric=True,
        temperature=37.6,
    ),
    Presentation(
        "44054006",
        "Type 2 diabetes mellitus",
        *BODY,
        "Planned review of the home monitoring record.",
        "Chronic care review",
        chronic=True,
    ),
    Presentation(
        "38341003",
        "Hypertensive disorder",
        *HEART,
        "Continuity visit for blood pressure review.",
        "Blood pressure follow-up",
        chronic=True,
    ),
    Presentation(
        "247373008",
        "Wrist pain",
        "8205005",
        "Wrist region",
        "Persistent wrist pain with morning stiffness. Range of movement and difficulty with daily activities reviewed.",
        "Hand and wrist assessment",
    ),
    Presentation(
        *FATIGUE,
        *BODY,
        "Review of persistent tiredness and recent results.",
        "General medicine consultation",
    ),
    Presentation(
        "54398005",
        "Acute upper respiratory infection",
        "58675001",
        "Upper respiratory tract structure",
        "Three days of sore throat, dry cough and nasal congestion. Eating and drinking normally.",
        "ENT opinion for recurrent throat infections",
        onset="Three days before the visit",
        symptoms=(COUGH, ("267102003", "Sore throat")),
        paediatric=True,
        temperature=37.9,
        pulse=8,
    ),
    Presentation(
        "69776003",
        "Acute gastroenteritis",
        *STOMACH,
        "Loose stools and two episodes of vomiting since yesterday. Tolerating oral fluids.",
        "Gastroenterology review for recurrent symptoms",
        onset="The day before the visit",
        symptoms=(("62315008", "Diarrhoea"), VOMITING),
        paediatric=True,
        temperature=37.4,
        pulse=10,
    ),
    Presentation(
        "195967001",
        "Asthma",
        *LUNG,
        "Review of night-time wheeze and reliever inhaler use over the past month.",
        "Pulmonology review of asthma control",
        symptoms=(("56018004", "Wheezing"), COUGH),
        chronic=True,
        paediatric=True,
        oxygen=96,
        breaths=20,
    ),
    Presentation(
        "279039007",
        "Low back pain",
        "52612000",
        "Structure of lumbar region of back",
        "Lower back pain for two weeks after lifting at work. No leg weakness or bladder symptoms.",
        "Physiotherapy and orthopaedic assessment",
        onset="Two weeks before the visit",
    ),
    Presentation(
        "68566005",
        "Urinary tract infectious disease",
        "89837001",
        "Urinary bladder structure",
        "Burning on passing urine and frequency for two days. No flank pain.",
        "Urology review for recurrent infection",
        onset="Two days before the visit",
        symptoms=(("49650001", "Dysuria"),),
        temperature=37.5,
    ),
    Presentation(
        "37796009",
        "Migraine",
        *HEAD,
        "Recurrent one-sided headache with nausea. Headache diary reviewed.",
        "Neurology review for migraine prevention",
        symptoms=(HEADACHE, NAUSEA),
    ),
    Presentation(
        "40930008",
        "Hypothyroidism",
        "69748006",
        "Thyroid structure",
        "Annual thyroid review. Weight and energy stable on replacement therapy.",
        "Endocrinology review",
        chronic=True,
    ),
    Presentation(
        "87522002",
        "Iron deficiency anemia",
        *BODY,
        "Tiredness and breathlessness on climbing stairs. Dietary history reviewed.",
        "Haematology opinion for persistent anaemia",
        symptoms=(FATIGUE,),
        pulse=10,
    ),
    Presentation(
        "235595009",
        "Gastroesophageal reflux disease",
        *STOMACH,
        "Burning discomfort behind the breastbone after meals, worse on lying down.",
        "Gastroenterology review",
        symptoms=(("16331000", "Heartburn"),),
    ),
    Presentation(
        "61582004",
        "Allergic rhinitis",
        "45206002",
        "Nasal structure",
        "Sneezing and nasal blockage most mornings, worse since the monsoon began.",
        "ENT and allergy review",
        symptoms=(("76067001", "Sneezing"),),
        paediatric=True,
    ),
    Presentation(
        "55822004",
        "Hyperlipidemia",
        *HEART,
        "Lipid review three months after dietary changes.",
        "Cardiovascular risk review",
        chronic=True,
    ),
    Presentation(
        "239873007",
        "Osteoarthritis of knee",
        *KNEE,
        "Pain in both knees on stairs. Exercise programme and analgesia reviewed.",
        "Orthopaedic review for knee osteoarthritis",
        symptoms=(("30989003", "Knee pain"),),
        chronic=True,
    ),
)
PAEDIATRIC = tuple(p for p in PRESENTATIONS if p.paediatric)
CHRONIC_CODES = {p.code for p in PRESENTATIONS if p.chronic}


class Stay(NamedTuple):
    """One admission: where the patient is, why, and how the stay has progressed."""

    ward: str
    diagnosis: Presentation
    days: float  # Length of stay so far, or in total once discharged.
    source: str = "emd"
    priority: str = "urgent"
    kind: str = "imp"
    gender: str | None = None
    age: int | None = None
    diet: str = "none"
    # Daily results for the admission's key investigation: test key, LOINC code
    # and one value for each day in hospital.
    trend: tuple = ()
    progress: tuple = ()  # Ward-round notes, oldest first.
    advice: str = ""  # Discharge advice, for completed stays.


def _admit(code, label, body, note, **vitals):
    return Presentation(code, label, *body, note, "Specialist review", **vitals)


PNEUMONIA = _admit(
    "385093006",
    "Community acquired pneumonia",
    LUNG,
    "Four days of fever, productive cough and breathlessness. Right lower zone crackles.",
    onset="Four days before admission",
    symptoms=(FEVER, COUGH, DYSPNEA),
    severity="moderate",
    temperature=38.6,
    oxygen=93,
    breaths=24,
    pulse=22,
)
DENGUE = _admit(
    "38362002",
    "Dengue",
    BODY,
    "Five days of high fever, body ache and vomiting. NS1 antigen positive; admitted for platelet monitoring.",
    onset="Five days before admission",
    symptoms=(FEVER, VOMITING, HEADACHE),
    severity="moderate",
    temperature=38.9,
    pulse=18,
)
NSTEMI = _admit(
    "401314000",
    "Acute non-ST segment elevation myocardial infarction",
    HEART,
    "Central chest pain for two hours with sweating. ECG shows ST depression; troponin raised.",
    onset="Two hours before admission",
    symptoms=(CHEST_PAIN, DYSPNEA),
    severity="severe",
    oxygen=95,
    breaths=20,
    pulse=20,
)
KETOACIDOSIS = _admit(
    "420422005",
    "Diabetic ketoacidosis",
    BODY,
    "Vomiting, abdominal pain and drowsiness after missed insulin doses. Capillary glucose high with ketones.",
    symptoms=(VOMITING, ABDOMINAL_PAIN),
    severity="severe",
    breaths=26,
    pulse=28,
)
COPD = _admit(
    "195951007",
    "Acute exacerbation of chronic obstructive pulmonary disease",
    LUNG,
    "Worsening breathlessness and wheeze for three days with increased sputum.",
    onset="Three days before admission",
    symptoms=(DYSPNEA, COUGH),
    severity="moderate",
    oxygen=90,
    breaths=26,
    pulse=16,
)
CELLULITIS = _admit(
    "449711005",
    "Cellulitis of lower leg",
    LOWER_LIMB,
    "Spreading redness, warmth and swelling of the right lower leg for three days.",
    onset="Three days before admission",
    symptoms=(FEVER,),
    severity="moderate",
    temperature=38.1,
)
APPENDICITIS = _admit(
    "85189001",
    "Acute appendicitis",
    ("66754008", "Appendix structure"),
    "Right iliac fossa pain with vomiting and localised guarding. Surgical review requested.",
    symptoms=(ABDOMINAL_PAIN, VOMITING),
    severity="moderate",
    temperature=37.9,
    pulse=14,
)
STROKE = _admit(
    "422504002",
    "Ischemic stroke",
    BRAIN,
    "Sudden right-sided weakness and slurred speech. Urgent stroke assessment started.",
    symptoms=(("289195008", "Slurred speech"),),
    severity="severe",
    pulse=6,
)
HEART_FAILURE = _admit(
    "42343007",
    "Congestive heart failure",
    HEART,
    "Increasing breathlessness on lying flat and ankle swelling over one week.",
    onset="One week before admission",
    symptoms=(DYSPNEA,),
    severity="moderate",
    oxygen=92,
    breaths=24,
    pulse=14,
)
PYELONEPHRITIS = _admit(
    "36689008",
    "Acute pyelonephritis",
    KIDNEY,
    "Fever with chills, right flank pain and burning on passing urine.",
    symptoms=(FEVER, ("49650001", "Dysuria")),
    severity="moderate",
    temperature=38.8,
    pulse=18,
)
HIP_FRACTURE = _admit(
    "5913000",
    "Fracture of neck of femur",
    ("29836001", "Hip region structure"),
    "Fall at home with left hip pain and inability to bear weight. Radiograph shows a displaced femoral neck fracture.",
    symptoms=(("49218002", "Pain of hip region"),),
    severity="moderate",
    pulse=8,
)
BRONCHIOLITIS = _admit(
    "5505005",
    "Acute bronchiolitis",
    LUNG,
    "Three days of cough and noisy breathing with reduced feeding.",
    onset="Three days before admission",
    symptoms=(COUGH, ("56018004", "Wheezing")),
    severity="moderate",
    temperature=37.8,
    oxygen=93,
    breaths=44,
    pulse=22,
    paediatric=True,
)
FEBRILE_CONVULSION = _admit(
    "41497008",
    "Febrile convulsion",
    BRAIN,
    "Brief generalized seizure at home during a high fever. Alert and playful on arrival.",
    symptoms=(FEVER,),
    temperature=38.7,
    pulse=20,
    breaths=28,
    paediatric=True,
)
CHILD_GASTROENTERITIS = PRESENTATIONS[7]._replace(
    note="Frequent loose stools and vomiting with reduced urine output. Admitted for rehydration.",
    severity="moderate",
    pulse=18,
    breaths=26,
)
NORMAL_DELIVERY = _admit(
    "72892002",
    "Normal pregnancy",
    ("35039007", "Uterine structure"),
    "Regular painful contractions at 39 weeks. Fetal heart rate reassuring on admission to the labour room.",
    symptoms=(("247412007", "Labour pain"),),
)
PRE_ECLAMPSIA = _admit(
    "398254007",
    "Pre-eclampsia",
    ("35039007", "Uterine structure"),
    "New hypertension at 35 weeks with proteinuria and headache. Admitted for maternal and fetal monitoring.",
    symptoms=(HEADACHE,),
    severity="moderate",
)
ATRIAL_FIBRILLATION = _admit(
    "49436004",
    "Atrial fibrillation",
    HEART,
    "Palpitations and light-headedness since morning. Irregular pulse confirmed on ECG.",
    symptoms=(("80313002", "Palpitations"), ("404640003", "Dizziness")),
    severity="moderate",
    pulse=48,
)
HEAD_INJURY = _admit(
    "82271004",
    "Injury of head",
    HEAD,
    "Fell from a two-wheeler at low speed. No loss of consciousness; scalp abrasion cleaned.",
    symptoms=(HEADACHE,),
)
RENAL_COLIC = _admit(
    "17329003",
    "Ureteric colic",
    KIDNEY,
    "Sudden severe left flank pain radiating to the groin with nausea.",
    symptoms=(ABDOMINAL_PAIN, NAUSEA),
    severity="moderate",
    pulse=18,
)
HAND_LACERATION = _admit(
    "284549007",
    "Laceration of hand",
    ("85562004", "Hand structure"),
    "Kitchen knife cut across the left palm. Finger movement and sensation intact on examination.",
)
CHEST_PAIN_VISIT = _admit(
    *CHEST_PAIN,
    HEART,
    "Left-sided chest discomfort after exertion. ECG and serial troponin requested.",
    symptoms=(CHEST_PAIN,),
    pulse=12,
)
ASTHMA_ATTACK = PRESENTATIONS[8]._replace(
    note="Wheeze and breathlessness since last night despite the reliever inhaler. Improving after nebulisation.",
    severity="moderate",
    oxygen=93,
    breaths=26,
    pulse=24,
    chronic=False,
)


class Course(NamedTuple):
    stock: str
    label: str
    reason: str
    directions: str
    interval_hours: int
    days: int
    as_needed: bool
    home_dose: str = ""
    history: str = ""
    route: dict = SNOMED_ORAL_ROUTE
    units: int | None = None  # Units supplied when not one per dose.


KNEE_PAIN = Course(
    "paracetamol",
    "Knee pain relief",
    "Knee discomfort during walking",
    "One 500 mg tablet by mouth every eight hours as needed for knee pain for up to three days.",
    8,
    3,
    as_needed=True,
    home_dose="500 mg by mouth occasionally after a longer walk.",
    history="Patient brought the packet and could describe when the last tablet was taken.",
)
FEVER_RELIEF = Course(
    "paracetamol",
    "Fever symptom relief",
    "Discomfort with a recent febrile illness",
    "One 500 mg tablet by mouth every eight hours as needed for fever-related discomfort for up to two days.",
    8,
    2,
    as_needed=True,
    home_dose="500 mg by mouth as needed during the recent illness.",
    history="Patient confirmed the last dose and reported no other paracetamol-containing products.",
)
DIABETES = Course(
    "metformin",
    "Diabetes maintenance refill",
    "Established type 2 diabetes",
    "Continue one 500 mg tablet by mouth once daily with the evening meal. Supply for thirty days.",
    24,
    30,
    as_needed=False,
    home_dose="500 mg by mouth with the evening meal.",
    history="Patient confirmed the strength on the home strip and the usual evening dose.",
)
BLOOD_PRESSURE = Course(
    "amlodipine",
    "Blood pressure maintenance refill",
    "Established hypertension",
    "Continue one 5 mg tablet by mouth each morning. Supply for thirty days.",
    24,
    30,
    as_needed=False,
    home_dose="5 mg by mouth each morning.",
    history="Home medication card and morning dosing routine reviewed with the patient.",
)
WRIST_PAIN = Course(
    "ibuprofen",
    "Short course for wrist pain",
    "Wrist pain affecting daily activities",
    "One 400 mg tablet by mouth with food every twelve hours as needed for wrist pain for up to three days.",
    12,
    3,
    as_needed=True,
    home_dose="400 mg by mouth with food as needed for wrist discomfort.",
    history="Patient discussed the previous short course and confirmed they were no longer taking it.",
)


def _acute(stock, label, reason, directions, interval_hours, days, **options):
    return Course(
        stock,
        label,
        reason,
        directions,
        interval_hours,
        days,
        options.pop("as_needed", False),
        **options,
    )


COLD_RELIEF = _acute(
    "cetirizine",
    "Cold symptom relief",
    "Nasal congestion and sore throat",
    "One 10 mg tablet by mouth at night for five days.",
    24,
    5,
)
REHYDRATION = _acute(
    "ors",
    "Oral rehydration",
    "Fluid loss with loose stools",
    "Dissolve one sachet in one litre of clean water and sip after each loose stool for two days.",
    8,
    2,
    as_needed=True,
)
RELIEVER = _acute(
    "salbutamol",
    "Reliever inhaler",
    "Wheeze and chest tightness",
    "Two puffs through a spacer when wheezy, up to four times a day.",
    6,
    30,
    as_needed=True,
    home_dose="Two puffs when wheezy, most weeks.",
    history="Inhaler technique checked with the patient's own device.",
    route=SNOMED_RESPIRATORY_ROUTE,
    units=1,
)
BACK_PAIN = _acute(
    "ibuprofen",
    "Short course for back pain",
    "Low back pain after lifting",
    "One 400 mg tablet by mouth with food every eight hours as needed for up to five days.",
    8,
    5,
    as_needed=True,
)
URINARY_ANTIBIOTIC = _acute(
    "nitrofurantoin",
    "Antibiotic for urinary infection",
    "Lower urinary tract infection",
    "One 100 mg capsule by mouth twice daily with food for five days.",
    12,
    5,
)
MIGRAINE_RELIEF = _acute(
    "sumatriptan",
    "Migraine attack treatment",
    "Recurrent migraine",
    "One 50 mg tablet by mouth at the onset of a migraine. May repeat once after two hours.",
    12,
    3,
    as_needed=True,
    home_dose="50 mg at the onset of an attack, two or three times a month.",
    history="Headache diary reviewed. No sign of medication overuse.",
)
THYROID = _acute(
    "levothyroxine",
    "Thyroid replacement refill",
    "Established hypothyroidism",
    "Continue one 50 microgram tablet by mouth each morning on an empty stomach. Supply for thirty days.",
    24,
    30,
    home_dose="50 micrograms each morning before breakfast.",
    history="Taken half an hour before morning tea. No missed doses reported.",
)
IRON = _acute(
    "ferrous-sulfate",
    "Iron replacement",
    "Iron deficiency anaemia",
    "One 200 mg tablet by mouth once daily after food for thirty days.",
    24,
    30,
)
ACID_SUPPRESSION = _acute(
    "pantoprazole",
    "Acid suppression",
    "Reflux symptoms after meals",
    "One 40 mg tablet by mouth before breakfast for fourteen days.",
    24,
    14,
)
ANTIHISTAMINE = _acute(
    "cetirizine",
    "Antihistamine for allergic rhinitis",
    "Sneezing and nasal blockage",
    "One 10 mg tablet by mouth at night for ten days.",
    24,
    10,
    home_dose="10 mg at night during flare-ups.",
    history="Uses an antihistamine for a few days whenever symptoms return.",
)
STATIN = _acute(
    "atorvastatin",
    "Statin refill",
    "Established hyperlipidaemia",
    "Continue one 10 mg tablet by mouth at night. Supply for thirty days.",
    24,
    30,
    home_dose="10 mg by mouth at night.",
    history="Taking regularly. No muscle aches reported.",
)
IV_ANTIBIOTIC = _acute(
    "ceftriaxone",
    "Intravenous antibiotic",
    "Bacterial infection requiring admission",
    "1 g by slow intravenous injection once daily. Review with culture results.",
    24,
    5,
    route=SNOMED_IV_ROUTE,
)
ANTIPLATELET = _acute(
    "aspirin",
    "Antiplatelet therapy",
    "Acute vascular event",
    "One 75 mg tablet by mouth once daily after food.",
    24,
    30,
)
IV_FLUIDS = _acute(
    "saline-infusion",
    "Intravenous fluids",
    "Dehydration requiring intravenous replacement",
    "500 mL by intravenous infusion every eight hours. Reassess after each bottle.",
    8,
    2,
    route=SNOMED_IV_ROUTE,
)
EXACERBATION_ANTIBIOTIC = _acute(
    "azithromycin",
    "Antibiotic for infective exacerbation",
    "Increased sputum with breathlessness",
    "One 500 mg tablet by mouth once daily for three days.",
    24,
    3,
)
DIURETIC = _acute(
    "furosemide",
    "Diuretic",
    "Fluid overload",
    "One 40 mg tablet by mouth each morning. Record daily weight.",
    24,
    14,
)
THROMBOPROPHYLAXIS = _acute(
    "enoxaparin",
    "Thromboprophylaxis",
    "Reduced mobility after surgery",
    "40 mg by subcutaneous injection once daily while mobility is reduced.",
    24,
    7,
    route=SNOMED_SUBCUTANEOUS_ROUTE,
)
SKIN_ANTIBIOTIC = _acute(
    "amoxiclav",
    "Antibiotic for skin infection",
    "Cellulitis of the lower leg",
    "One tablet by mouth every eight hours after food for five days.",
    8,
    5,
)
ANALGESIA = _acute(
    "paracetamol",
    "Pain relief",
    "Pain after injury",
    "One 500 mg tablet by mouth every eight hours as needed for up to three days.",
    8,
    3,
    as_needed=True,
)

# Use the chart's clinical condition, including the original ten adopted encounters.
THERAPY_BY_CONDITION = {
    "30989003": KNEE_PAIN,
    "386661006": FEVER_RELIEF,
    "44054006": DIABETES,
    "38341003": BLOOD_PRESSURE,
    "247373008": WRIST_PAIN,
    "54398005": COLD_RELIEF,
    "69776003": REHYDRATION,
    "195967001": RELIEVER,
    "279039007": BACK_PAIN,
    "68566005": URINARY_ANTIBIOTIC,
    "37796009": MIGRAINE_RELIEF,
    "40930008": THYROID,
    "87522002": IRON,
    "235595009": ACID_SUPPRESSION,
    "61582004": ANTIHISTAMINE,
    "55822004": STATIN,
    "239873007": KNEE_PAIN,
    "385093006": IV_ANTIBIOTIC,
    "38362002": FEVER_RELIEF,
    "401314000": ANTIPLATELET,
    "420422005": IV_FLUIDS,
    "195951007": EXACERBATION_ANTIBIOTIC,
    "449711005": SKIN_ANTIBIOTIC,
    "85189001": IV_ANTIBIOTIC,
    "422504002": ANTIPLATELET,
    "42343007": DIURETIC,
    "36689008": IV_ANTIBIOTIC,
    "5913000": THROMBOPROPHYLAXIS,
    "82271004": ANALGESIA,
    "17329003": ANALGESIA,
    "284549007": ANALGESIA,
}


def units_supplied(course):
    return course.units or course.days * (24 // course.interval_hours)


WARD_ROUND = {
    "improving": "Afebrile overnight. Eating and mobilising. Continue current treatment.",
    "stable": "Comfortable at rest. Observations within the agreed range. Plan unchanged.",
    "review": "Symptoms persist. Bloods repeated this morning; consultant review requested.",
    "discharge": "Clinically well. Medicines and follow-up explained to the patient and family.",
}


def _rounds(*kinds):
    return tuple(WARD_ROUND[kind] for kind in kinds)


# Current admissions for each site, in bed-allocation order.
CURRENT_STAYS = (
    (
        Stay(
            "MMW",
            PNEUMONIA,
            3,
            trend=("crp", "1988-5", (148, 96, 41)),
            progress=_rounds("review", "improving", "improving"),
        ),
        Stay(
            "FMW",
            DENGUE,
            4,
            trend=("cbc", "777-3", (118, 74, 52, 86)),
            progress=_rounds("review", "review", "stable", "improving"),
        ),
        Stay(
            "ICU",
            KETOACIDOSIS,
            1,
            priority="emergency",
            trend=("metabolic", "2345-7", (486, 212)),
            progress=(
                "Glucose and acidosis improving on the insulin infusion. Potassium and fluid balance reviewed.",
            ),
        ),
        Stay(
            "MAT",
            NORMAL_DELIVERY,
            1,
            source="outp",
            priority="routine",
            gender="female",
            age=27,
            progress=(
                "Mother comfortable after vaginal delivery. Bleeding within expected limits and baby feeding.",
            ),
        ),
        Stay("MMW", CELLULITIS, 2, progress=_rounds("review", "improving")),
        Stay(
            "PED",
            BRONCHIOLITIS,
            2,
            age=1,
            progress=(
                "Still needs help with feeds. Work of breathing and wet nappies reviewed.",
                "Taking usual feeds. Breathing comfortably in room air.",
            ),
        ),
        Stay(
            "SUR",
            APPENDICITIS,
            1,
            priority="emergency",
            progress=_rounds("stable"),
        ),
        Stay(
            "FMW",
            PYELONEPHRITIS,
            2,
            gender="female",
            progress=_rounds("review", "improving"),
        ),
        Stay(
            "ICU",
            COPD,
            2,
            age=68,
            priority="emergency",
            progress=(
                "Oxygen requirement and work of breathing reviewed.",
                "Breathing easier on the ward.",
            ),
        ),
        Stay(
            "MAT",
            PRE_ECLAMPSIA,
            2,
            source="outp",
            gender="female",
            age=31,
            progress=(
                "Headache settling. Blood pressure and fetal movements reviewed.",
                "Blood pressure improving. Obstetric team reviewed the monitoring plan.",
            ),
        ),
        Stay(
            "ED",
            CHEST_PAIN_VISIT,
            0.15,
            kind="emer",
            priority="emergency",
            age=54,
        ),
        Stay(
            "PED",
            CHILD_GASTROENTERITIS,
            1,
            age=4,
            progress=_rounds("improving"),
        ),
        Stay(
            "SUR",
            HIP_FRACTURE,
            5,
            age=76,
            progress=_rounds("review", "stable", "stable", "improving", "improving"),
        ),
        Stay("ED", HAND_LACERATION, 0.08, kind="emer", source="other"),
        Stay(
            "MMW",
            HEART_FAILURE,
            4,
            age=71,
            progress=_rounds("review", "stable", "improving", "improving"),
        ),
        Stay(
            "FMW",
            PNEUMONIA,
            6,
            age=64,
            trend=("crp", "1988-5", (176, 142, 88, 51, 22, 9)),
            progress=_rounds(
                "review", "review", "stable", "improving", "improving", "discharge"
            ),
        ),
        Stay("ED", RENAL_COLIC, 0.2, kind="emer", priority="emergency"),
        Stay(
            "PED",
            FEBRILE_CONVULSION,
            1,
            age=3,
            priority="emergency",
            progress=_rounds("stable"),
        ),
        Stay(
            "MMW",
            DENGUE,
            2,
            trend=("cbc", "777-3", (132, 91)),
            progress=_rounds("review", "review"),
        ),
        Stay("ICU", STROKE, 3, age=69, priority="emergency"),
        Stay("ED", ASTHMA_ATTACK, 0.1, kind="emer", priority="emergency"),
        Stay("FMW", CELLULITIS, 3, progress=_rounds("review", "stable", "improving")),
    ),
    (
        Stay(
            "CCU",
            NSTEMI,
            2,
            age=61,
            priority="emergency",
            trend=("troponin", "89579-7", (842, 316)),
            progress=_rounds("review", "stable"),
        ),
        Stay(
            "SPW",
            STROKE,
            5,
            source="hosp_trans",
            age=66,
            progress=_rounds("review", "stable", "stable", "improving", "improving"),
        ),
        Stay(
            "CCU",
            ATRIAL_FIBRILLATION,
            1,
            age=58,
            progress=_rounds("stable"),
        ),
        Stay(
            "SPW",
            HEART_FAILURE,
            3,
            source="hosp_trans",
            age=73,
            progress=_rounds("review", "stable", "improving"),
        ),
        Stay(
            "ED",
            CHEST_PAIN_VISIT,
            0.12,
            kind="emer",
            priority="emergency",
            age=49,
        ),
        Stay(
            "SPW",
            HIP_FRACTURE,
            4,
            source="hosp_trans",
            age=79,
            progress=_rounds("review", "stable", "stable", "improving"),
        ),
        Stay(
            "CCU",
            NSTEMI,
            4,
            age=67,
            trend=("troponin", "89579-7", (1264, 688, 204, 61)),
            progress=_rounds("review", "stable", "improving", "improving"),
        ),
        Stay("SPW", PNEUMONIA, 2, age=59, progress=_rounds("review", "improving")),
        Stay("ED", HEAD_INJURY, 0.1, kind="emer", source="other"),
        Stay(
            "SPW", PYELONEPHRITIS, 3, progress=_rounds("review", "stable", "improving")
        ),
        Stay("CCU", HEART_FAILURE, 1, age=70, priority="emergency"),
        Stay("SPW", COPD, 3, age=65, progress=_rounds("review", "stable", "improving")),
    ),
    (
        Stay(
            "OBS",
            CHILD_GASTROENTERITIS,
            0.15,
            kind="obsenc",
            source="outp",
            age=6,
        ),
        Stay("OBS", ASTHMA_ATTACK, 0.1, kind="obsenc", source="outp"),
    ),
)

HOME_ADVICE = (
    "Complete the prescribed course. Return at once for breathlessness, persistent "
    "fever or reduced urine output. Review in the outpatient clinic in one week."
)
CARDIAC_ADVICE = (
    "Continue antiplatelet and statin therapy without interruption. Avoid heavy "
    "exertion for two weeks. Cardiology review with a repeat ECG in ten days."
)

# Recent discharges. ``days`` is the full length of stay.
PAST_STAYS = (
    (
        Stay("MMW", PNEUMONIA, 5, advice=HOME_ADVICE),
        Stay("FMW", DENGUE, 4, advice=HOME_ADVICE),
        Stay(
            "SUR",
            APPENDICITIS,
            2,
            advice="Keep the port sites dry for 48 hours. Suture review in the surgical clinic in one week.",
        ),
        Stay(
            "MAT",
            NORMAL_DELIVERY,
            2,
            source="outp",
            priority="routine",
            gender="female",
            age=25,
            advice="Early postnatal follow-up arranged for mother and baby. Return urgently for heavy bleeding, fever or feeding difficulties.",
        ),
        Stay("MMW", CELLULITIS, 4, advice=HOME_ADVICE),
        Stay(
            "PED",
            BRONCHIOLITIS,
            3,
            age=1,
            advice="Continue small frequent feeds. Return if breathing is fast or feeding falls below half of normal.",
        ),
        Stay(
            "ICU",
            KETOACIDOSIS,
            4,
            priority="emergency",
            advice="Insulin doses and sick-day rules reviewed with the diabetes educator. Clinic review in three days.",
        ),
        Stay("FMW", PYELONEPHRITIS, 3, gender="female", advice=HOME_ADVICE),
    ),
    (
        Stay("CCU", NSTEMI, 5, age=63, priority="emergency", advice=CARDIAC_ADVICE),
        Stay(
            "SPW",
            STROKE,
            8,
            source="hosp_trans",
            age=72,
            advice="Daily physiotherapy at home. Blood pressure diary and neurology review in two weeks.",
        ),
        Stay(
            "CCU",
            ATRIAL_FIBRILLATION,
            2,
            age=60,
            advice="Pulse and symptoms reviewed before discharge. Cardiology follow-up arranged to reassess rate control and stroke risk.",
        ),
        Stay(
            "SPW",
            HEART_FAILURE,
            6,
            age=74,
            advice="Daily weight chart and fluid restriction of 1.5 L. Heart failure clinic in one week.",
        ),
        Stay(
            "SPW",
            HIP_FRACTURE,
            7,
            source="hosp_trans",
            age=77,
            advice="Partial weight bearing with a walker. Wound check and physiotherapy review in ten days.",
        ),
        Stay("CCU", NSTEMI, 4, age=56, priority="emergency", advice=CARDIAC_ADVICE),
    ),
    (),
)

# Ward code, name, beds, owning department and description for each site.
WARDS = (
    (
        (
            "ED",
            "Emergency Department",
            6,
            "Emergency",
            "Triage and resuscitation bays for walk-in and ambulance arrivals.",
        ),
        (
            "ICU",
            "Intensive Care Unit",
            6,
            "General Medicine",
            "Monitored beds for patients needing close observation or organ support.",
        ),
        (
            "MMW",
            "Male Medical Ward",
            10,
            "General Medicine",
            "General medicine beds for adult men.",
        ),
        (
            "FMW",
            "Female Medical Ward",
            10,
            "General Medicine",
            "General medicine beds for adult women.",
        ),
        (
            "SUR",
            "Surgical Ward",
            8,
            "General Surgery",
            "Pre-operative and post-operative beds for surgery and orthopaedics.",
        ),
        (
            "MAT",
            "Maternity Ward",
            6,
            "Obstetrics & Gynecology",
            "Antenatal, labour and postnatal beds beside the labour room.",
        ),
        (
            "PED",
            "Paediatric Ward",
            6,
            "Pediatrics",
            "Children's beds with space for a parent to stay.",
        ),
    ),
    (
        (
            "ED",
            "Emergency Department",
            4,
            "Emergency",
            "Assessment bays for referred emergencies and ambulance transfers.",
        ),
        (
            "CCU",
            "Cardiac Care Unit",
            6,
            "Cardiology",
            "Monitored cardiac beds beside the catheterisation laboratory.",
        ),
        (
            "SPW",
            "Specialty Ward",
            10,
            "Neurology",
            "Step-down beds for cardiology, neurology and orthopaedic referrals.",
        ),
    ),
    (),
)

# Procedure rooms and diagnostic areas beyond the stock consultation rooms.
ROOMS = (
    (
        (
            "Operation Theatre",
            "General Surgery",
            "Two-table theatre suite with a recovery bay.",
        ),
        (
            "Labour Room",
            "Obstetrics & Gynecology",
            "Delivery room with newborn resuscitation corner.",
        ),
        ("Radiology", "Radiology", "Digital X-ray and ultrasound rooms."),
        (
            "Triage Desk",
            "Emergency",
            "First assessment and observations for emergency arrivals.",
        ),
    ),
    (
        (
            "Catheterisation Laboratory",
            "Cardiology",
            "Coronary angiography and intervention suite.",
        ),
        ("Imaging Suite", "Radiology", "CT, X-ray and echocardiography rooms."),
        (
            "Rehabilitation Gym",
            "Orthopedics",
            "Physiotherapy and occupational therapy area.",
        ),
    ),
    (
        (
            "Immunization Room",
            "General Medicine",
            "Vaccine storage and administration for scheduled clinics.",
        ),
    ),
)


def stay_for(index, site):
    """Return the stay, and whether it is current, for a generated chart."""
    first_generated = 13
    if index < first_generated:
        return None, False
    slot = (index - first_generated) // 3
    current, past = CURRENT_STAYS[site], PAST_STAYS[site]
    if slot < len(current):
        return current[slot], True
    if slot < len(current) + len(past):
        return past[slot - len(current)], False
    return None, False

"""Filled-in forms on the detailed charts, so each workspace's form widget has a
history: triage at the casualty desk, the ATLS primary survey at JPNATC, daily
ICU reviews, ward-round notes, nursing admission assessments, OPD case records,
eye examinations, chemotherapy cycles and antenatal records.

Vitals on a form are the patient's charted readings nearest the form's time, so
the form and the observation charts agree. Structured questions (diagnoses,
orders) are left unanswered: the charts already hold those records.
"""

import math
from datetime import datetime, timedelta

from django.utils import timezone

from care.emr.models.condition import Condition
from care.emr.models.encounter import Encounter
from care.emr.models.observation import Observation
from care.emr.models.questionnaire import Questionnaire, QuestionnaireResponse
from care.emr.resources.questionnaire.utils import validate_questionnaire_response
from care.emr.resources.questionnaire_response.spec import QuestionnaireSubmitResult
from care.fixtures.aiims import patients, sites
from care.users.models import User

STROKE_CODE = "Acute stroke within the thrombolysis window"
VITAL_LOINC = {
    "Pulse": "8867-4",
    "Systolic BP": "8480-6",
    "Diastolic BP": "8462-4",
    "Respiratory rate": "9279-1",
    "SpO2": "59408-5",
    "Temperature": "8310-5",
}
FIO2, PEEP, GLUCOSE = "3150-0", "76248-4", "2339-0"
CHILD_AGE, OLDER_ADULT_AGE, ELDERLY_AGE = 12, 50, 65
ZONE_COLOUR = {
    "Red Zone": "Red",
    "Yellow Zone": "Yellow",
    "Green Zone": "Green",
    "Trauma Resuscitation Bay": "Red",
}

# name: (arrival, chief complaint, red criterion, GCS E/V/M, GRBS)
TRIAGE = {
    "Ramesh Chand": (
        "Ambulance (CATS/108)",
        "Crushing central chest pain for 2 hours with sweating",
        "Chest pain with ECG changes",
        ("4", "5", "6"),
        168,
    ),
    "Sushila Devi": (
        "Walk-in",
        "Breathless for 3 days, worse in the smog",
        "None",
        ("4", "5", "6"),
        132,
    ),
    "Mohd. Salim": (
        "Ambulance (CATS/108)",
        "Drooping eyelids and weakness after a snake bite while asleep",
        "Airway compromise",
        ("3", "5", "6"),
        118,
    ),
    "Anjali Bisht": (
        "Walk-in",
        "Fever for 5 days with abdominal pain and vomiting",
        "None",
        ("4", "5", "6"),
        104,
    ),
    "Karan Singh": (
        "Walk-in",
        "Cut on the left palm from a kitchen knife",
        "None",
        ("4", "5", "6"),
        96,
    ),
    "Bhagwati Prasad": (
        "Ambulance (CATS/108)",
        "Right-sided weakness and slurred speech for 90 minutes",
        STROKE_CODE,
        ("4", "4", "6"),
        142,
    ),
    "Sonu Kumar": (
        "Ambulance (CATS/108)",
        "Two-wheeler collision on NH-48, helmet worn",
        "Major trauma / burns > 20%",
        ("3", "4", "6"),
        126,
    ),
}

# name: (mechanism, airway, breathing, circulation, GCS, pupils, exposure, eFAST, disposition)
ATLS = {
    "Sonu Kumar": (
        "Road traffic injury",
        "Patent",
        "Equal air entry, respiratory rate raised, no flail segment",
        "Tachycardic and hypotensive; two large-bore IV lines, 1 L crystalloid, "
        "crossmatch sent, pelvic binder applied",
        ("3", "4", "6"),
        "Equal and reactive",
        "Abrasions over the left flank and thigh; deformed left thigh",
        "Positive: abdomen",
        "Emergency OT",
    ),
    "Mukesh": (
        "Fall from height",
        "Intubated",
        "Bilateral air entry on bag ventilation",
        "Pulse 58, BP 172/96 (Cushing response); IV access secured",
        ("1", "T", "4"),
        "Unequal",
        "Boggy swelling over the right temporoparietal scalp",
        "Negative",
        "Emergency OT",
    ),
    "Reena": (
        "Burns",
        "Patent",
        "No stridor or soot in the airway; equal chest expansion",
        "Parkland fluids started: 4 mL x 52 kg x 30% over 24 hours",
        ("4", "5", "6"),
        "Equal and reactive",
        "Flame burns over the face, chest and both arms, about 30% TBSA",
        "Not done",
        "Burns ICU",
    ),
}

# name: one entry per ICU day: (mode, GCS, RASS, feeding, plan)
ICU = {
    "Rajinder Kumar": (
        (
            "PC-AC",
            ("2", "T", "5"),
            "-3",
            "NPO",
            "Lung-protective ventilation at 6 mL/kg, prone for 16 hours, blood and "
            "BAL cultures sent, meropenem started",
        ),
        (
            "PC-AC",
            ("2", "T", "5"),
            "-2",
            "Ryles tube feeds",
            "Second prone session; wean FiO2; start trophic feeds",
        ),
        (
            "PC-AC",
            ("3", "T", "6"),
            "-1",
            "Ryles tube feeds",
            "Supine trial tolerated; bring PEEP down; de-escalate antibiotics to cultures",
        ),
        (
            "PSV",
            ("4", "T", "6"),
            "0",
            "Ryles tube feeds",
            "Spontaneous breathing trial this morning; extubate if it passes",
        ),
    ),
    "Farida Begum": (
        (
            "VC-AC",
            ("2", "T", "5"),
            "-2",
            "NPO",
            "After laparotomy for perforation peritonitis: noradrenaline to MAP 65 or "
            "more, piperacillin-tazobactam",
        ),
        (
            "VC-AC",
            ("3", "T", "6"),
            "-1",
            "Ryles tube feeds",
            "Wean noradrenaline as lactate clears; start trophic feeds",
        ),
        (
            "PSV",
            ("4", "T", "6"),
            "0",
            "Ryles tube feeds",
            "Off vasopressors; extubate after the spontaneous breathing trial",
        ),
    ),
    "Mukesh": (
        (
            "VC-AC",
            ("1", "T", "4"),
            "-4",
            "NPO",
            "After EDH evacuation: head end at 30 degrees, ICP precautions, sodium "
            "145-150",
        ),
        (
            "SIMV",
            ("2", "T", "5"),
            "-3",
            "Ryles tube feeds",
            "Repeat CT head stable; lighten sedation for a neurological check",
        ),
    ),
    "Reena": (
        (
            "Room air",
            ("4", "5", "6"),
            "0",
            "Oral",
            "Parkland resuscitation, urine output 0.5 mL/kg/h or more, silver "
            "sulfadiazine dressings",
        ),
        (
            "Room air",
            ("4", "5", "6"),
            "0",
            "Oral",
            "Second 24 hours of fluids; high-protein diet; plan early excision and "
            "grafting",
        ),
    ),
}

# name: (subjective, examination, plan, intake mL, output mL)
WARD = {
    "Geeta Kumari": (
        "Cough less, afebrile since yesterday, appetite better",
        "Bronchial breathing over the right upper zone",
        "Continue HRZE; CBNAAT: MTB detected, rifampicin sensitive; Ni-kshay "
        "notification done",
        2400,
        1900,
    ),
    "Suresh Pal": (
        "Breathing easier; no fever for 48 hours",
        "Crepitations at the right base, reducing",
        "Switch IV ceftriaxone to oral amoxicillin-clavulanate; discharge tomorrow if "
        "stable",
        2200,
        1700,
    ),
    "Neha Rawat": (
        "Fever spike to 39 °C overnight; tolerating orals",
        "Soft abdomen, mild splenomegaly",
        "Continue IV ceftriaxone (blood culture: Salmonella Typhi); watch for GI bleed",
        2600,
        2000,
    ),
    "Harish Chandra": (
        "Nausea settled; ate breakfast",
        "Well hydrated; no Kussmaul breathing",
        "Anion gap closed: stop the insulin infusion after the first basal dose; "
        "diabetes education",
        3200,
        2600,
    ),
    "Kamla Devi": (
        "Orthopnoea better; sleeping on one pillow",
        "JVP 4 cm; mild pedal oedema; basal crepitations reducing",
        "Continue furosemide 40 mg twice a day; weight down 3 kg; fluids 1.5 L a day",
        1400,
        2100,
    ),
    "Vinod Sharma": (
        "No chest pain since primary PCI",
        "Radial site clean; lungs clear; no new murmur",
        "Dual antiplatelets, high-intensity statin, metoprolol; echo today; mobilise",
        1800,
        1600,
    ),
    "Lakshmi Iyer": (
        "Palpitations settled",
        "Irregularly irregular pulse, rate controlled",
        "Metoprolol for rate control; start apixaban (CHA2DS2-VASc 4)",
        1600,
        1400,
    ),
    "Om Prakash": (
        "Speech clearer; passed the bedside swallow test",
        "Right hemiparesis, power 3/5 and improving",
        "Aspirin and atorvastatin; physiotherapy twice a day; soft diet",
        1800,
        1500,
    ),
    "Ram Niwas": (
        "Pain controlled after wide excision and neck dissection",
        "Flap viable; drain 60 mL serous",
        "Ryles tube feeds and chest physiotherapy; remove the drain below 30 mL",
        2000,
        1600,
    ),
    "Aarav Kumar": (
        "Feeding better, less breathless",
        "Mild subcostal retractions; scattered wheeze",
        "Nasal saline; oxygen to keep SpO2 at 92% or more; monitor feeds",
        900,
        700,
    ),
}

# name: (visit type, history, past history, weight kg, height cm, examination,
#        advice, days to next visit)
OPD = {
    "Rakesh Arora": (
        "Follow-up",
        "Diabetes for 8 years on metformin and glimepiride; HbA1c 8.4%; tingling in "
        "both feet",
        "Diabetes",
        82,
        170,
        "Ankle reflexes reduced on both sides; monofilament sensation reduced",
        "Add sitagliptin; daily foot care; HbA1c in 3 months",
        90,
    ),
    "Meena Joshi": (
        "Follow-up",
        "Hypertension for 5 years; home readings in the 150s/90s; morning headaches",
        "Hypertension",
        68,
        156,
        "No pedal oedema; grade I hypertensive changes on fundoscopy",
        "Increase amlodipine to 10 mg; salt under 5 g a day; keep a home BP log",
        30,
    ),
    "Fatima Khatoon": (
        "New",
        "Tiredness, weight gain and cold intolerance for 6 months",
        "None",
        71,
        158,
        "Dry skin, delayed relaxation of the ankle reflex; no goitre",
        "Start levothyroxine 50 mcg; repeat TSH in 6 weeks",
        42,
    ),
    "Dinesh Yadav": (
        "New",
        "Breathless on exertion and easily tired for 3 months; vegetarian diet",
        "None",
        63,
        172,
        "Pallor and koilonychia; no organomegaly",
        "Ferrous ascorbate twice a day; stool for occult blood; review with Hb in 4 "
        "weeks",
        28,
    ),
    "Balwant Singh": (
        "New",
        "Cough for 4 weeks with evening fever and weight loss",
        "None",
        54,
        168,
        "Crepitations in the right upper zone",
        "Sputum CBNAAT sent; start ATT at the DOTS centre if positive",
        7,
    ),
}

# name: (VA right, VA left, IOP right, IOP left, anterior segment, fundus, plan)
EYE = {
    "Kailash Nath": (
        "6/60",
        "6/12",
        16,
        15,
        "Nuclear sclerosis grade III in the right eye",
        "Hazy view in the right eye; left fundus normal",
        "Listed for surgery",
    ),
    "Usha Rani": (
        "6/9",
        "6/12",
        26,
        24,
        "Deep, quiet anterior chambers; open angles on gonioscopy",
        "Cup-disc ratio 0.7 right, 0.6 left; inferior rim thinning",
        "Medical management",
    ),
    "Satish Gupta": (
        "6/18",
        "6/24",
        15,
        16,
        "Normal anterior segment",
        "Dot-blot haemorrhages, hard exudates and macular oedema in both eyes",
        "Laser",
    ),
}

# name: (regimen, cycle, weight kg, height cm, ECOG, toxicities, days to next cycle)
CHEMO = {
    "Savita Agarwal": (
        "AC: doxorubicin 60 mg/m2 and cyclophosphamide 600 mg/m2 every 21 days",
        3,
        62,
        158,
        "1",
        "Grade 1 nausea and fatigue after cycle 2",
        21,
    ),
    "Gurmeet Singh": (
        "Imatinib 400 mg once daily, reviewed monthly",
        6,
        70,
        174,
        "0",
        "Grade 1 periorbital oedema",
        28,
    ),
    "Shanti Devi": (
        "Weekly cisplatin 40 mg/m2 with pelvic radiotherapy",
        4,
        54,
        152,
        "1",
        "Grade 1 diarrhoea",
        7,
    ),
}

# (name, site): (G/P/L/A, weeks, weight kg, fundal height cm, FHR, presentation,
#                Hb, high-risk factor, plan)
ANTENATAL = {
    ("Sapna", "main"): (
        "G1 P0 L0 A0",
        36,
        58,
        34,
        142,
        "Cephalic",
        10.4,
        "Pre-eclampsia",
        "Admitted for safe confinement; magnesium sulphate prophylaxis; labetalol; "
        "induction at 37 weeks",
    ),
    ("Ritu Yadav", "main"): (
        "G2 P1 L1 A0",
        39,
        64,
        37,
        138,
        "Cephalic",
        11.6,
        "None",
        "In active labour; partograph started; plan a normal delivery",
    ),
    ("Sapna", "ballabgarh"): (
        "G1 P0 L0 A0",
        36,
        58,
        34,
        144,
        "Cephalic",
        10.4,
        "Pre-eclampsia",
        "BP 160/108: referred to the AIIMS Mother & Child Block",
    ),
}


class Chart:
    """One detailed encounter with its charted readings, for filling forms."""

    def __init__(self, scenario, encounter):
        self.scenario = scenario
        self.encounter = encounter
        self.start = datetime.fromisoformat(encounter.period["start"])
        self.doctor = User.objects.get(pk=encounter.care_team[0]["user_id"])
        self.nurse = encounter.created_by or self.doctor
        self.readings = {}
        rows = Observation.objects.filter(encounter=encounter).values_list(
            "main_code__code", "effective_datetime", "value__value"
        )
        for code, at, value in rows:
            self.readings.setdefault(code, []).append((at, value))

    def reading(self, code, at):
        found = self.readings.get(code)
        if not found:
            return None
        return min(found, key=lambda row: abs(row[0] - at))[1]

    def vitals(self, at):
        values = {}
        for text, code in VITAL_LOINC.items():
            value = self.reading(code, at)
            if value is not None:
                values[text] = value
        return values


def find_question(questions, text):
    for question in questions:
        if question["text"] == text:
            return question
        found = find_question(question.get("questions") or [], text)
        if found:
            return found
    return None


def gcs(eye, verbal, motor):
    return {
        "Eye opening (E)": eye,
        "Verbal response (V)": verbal,
        "Motor response (M)": motor,
    }


def save(form, chart, values, author, at, now):
    if at > now:
        at = now - timedelta(minutes=10)
    responses = []
    for text, value in values.items():
        if value is None:
            continue
        question = find_question(form.questions, text)
        if question is None:
            msg = f"{form.slug}: no question {text!r}"
            raise ValueError(msg)
        answer = ("true" if value else "false") if isinstance(value, bool) else value
        responses.append(
            {"question_id": question["id"], "values": [{"value": str(answer)}]}
        )
    result = validate_questionnaire_response(
        form, [QuestionnaireSubmitResult(**r) for r in responses]
    )
    encounter = chart.encounter
    row = QuestionnaireResponse.objects.create(
        questionnaire=form,
        revision=form.internal_revision,
        responses=responses,
        cleaned_response=result.cleaned_response,
        structured_response_type="",
        patient=encounter.patient,
        encounter=encounter,
        subject_id=encounter.external_id,
        created_by=author,
        updated_by=author,
    )
    QuestionnaireResponse.objects.filter(pk=row.pk).update(
        created_date=at, modified_date=at
    )
    return 1


def morning(chart, day, hour, minute, now):
    """The given day's round time, never before admission."""
    local = timezone.localtime(chart.start)
    at = (local + timedelta(days=day)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    if at < chart.start:
        at = chart.start + timedelta(hours=2)
    return min(at, now - timedelta(minutes=10))


def charts():
    """The detailed encounters, matched by patient, facility and condition."""
    site_names = {site.key: site.name for site in sites.SITES}
    found = []
    for scenario in patients.SCENARIOS:
        encounters = Encounter.objects.filter(
            patient__name=scenario.name,
            facility__name=site_names[scenario.facility],
            encounter_class=scenario.encounter_class,
        )
        matching = [
            e
            for e in encounters
            if Condition.objects.filter(
                encounter=e, code__display=scenario.condition
            ).exists()
        ]
        if matching:
            found.append(Chart(scenario, matching[0]))
    return found


def in_icu(scenario):
    return "ICU" in scenario.location and "NICU" not in scenario.location


def weight(scenario):
    if scenario.age == 0:
        return 2.4 if "distress" in scenario.condition else 3.1
    if scenario.age < CHILD_AGE:
        return 8 + 2 * scenario.age
    return 64 if scenario.gender == "male" else 56


# -- one function per form: each returns how many responses it wrote --------


def triage(forms, chart, now):
    s = chart.scenario
    if s.name not in TRIAGE or s.encounter_class != "emer":
        return 0
    arrival, complaint, red, (e, v, m), grbs = TRIAGE[s.name]
    at = chart.start + timedelta(minutes=3)
    return save(
        forms["aiims-triage"],
        chart,
        {
            "Arrival mode": arrival,
            "Chief complaint": complaint,
            **chart.vitals(at),
            "GRBS": chart.reading(GLUCOSE, at) or grbs,
            **gcs(e, v, m),
            "Red criteria present": red,
            "Triage category": ZONE_COLOUR[s.location],
            "Zone allocated": s.location if "Zone" in s.location else "Red Zone",
            "Medico-legal case": s.facility == "trauma",
        },
        chart.nurse,
        at,
        now,
    )


def primary_survey(forms, chart, now):
    s = chart.scenario
    if s.name not in ATLS or s.facility != "trauma":
        return 0
    mech, airway, breathing, circulation, eye_v_m, pupils, exposure, efast, to = ATLS[
        s.name
    ]
    at = chart.start + timedelta(minutes=12)
    return save(
        forms["aiims-trauma-primary-survey"],
        chart,
        {
            "Mechanism of injury": mech,
            "Airway with C-spine protection": airway,
            "Breathing": breathing,
            "Circulation and haemorrhage control": circulation,
            **gcs(*eye_v_m),
            "Pupils": pupils,
            "Exposure findings": exposure,
            **chart.vitals(at),
            "eFAST": efast,
            "Disposition": to,
        },
        chart.doctor,
        at,
        now,
    )


def icu_reviews(forms, chart, now):
    s = chart.scenario
    if s.name not in ICU or not in_icu(s):
        return 0
    days = ICU[s.name]
    made = 0
    for day in range(s.day + 1):
        mode, (e, v, m), rass, feeding, plan = days[min(day, len(days) - 1)]
        at = morning(chart, day, 9, 30, now)
        ventilated = mode != "Room air"
        made += save(
            forms["aiims-icu-daily"],
            chart,
            {
                **chart.vitals(at),
                "FiO2": chart.reading(FIO2, at) or (None if ventilated else 21),
                "Ventilation mode": mode,
                "PEEP": chart.reading(PEEP, at) if ventilated else None,
                **gcs(e, v, m),
                "RASS": rass,
                "Feeding": feeding,
                "Analgesia adequate": True,
                "Sedation hold done": ventilated and day > 0,
                "DVT prophylaxis": not (s.name == "Mukesh" and day == 0),
                "Head of bed ≥ 30°": True,
                "Ulcer prophylaxis": True,
                "Glucose control (GRBS 140-180)": True,
                "Bowel care": day > 0,
                "Indwelling catheters reviewed": True,
                "De-escalation of antibiotics considered": day > 0,
                "Plan for the day": plan,
            },
            chart.doctor,
            at,
            now,
        )
    return made


def ward_round(forms, chart, now):
    s = chart.scenario
    if s.name not in WARD:
        return 0
    subjective, exam, plan, intake, output = WARD[s.name]
    at = morning(chart, s.day, 9, 0, now)
    return save(
        forms["aiims-ward-round"],
        chart,
        {
            "Subjective": subjective,
            **chart.vitals(at),
            "Intake (mL, last 24 h)": intake,
            "Output (mL, last 24 h)": output,
            "Examination": exam,
            "Plan": plan,
            "Consultant reviewed": True,
        },
        chart.doctor,
        at,
        now,
    )


def admission_diet(s):
    if s.code in {"420422005", "44054006"}:
        return "Diabetic"
    if in_icu(s) and s.name in ICU and ICU[s.name][0][0] != "Room air":
        return "NPO"
    if "Labour" in s.location or s.name == "Ram Niwas":
        return "Liquid"
    if "distress" in s.condition:
        return "NPO"
    return "Normal"


def fall_risk(s):
    if s.age >= ELDERLY_AGE:
        return "High (≥ 45)"
    if in_icu(s) or s.age >= OLDER_ADULT_AGE:
        return "Moderate (25-44)"
    return "Low (0-24)"


def pressure_risk(s):
    if in_icu(s):
        return "High (10-12)"
    if s.age >= ELDERLY_AGE:
        return "Mild (15-18)"
    return "No risk (19-23)"


def nursing_admission(forms, chart, now):
    s = chart.scenario
    if s.encounter_class != "imp":
        return 0
    at = chart.start + timedelta(minutes=40)
    return save(
        forms["aiims-nursing-admission"],
        chart,
        {
            **chart.vitals(at),
            "Weight": weight(s),
            "Morse fall risk": fall_risk(s),
            "Braden pressure-ulcer risk": pressure_risk(s),
            "Lines and drains": "Central line" if in_icu(s) else "Peripheral IV",
            "Diet ordered": admission_diet(s),
        },
        chart.nurse,
        at,
        now,
    )


def opd_record(forms, chart, now):
    s = chart.scenario
    if s.name not in OPD or s.encounter_class != "amb":
        return 0
    visit, history, past, kg, cm, exam, advice, next_in = OPD[s.name]
    at = chart.start + timedelta(minutes=15)
    vitals = chart.vitals(at)
    return save(
        forms["aiims-opd-case-record"],
        chart,
        {
            "Visit type": visit,
            "History of present illness": history,
            "Past history": past,
            "Weight": kg,
            "Height": cm,
            **{k: vitals.get(k) for k in ("Pulse", "Systolic BP", "Diastolic BP")},
            "SpO2": vitals.get("SpO2"),
            "General and systemic examination": exam,
            "Advice and follow-up": advice,
            "Next visit": (now + timedelta(days=next_in)).date().isoformat(),
        },
        chart.doctor,
        at,
        now,
    )


def eye_exam(forms, chart, now):
    s = chart.scenario
    if s.name not in EYE:
        return 0
    right, left, iop_r, iop_l, anterior, fundus, plan = EYE[s.name]
    return save(
        forms["aiims-eye-exam"],
        chart,
        {
            "Visual acuity, right eye (Snellen)": right,
            "Visual acuity, left eye (Snellen)": left,
            "IOP, right eye": iop_r,
            "IOP, left eye": iop_l,
            "Anterior segment": anterior,
            "Fundus": fundus,
            "Plan": plan,
        },
        chart.doctor,
        chart.start + timedelta(minutes=20),
        now,
    )


def chemo_cycle(forms, chart, now):
    s = chart.scenario
    if s.name not in CHEMO:
        return 0
    regimen, cycle, kg, cm, ecog, toxicity, next_in = CHEMO[s.name]
    return save(
        forms["aiims-chemo-cycle"],
        chart,
        {
            "Regimen": regimen,
            "Cycle number": cycle,
            "Weight": kg,
            "Height": cm,
            "Body surface area": round(math.sqrt(kg * cm / 3600), 2),
            "ECOG performance status": ecog,
            "Pre-chemo counts adequate (ANC ≥ 1500, platelets ≥ 100,000)": True,
            "Toxicities since last cycle (CTCAE grade)": toxicity,
            "Premedication given": True,
            "Next cycle due": (now + timedelta(days=next_in)).date().isoformat(),
        },
        chart.doctor,
        chart.start + timedelta(minutes=25),
        now,
    )


def antenatal_visit(forms, chart, now):
    s = chart.scenario
    if (s.name, s.facility) not in ANTENATAL:
        return 0
    gpla, weeks, kg, fundal, fhr, lie, hb, risk, plan = ANTENATAL[(s.name, s.facility)]
    at = chart.start + timedelta(minutes=20)
    lmp = chart.start.date() - timedelta(weeks=weeks)
    vitals = chart.vitals(at)
    return save(
        forms["aiims-antenatal-visit"],
        chart,
        {
            "Gravida / Para / Live / Abortion": gpla,
            "LMP": lmp.isoformat(),
            "EDD": (lmp + timedelta(days=280)).isoformat(),
            "Period of gestation (weeks)": weeks,
            "Weight": kg,
            "Systolic BP": vitals.get("Systolic BP"),
            "Diastolic BP": vitals.get("Diastolic BP"),
            "Fundal height": fundal,
            "Fetal heart rate": fhr,
            "Presentation": lie,
            "Haemoglobin": hb,
            "High-risk factors": risk,
            "Plan": plan,
        },
        chart.doctor,
        at,
        now,
    )


FILLERS = (
    triage,
    primary_survey,
    icu_reviews,
    ward_round,
    nursing_admission,
    opd_record,
    eye_exam,
    chemo_cycle,
    antenatal_visit,
)


def fill(now=None):
    """Write the filled-in forms for every detailed chart; return how many."""
    now = now or timezone.now()
    forms = {
        q.slug: q
        for q in Questionnaire.objects.filter(
            slug__startswith="aiims-", latest_revision__isnull=True
        )
    }
    return sum(filler(forms, chart, now) for chart in charts() for filler in FILLERS)

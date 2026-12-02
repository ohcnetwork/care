"""Bedside records for admitted patients, allergies and equipment on the wards."""

from datetime import datetime, timedelta

from care.fixtures.casebook import SNOMED, THERAPY_BY_CONDITION
from care.fixtures.clinical import coding, observation
from care.fixtures.diagnostics import LabKeys, _seed_order
from care.fixtures.network import site_for_encounter

# Substance, category, criticality and the reaction history recorded at registration.
ALLERGIES = (
    (
        "764146007",
        "Penicillin",
        "medication",
        "high",
        "Widespread itchy rash within an hour of a penicillin injection.",
    ),
    (
        "762952008",
        "Peanut",
        "food",
        "high",
        "Lip swelling and wheeze after eating peanuts.",
    ),
    (
        "387458008",
        "Aspirin",
        "medication",
        "high",
        "Wheeze and facial swelling after aspirin.",
    ),
    (
        "128488006",
        "House dust",
        "environment",
        "low",
        "Sneezing and itchy eyes with house dust.",
    ),
    (
        "387207008",
        "Ibuprofen",
        "medication",
        "low",
        "Stomach pain and hives after ibuprofen.",
    ),
    (
        "111088007",
        "Latex",
        "environment",
        "low",
        "Itchy hands after wearing latex gloves.",
    ),
    (
        "735029006",
        "Shellfish",
        "food",
        "low",
        "Hives and lip swelling after eating prawns.",
    ),
    (
        "387406002",
        "Sulfonamide",
        "medication",
        "low",
        "Itchy rash after a sulfonamide antibiotic.",
    ),
)
# Medicines a recorded allergy rules out. These charts receive a non-drug allergy.
CROSS_REACTIONS = {
    "764146007": {"amoxicillin", "amoxiclav", "ceftriaxone"},
    "387458008": {"aspirin", "ibuprofen"},
    "387207008": {"aspirin", "ibuprofen"},
}
SAFE_ALLERGY = ALLERGIES[3]

# Procedure performed during the stay, by admission diagnosis.
STAY_PROCEDURES = {
    "85189001": ("80146002", "Appendicectomy"),
    "401314000": ("415070008", "Percutaneous coronary intervention"),
    "72892002": ("177184002", "Normal delivery procedure"),
    "5913000": ("386649003", "Partial hip replacement by prosthesis"),
    "385093006": ("57485005", "Oxygen therapy"),
    "195951007": ("57485005", "Oxygen therapy"),
    "42343007": ("57485005", "Oxygen therapy"),
    "5505005": ("56251003", "Nebuliser therapy"),
    "195967001": ("56251003", "Nebuliser therapy"),
    "284549007": ("391906003", "Closure of skin by suture"),
    "449711005": ("182531007", "Dressing of wound"),
    "420422005": ("392231009", "Intravenous cannulation"),
    "38362002": ("392231009", "Intravenous cannulation"),
    "69776003": ("392231009", "Intravenous cannulation"),
    "36689008": ("392231009", "Intravenous cannulation"),
    "422504002": ("303653007", "CT of head"),
    "82271004": ("303653007", "CT of head"),
    "29857009": ("29303009", "Electrocardiographic procedure"),
    "49436004": ("29303009", "Electrocardiographic procedure"),
    "17329003": ("45036003", "Ultrasonography of abdomen"),
}
CONSENTED = {"80146002", "415070008", "177184002", "386649003"}

# Registered name, bedside label, asset prefix and the ward that holds it.
WARD_EQUIPMENT = (
    ("Multiparameter patient monitor", "bedside monitor", "MON", ("ICU", "CCU", "ED")),
    ("Volumetric infusion pump", "infusion pump", "PMP", ("ICU", "CCU")),
    ("Pulse oximeter", "pulse oximeter", "OXI", ("MMW", "FMW", "PED", "SPW", "MAT")),
)
MANUFACTURER = "Northlight Medical Systems"

VITALS = (
    ("pulse", "8867-4", "Heart rate", ("/min", "beats/min")),
    ("systolic", "8480-6", "Systolic blood pressure", ("mm[Hg]", "mmHg")),
    ("diastolic", "8462-4", "Diastolic blood pressure", ("mm[Hg]", "mmHg")),
    ("temperature", "8310-5", "Body temperature", ("Cel", "°C")),
    (
        "spo2",
        "59408-5",
        "Oxygen saturation in Arterial blood by Pulse oximetry",
        ("%", "%"),
    ),
    ("respiration", "9279-1", "Respiratory rate", ("/min", "breaths/min")),
)
OBSERVATION_INTERVAL_HOURS = 8


def _staff(base, encounter):
    site = site_for_encounter(base, encounter)
    doctor = base.staff[1 + 6 * site]
    if encounter.care_team_users:
        doctor = base.clinicians.get(encounter.care_team_users[0], doctor)
    return doctor, base.staff[2 + 6 * site]


def record_allergy(base, i, encounter, nurse, at):
    allergen = ALLERGIES[(i // 5) % len(ALLERGIES)]
    course = THERAPY_BY_CONDITION.get(base.conditions[i].code["code"])
    if course and course.stock in CROSS_REACTIONS.get(allergen[0], ()):
        allergen = SAFE_ALLERGY
    code, display, category, criticality, note = allergen
    row = base.put(
        "emr.AllergyIntolerance",
        f"allergy-{i}",
        patient=encounter.patient,
        encounter=encounter,
        code=coding(SNOMED, code, display),
        category=category,
        criticality=criticality,
        clinical_status="active",
        verification_status="confirmed",
        allergy_intolerance_type="allergy",
        recorded_date=at,
        onset={},
        note=note,
        created_by=nurse,
        updated_by=nurse,
    )
    base.stamp(row, at)


def ward_observations(base, i, encounter, stay, start, end, nurse):
    """Chart observations each shift, settling towards normal as the stay progresses."""
    case = stay.diagnosis
    recovery = timedelta(days=max(stay.days, 1.5))
    moment, round_number = start + timedelta(hours=2), 0
    while moment <= end:
        remaining = max(0.0, 1 - (moment - start) / recovery)
        wobble = (i + round_number * 3) % 5 - 2
        values = {
            "pulse": 72 + (i * 7) % 12 + case.pulse * remaining + wobble,
            "systolic": 118 + (i % 17) + wobble * 2,
            "diastolic": 74 + (i % 9) + wobble,
            "temperature": 36.7 + (case.temperature - 36.7) * remaining + wobble / 20,
            "spo2": min(99, 98 - (98 - case.oxygen) * remaining),
            "respiration": 16 + (case.breaths - 16) * remaining + wobble / 2,
        }
        for suffix, code, display, units in VITALS:
            value = values[suffix]
            observation(
                base,
                i,
                f"ward-{round_number}-{suffix}",
                moment,
                round(value, 1) if suffix == "temperature" else round(value),
                code,
                display,
                units,
                nurse,
            )
        moment += timedelta(hours=OBSERVATION_INTERVAL_HOURS)
        round_number += 1


def ward_notes(base, i, encounter, stay, start, end, doctor, nurse):
    thread = base.put(
        "emr.NoteThread",
        f"ward-notes-{i}",
        thread_type="patient",
        patient=encounter.patient,
        encounter=encounter,
        title="Ward round notes",
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(thread, start + timedelta(minutes=40))
    entries = [
        (
            start + timedelta(minutes=45),
            doctor,
            f"Admission note. {stay.diagnosis.note}",
        )
    ]
    entries.append(
        (
            start + timedelta(hours=1, minutes=30),
            nurse,
            "Settled in the bed. Identity band checked, allergies confirmed and call bell explained.",
        )
    )
    for day, text in enumerate(stay.progress, start=1):
        at = (start + timedelta(days=day)).replace(hour=9, minute=10 + i % 40)
        if at <= end:
            entries.append((at, doctor, f"Day {day + 1}. {text}"))
    for order, (at, author, text) in enumerate(entries):
        message = base.put(
            "emr.NoteMessage",
            f"ward-note-{i}-{order}",
            thread=thread,
            message=text,
            created_by=author,
            updated_by=author,
        )
        base.stamp(message, at)


def stay_procedure(base, i, encounter, stay, start, doctor):
    procedure = STAY_PROCEDURES.get(stay.diagnosis.code)
    if not procedure:
        return
    code, display = procedure
    at = start + timedelta(hours=1 if stay.days < 1 else 3)
    row = base.put(
        "emr.Procedure",
        f"stay-procedure-{i}",
        patient=encounter.patient,
        encounter=encounter,
        status="completed",
        is_primary_source=True,
        recorded_date=at + timedelta(minutes=40),
        occurrence={"occurrence_datetime": at.isoformat()},
        code=coding(SNOMED, code, display),
        body_site=[coding(SNOMED, stay.diagnosis.site_code, stay.diagnosis.site)],
        outcome="successful",
        note=f"{display} completed without immediate complication.",
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(row, at + timedelta(minutes=40))
    if code not in CONSENTED:
        return
    signed = at - timedelta(minutes=30)
    consent = base.put(
        "emr.Consent",
        f"stay-consent-{i}",
        encounter=encounter,
        status="active",
        category="treatment",
        date=signed,
        period={"start": signed.isoformat()},
        decision="permit",
        verification_details=[
            {
                "verified": True,
                "verified_by": str(doctor.external_id),
                "verification_date": signed.isoformat(),
                "verification_type": "validation",
                "note": "Procedure, risks and alternatives explained in Malayalam. Patient signed.",
            }
        ],
        note=f"Informed consent for {display.lower()}.",
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(consent, signed)


def daily_results(base, i, encounter, stay, start, end):
    if not stay.trend:
        return
    test, code, values = stay.trend
    main_test = base.service_requests[i].activity_definition_id
    study = base.lab_catalogue[encounter.facility_id][test]
    for day, value in enumerate(values):
        at = (start + timedelta(days=day)).replace(hour=6, minute=15 + i % 30)
        # The admission order already carries the first value of its own test.
        if day == 0 and study.activity.pk == main_test:
            continue
        if at < start:
            at = start + timedelta(minutes=50)
        if at > end:
            break
        key = f"stay-lab-{i}-{day}"
        _seed_order(
            base,
            encounter,
            study,
            LabKeys(
                key,
                f"{key}-specimen",
                f"{key}-report",
                f"{key}-reading",
                f"{key}-preliminary",
            ),
            "final",
            i + day,
            f"Day {day + 1} monitoring on the ward.",
            at,
            overrides={code: value},
        )


def place_equipment(base):
    """Give monitored units their bedside devices and attach them to occupied beds."""
    for site, facility in enumerate(base.facilities):
        counter = 0
        for label, bedside, prefix, wards in WARD_EQUIPMENT:
            for ward in wards:
                beds, team = base.wards[site].get(ward, ((), None))
                for bed in beds:
                    counter += 1
                    encounter = bed.current_encounter
                    since = base.at - timedelta(days=120)
                    device, created = base.put_with_status(
                        "emr.Device",
                        f"ward-device-{site}-{prefix}-{bed.name}",
                        facility=facility,
                        registered_name=label,
                        user_friendly_name=f"{bed.name} {bedside}",
                        identifier=f"{('EKM', 'KKD', 'MTY')[site]}-{prefix}-{counter:03}",
                        serial_number=f"SIM-{prefix}-{site + 1}{counter:04}",
                        manufacturer=MANUFACTURER,
                        model_number=f"NL-{prefix}-200",
                        managing_organization=team,
                        initial_fields={
                            "status": "active",
                            "availability_status": "available",
                            "current_location": bed,
                            "current_encounter": encounter,
                        },
                    )
                    if not created:
                        continue
                    base.put(
                        "emr.DeviceLocationHistory",
                        f"ward-device-location-{site}-{prefix}-{bed.name}",
                        device=device,
                        location=bed,
                        start=since,
                    )
                    if encounter:
                        base.put(
                            "emr.DeviceEncounterHistory",
                            f"ward-device-encounter-{site}-{prefix}-{bed.name}",
                            device=device,
                            encounter=encounter,
                            start=datetime.fromisoformat(encounter.period["start"]),
                        )


def load_bedside_records(base):
    for i, encounter in enumerate(base.encounters):
        doctor, nurse = _staff(base, encounter)
        start = datetime.fromisoformat(encounter.period["start"])
        if i % 5 == 3:  # noqa: PLR2004 -- one chart in five has a recorded allergy.
            record_allergy(base, i, encounter, nurse, start + timedelta(minutes=6))
        if not base.stays[i]:
            continue
        stay = base.stays[i][0]
        end = encounter.period.get("end")
        end = datetime.fromisoformat(end) if end else base.at
        ward_observations(base, i, encounter, stay, start, end, nurse)
        ward_notes(base, i, encounter, stay, start, end, doctor, nurse)
        stay_procedure(base, i, encounter, stay, start, doctor)
        daily_results(base, i, encounter, stay, start, end)
    place_equipment(base)

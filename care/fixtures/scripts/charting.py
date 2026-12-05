"""Bedside records for admitted patients, allergies and equipment on the wards."""

from datetime import datetime, timedelta

from care.fixtures.scripts.casebook import KETOACIDOSIS, SNOMED, THERAPY_BY_CONDITION
from care.fixtures.scripts.clinical import (
    VITALS,
    age_at,
    coding,
    observation,
    vital_signs,
)
from care.fixtures.scripts.diagnostics import LabKeys, _seed_order
from care.fixtures.scripts.network import attending_clinician, site_for_encounter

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
    "5505005": ("699463009", "Intermittent pulse oximetry"),
    "195967001": ("56251003", "Nebuliser therapy"),
    "284549007": ("391906003", "Closure of skin by suture"),
    "449711005": ("182531007", "Dressing of wound"),
    "420422005": ("392231009", "Intravenous cannulation"),
    "38362002": ("392231009", "Intravenous cannulation"),
    "69776003": ("392231009", "Intravenous cannulation"),
    "36689008": ("392231009", "Intravenous cannulation"),
    "422504002": ("303653007", "CT of head"),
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

OBSERVATION_INTERVAL = {
    "ED": timedelta(minutes=30),
    "ICU": timedelta(hours=1),
    "CCU": timedelta(hours=2),
    "OBS": timedelta(hours=1),
}
# First-day bedside meter readings during treatment, at two-hour intervals.
DKA_CAPILLARY_GLUCOSE = (
    482,
    374,
    282,
    235,
    208,
    197,
    202,
    186,
    196,
    205,
    191,
    204,
    210,
)


def _staff(base, encounter):
    site = site_for_encounter(base, encounter)
    return attending_clinician(base, encounter), base.staff[2 + 6 * site]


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
    age = age_at(encounter.patient, start.date())
    recovery = timedelta(days=max(stay.days, 1.5))
    interval = OBSERVATION_INTERVAL.get(stay.ward, timedelta(hours=8))
    moment = start + min(interval, timedelta(hours=2))
    round_number = 0
    while moment <= end:
        remaining = max(0.0, 1 - (moment - start) / recovery)
        wobble = (i + round_number * 3) % 5 - 2
        values = vital_signs(
            i, age, stay.diagnosis, remaining=remaining, variation=wobble
        )
        for suffix, code, display, units in VITALS:
            observation(
                base,
                i,
                f"ward-{round_number}-{suffix}",
                moment,
                values[suffix],
                code,
                display,
                units,
                nurse,
            )
        moment += interval
        round_number += 1
    if stay.diagnosis == KETOACIDOSIS:
        for index, glucose in enumerate(DKA_CAPILLARY_GLUCOSE):
            at = start + timedelta(hours=2 * index, minutes=5)
            if at > end:
                break
            observation(
                base,
                i,
                f"bedside-glucose-{index}",
                at,
                glucose,
                "41653-7",
                "Glucose [Mass/volume] in Capillary blood by Glucometer",
                ("mg/dL", "mg/dL"),
                nurse,
                category=("laboratory", "Laboratory"),
            )


def ward_notes(base, i, encounter, stay, start, end, doctor, nurse):
    if start + timedelta(minutes=45) > end:
        return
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
            "Identity band checked with parent. Feeding and fluid intake reviewed."
            if stay.diagnosis.paediatric
            and age_at(encounter.patient, start.date()) < 18  # noqa: PLR2004
            else "Settled in the bed. Identity band checked, allergies confirmed and call bell explained.",
        )
    )
    for day, text in enumerate(stay.progress, start=1):
        at = (start + timedelta(days=day)).replace(hour=9, minute=10 + i % 40)
        if at <= end:
            entries.append((at, doctor, f"Day {day + 1}. {text}"))
    for order, (at, author, text) in enumerate(entries):
        if at > end:
            continue
        message = base.put(
            "emr.NoteMessage",
            f"ward-note-{i}-{order}",
            thread=thread,
            message=text,
            created_by=author,
            updated_by=author,
        )
        base.stamp(message, at)


def stay_procedure(base, i, encounter, stay, start, end, doctor):
    procedure = STAY_PROCEDURES.get(stay.diagnosis.code)
    if not procedure:
        return
    code, display = procedure
    if code == "303653007":  # Admission stroke imaging before antiplatelet treatment.
        at = start + timedelta(minutes=10)
    else:
        at = start + timedelta(hours=1 if stay.days < 1 else 3)
    if at > end:
        return
    recorded = min(at + timedelta(minutes=40), end)
    row = base.put(
        "emr.Procedure",
        f"stay-procedure-{i}",
        patient=encounter.patient,
        encounter=encounter,
        status="completed",
        is_primary_source=True,
        recorded_date=recorded,
        occurrence={"occurrence_datetime": at.isoformat()},
        code=coding(SNOMED, code, display),
        outcome="successful",
        note=(
            "CT head showed no intracranial haemorrhage."
            if code == "303653007"
            else f"{display} completed without immediate complication."
        ),
        created_by=doctor,
        updated_by=doctor,
    )
    base.stamp(row, recorded)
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
    main_order = base.service_requests[i]
    study = base.lab_catalogue[encounter.facility_id][test]
    for day, value in enumerate(values):
        at = (start + timedelta(days=day)).replace(hour=6, minute=15 + i % 30)
        # The admission order already carries the first value of its own test.
        if (
            day == 0
            and main_order
            and study.activity.pk == main_order.activity_definition_id
        ):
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
            end=end,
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
        end = encounter.period.get("end")
        end = datetime.fromisoformat(end) if end else base.at
        if i % 5 == 3 and start + timedelta(minutes=6) <= end:  # noqa: PLR2004 -- one chart in five has a recorded allergy.
            record_allergy(base, i, encounter, nurse, start + timedelta(minutes=6))
        if not base.stays[i]:
            continue
        stay = base.stays[i][0]
        ward_observations(base, i, encounter, stay, start, end, nurse)
        ward_notes(base, i, encounter, stay, start, end, doctor, nurse)
        stay_procedure(base, i, encounter, stay, start, end, doctor)
        daily_results(base, i, encounter, stay, start, end)
    place_equipment(base)

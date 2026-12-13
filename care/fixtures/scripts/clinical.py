from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from care.emr.api.viewsets.referral import prepare_referral_questionnaire_response
from care.emr.models.referral import ReferralAvailabilityQuestionnaire
from care.fixtures.scripts.casebook import (
    PAEDIATRIC,
    PRE_ECLAMPSIA,
    PRESENTATIONS,
    stay_for,
)
from care.fixtures.scripts.network import attending_clinician, site_for_encounter

ACTIVE_CASES = range(18)
ADULT_AGE = 18

SNOMED = "http://snomed.info/sct"
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
# Alternating female and male given names. Index parity matches the chart's gender.
FIRST = (
    "Maya",
    "Arun",
    "Diya",
    "Rajesh",
    "Leela",
    "Faisal",
    "Anitha",
    "Anoop",
    "Sreelakshmi",
    "Vishnu",
    "Shreya",
    "Shibu",
    "Aswathy",
    "Ravi",
    "Meera",
    "Biju",
    "Lakshmi",
    "Sajan",
    "Nila",
    "Arjun",
    "Shahana",
    "Rahul",
    "Veena",
    "Jayan",
    "Gayathri",
    "Nikhil",
    "Riya",
    "Hari",
    "Priya",
    "Thomas",
)
LAST = (
    "Nair",
    "Menon",
    "Das",
    "Varghese",
    "Kurup",
    "Panicker",
    "George",
    "Paul",
    "Mathew",
    "Roy",
    "Nambiar",
    "Rajan",
    "Iyer",
    "Pillai",
    "Joshi",
    "Prasad",
    "Kumar",
    "Abraham",
    "Babu",
    "Koshy",
)
CHILD_FIRST = ("Ammu", "Adhil", "Diya", "Eshan", "Nandana", "Joel", "Ameya", "Rithvik")
# House name, locality and its PIN code within Kochi.
LOCALITIES = (
    ("Kadavanthra", 682020),
    ("Kaloor", 682017),
    ("Edappally", 682024),
    ("Palarivattom", 682025),
    ("Vyttila", 682019),
    ("Kakkanad", 682030),
    ("Thrippunithura", 682301),
    ("Thevara", 682013),
    ("Mattancherry", 682002),
    ("Aluva", 683101),
    ("Kalamassery", 683104),
    ("Maradu", 682304),
)
HOUSES = (
    "Thekkedath House",
    "Puthenpurayil",
    "Kizhakkekara House",
    "Sreenilayam",
    "Rose Villa",
    "Kandathil House",
    "Shanthi Bhavan",
    "Palathinkal",
    "Chirayil House",
    "Lakshmi Nivas",
)
STREETS = ("Temple Road", "Church Lane", "Canal Road", "Market Road", "School Lane")
VACCINE = {
    "system": "http://hl7.org/fhir/sid/cvx",
    "code": "140",
    "display": "Influenza, seasonal, injectable, preservative free",
}


def coding(system, code, display):
    return {"system": system, "code": code, "display": display}


def team_member(user):
    return {
        "user_id": user.pk,
        "role": coding(SNOMED, "158965000", "Medical practitioner"),
    }


def observation(
    ctx,
    idx,
    suffix,
    moment,
    value,
    code,
    display,
    units,
    author,
    *,
    category=("vital-signs", "Vital Signs"),
):
    patient, encounter = ctx.patients[idx], ctx.encounters[idx]
    row = ctx.put(
        "emr.Observation",
        f"{idx}-{suffix}",
        patient=patient,
        encounter=encounter,
        status="final",
        value_type="quantity",
        value={"value": str(value), "unit": coding(UCUM, *units)},
        subject_type="encounter",
        subject_id=encounter.external_id,
        effective_datetime=moment,
        main_code=coding(LOINC, code, display),
        category=coding(
            "http://terminology.hl7.org/CodeSystem/observation-category",
            *category,
        ),
        performer={"type": "user", "id": str(author.external_id)},
        data_entered_by=author,
        created_by=author,
        updated_by=author,
        note="",
    )
    ctx.stamp(row, moment)
    return row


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


def body_measurements(i, age, male):
    """Plausible height in centimetres and weight in kilograms for the chart's age."""
    if age < ADULT_AGE:
        height = 76 + 6.2 * max(age - 1, 0) + (i % 5)
        return round(height), round(8.5 + 2.4 * age + (i % 4) * 0.7, 1)
    height = 150 + (i * 7) % 16 + (10 if male else 0)
    body_mass_index = 20 + (i * 3) % 11
    return height, round(body_mass_index * (height / 100) ** 2, 1)


def age_at(patient, day):
    born = patient.date_of_birth or date(patient.year_of_birth or 1980, 1, 1)
    return relativedelta(day, born).years


# Resting heart rate, systolic/diastolic pressure and respiratory rate by age.
# Triage and ward charts use the same baseline as the acute illness settles.
RESTING_VITALS = (
    (2, 118, 89, 53, 30),
    (5, 102, 94, 57, 24),
    (12, 85, 101, 63, 20),
    (18, 74, 110, 67, 17),
)


def vital_signs(i, age, case=None, *, remaining=1, variation=0):
    pulse, systolic, diastolic, breaths = next(
        (values for limit, *values in RESTING_VITALS if age < limit),
        (72, 117, 73, 16),
    )
    pulse += i % 9
    systolic += i % 11
    diastolic += i % 7
    temperature, spo2 = 36.7, 98
    if case:
        pulse += case.pulse * remaining
        breaths += max(0, case.breaths - breaths) * remaining
        temperature += (case.temperature - temperature) * remaining
        spo2 += (case.oxygen - spo2) * remaining
        if case == PRE_ECLAMPSIA:
            systolic += (152 - systolic) * remaining
            diastolic += (98 - diastolic) * remaining
    return {
        "pulse": round(pulse + variation),
        "systolic": round(systolic + variation * 2),
        "diastolic": round(diastolic + variation),
        "respiration": round(breaths + variation / 2),
        "temperature": round(temperature + variation / 10, 1),
        "spo2": round(spo2),
    }


def triage_vitals(ctx, i, moment, case, patient, nurse):
    age = age_at(patient, moment.date())
    values = vital_signs(i, age, case)
    height, weight = body_measurements(i, age, patient.gender == "male")
    values.update(height=height, weight=weight)
    readings = {}
    for suffix, code, display, units in (
        *VITALS,
        ("height", "8302-2", "Body height", ("cm", "cm")),
        ("weight", "29463-7", "Body weight", ("kg", "kg")),
    ):
        readings[suffix] = observation(
            ctx, i, suffix, moment, values[suffix], code, display, units, nurse
        )
    return readings


def visit_start(encounter):
    if start := encounter.period.get("start"):
        return datetime.fromisoformat(start)
    # CARE also accepts periods with only an end. Preserve that discharge bound.
    start = encounter.created_date
    if end := encounter.period.get("end"):
        start = min(start, datetime.fromisoformat(end))
    encounter.period = {**encounter.period, "start": start.isoformat()}
    encounter.save(update_fields=["period"])
    return start


def demographics(ctx, i, stay):
    """Name, gender and date of birth. Admissions can require an age or gender."""
    gender = "male" if i % 2 else "female"
    if stay:
        gender = stay.gender or {"MMW": "male", "FMW": "female"}.get(stay.ward, gender)
    age = stay.age if stay else None
    if not stay and i >= ACTIVE_CASES.stop and (i + i // 9) % 9 == 4:  # noqa: PLR2004 -- rotate paediatric visits across sites.
        age = 2 + (i * 5) % 13
    if i == 0:
        born = date(ctx.at.year - 44, 4, 18)
    elif age is None:
        born = date(ctx.at.year - 20 - (11 * i) % 61, 1 + i % 12, 1 + i % 27)
    else:
        born = ctx.at.date() - timedelta(days=age * 365 + 40 + (i * 37) % 280)
    names = CHILD_FIRST if age is not None and age < ADULT_AGE else FIRST
    first = names[2 * ((i // 2) % (len(names) // 2)) + int(gender == "male")]
    return f"{first} {LAST[(i // 30 + (i % 30) * 7) % 20]}", gender, born


def case_for(i, stay, born, today):
    if stay:
        return stay.diagnosis
    if relativedelta(today, born).years < ADULT_AGE:
        return PAEDIATRIC[i % len(PAEDIATRIC)]
    if i < ACTIVE_CASES.stop:
        return PRESENTATIONS[i % 6]
    # Shift the rotation each cycle so all sites see the full outpatient mix.
    return PRESENTATIONS[(i + i // len(PRESENTATIONS)) % len(PRESENTATIONS)]


def stay_period(ctx, i, stay, current):
    if current:
        start = ctx.at - timedelta(days=stay.days, minutes=(i * 11) % 90)
        if stay.days >= 1:
            start -= timedelta(hours=(i * 5) % 9)
        return start, None
    end = ctx.at - timedelta(days=2 + (i * 13) % 60, hours=(i * 3) % 5)
    return end - timedelta(days=stay.days, hours=(i * 5) % 9), end


def assign_bed(ctx, i, encounter, bed, start, end):
    ctx.put(
        "emr.FacilityLocationEncounter",
        f"bed-assignment-{i}",
        encounter=encounter,
        location=bed,
        status="completed" if end else "active",
        start_datetime=start,
        end_datetime=end,
    )
    if end:
        return
    ctx.new_admission_beds.remove(bed.pk)
    encounter.current_location = bed
    encounter.save(update_fields=["current_location"])
    bed.current_encounter = encounter
    bed.system_availability_status = "reserved"
    bed.operational_status = "O"
    bed.save(
        update_fields=[
            "current_encounter",
            "system_availability_status",
            "operational_status",
        ]
    )


def seed_visit(ctx, i, fi, clinician, nurse):
    facility, teams = ctx.facilities[fi], ctx.teams[fi]
    stay, current = stay_for(i, fi)
    name, gender, dob = demographics(ctx, i, stay)
    locality, pincode = LOCALITIES[(i * 5 + fi) % len(LOCALITIES)]
    patient, new_patient = ctx.put_with_status(
        "emr.Patient",
        f"patient-{i}",
        initial_fields={
            "name": name,
            "gender": gender,
            "date_of_birth": dob,
            "year_of_birth": dob.year,
            "blood_group": ("O_positive", "A_positive", "B_positive", "AB_negative")[
                i % 4
            ],
            "phone_number": f"+447700900{i:03}",
            "geo_organization": ctx.geo,
            "address": f"{HOUSES[i % len(HOUSES)]}, {STREETS[(i // 3) % len(STREETS)]}, {locality}, Kochi, Ernakulam, Kerala",
            "pincode": pincode,
        },
        created_by=clinician,
        updated_by=nurse,
    )
    # Simulate recent encounters alongside the past three months. Keep appointments on the show date.
    active = current or (i in ACTIVE_CASES and not stay)
    if stay:
        start, end = stay_period(ctx, i, stay, current)
    else:
        start = ctx.at - timedelta(
            days=(1 if active else 2 + (i * 13) % 88), minutes=(i * 11) % 90
        )
        end = None if active else start + timedelta(hours=3)
    state = "in_progress" if active else "completed"
    timeline = [{"status": "in_progress", "moved_at": start.isoformat()}]
    if end:
        timeline.append({"status": "completed", "moved_at": end.isoformat()})
    admission = {}
    if stay:
        admission = {
            "hospitalization": {
                "re_admission": False,
                "admit_source": stay.source,
                "diet_preference": stay.diet,
                "discharge_disposition": "home" if end else None,
            },
            "discharge_summary_advice": stay.advice if end else None,
        }
    routine = "urgent" if i % 13 == 2 else "routine"  # noqa: PLR2004 -- one urgent visit in each group of thirteen.
    beds, ward_team = ctx.wards[fi][stay.ward] if stay else ([], teams[0])
    team = ward_team
    if stay and stay.ward in {"SUR", "SPW"}:
        # Shared beds take admissions from several treating services.
        service = {
            "85189001": "General Surgery",
            "5913000": "Orthopedics",
            "422504002": "Neurology",
            "42343007": "Cardiology",
        }.get(stay.diagnosis.code, "General Medicine")
        team = ctx.departments[fi][service]
    consultant = ctx.specialists[fi].get(team.name, clinician) if stay else clinician
    encounter, created = ctx.put_with_status(
        "emr.Encounter",
        f"encounter-{i}",
        patient=patient,
        facility=facility,
        priority=stay.priority if stay else routine,
        care_team=[team_member(consultant)],
        external_identifier=f"VIS-{i + 1:04}",
        initial_fields={
            "status": state,
            "encounter_class": stay.kind if stay else "amb",
            "period": {
                "start": start.isoformat(),
                "end": end.isoformat() if end else None,
            },
            "status_history": {"history": timeline},
            **admission,
        },
        created_by=nurse,
        updated_by=clinician,
    )
    ctx.put(
        "emr.EncounterOrganization",
        f"enc-team-{i}",
        encounter=encounter,
        organization=team,
    )
    # Bed placements belong to the running workflow after the first admission.
    # Only rows created together in this transaction are eligible. A replay or an
    # existing, occupied bed cannot reopen a completed association or displace its occupant.
    if created and stay:
        free = [bed for bed in beds if bed.pk in ctx.new_admission_beds]
        if end and beds:
            assign_bed(ctx, i, encounter, beds[i % len(beds)], start, end)
        elif free:
            assign_bed(ctx, i, encounter, free[0], start, None)
    if new_patient:
        ctx.stamp(patient, start - timedelta(days=40 + i % 100))
    if created:
        ctx.stamp(encounter, start)
    return patient, encounter, visit_start(encounter)


def primary_visits(ctx, identifiers):
    # The first three charts deliberately introduce one patient at each hospital.
    # The ten pairs from the original loader follow them in the recorded bootstrap order.
    anchored_visits = dict(enumerate(ctx.anchors["visits"], start=len(ctx.facilities)))
    for i in range(ctx.population):
        original = anchored_visits.get(i)
        fi = (
            site_for_encounter(ctx, original[1])
            if original
            else i % len(ctx.facilities)
        )
        facility, locations = ctx.facilities[fi], ctx.locations[fi]
        clinician, nurse = ctx.staff[1 + 6 * fi], ctx.staff[2 + 6 * fi]
        if original:
            patient, encounter = original
            start = visit_start(encounter)
        else:
            patient, encounter, start = seed_visit(ctx, i, fi, clinician, nurse)
        stay, current = (None, False) if original else stay_for(i, fi)
        born = patient.date_of_birth or date(patient.year_of_birth or 1980, 1, 1)
        ctx.stays.append((stay, current) if stay else None)
        ctx.cases.append(case_for(i, stay, born, start.date()))
        ctx.patients.append(patient)
        ctx.encounters.append(encounter)
        ctx.put(
            "emr.PatientIdentifier",
            f"mrn-{i}",
            facility=facility,
            patient=patient,
            config=identifiers[fi],
            value=f"CG-{i + 1:05}",
        )
        patient.build_facility_identifiers(facility.pk)
        patient.save(update_fields=["facility_identifiers"])
        clinician = attending_clinician(ctx, encounter)
        yield i, patient, encounter, start, locations, clinician, nurse


def seed_clinical(ctx):
    for fi, facility in enumerate(ctx.facilities):
        ctx.put(
            "emr.ImmunizationPolicy",
            f"policy-{fi}",
            facility=facility,
            name="Seasonal immunization review",
            description="Seasonal influenza recall at adult chronic-care visits.",
            policy_template={
                "is_group": True,
                "description": "Seasonal review",
                "children": [
                    {
                        "is_group": False,
                        "description": "Influenza vaccination",
                        "dose_number": "1",
                        "earliest_date": 0,
                        "due_date": 7,
                        "overdue_date": 21,
                        "codes": [VACCINE],
                    }
                ],
            },
        )
    identifiers = [
        ctx.put(
            "emr.PatientIdentifierConfig",
            f"mrn-{fi}",
            facility=fac,
            status="active",
            config={
                "use": "official",
                "system": "https://care31.example.invalid/mrn",
                "display": "Medical record number",
                "description": "Demonstration record number",
                "unique": True,
                "required": False,
                "regex": "^CG-[0-9]{5}$",
                "retrieve_config": {"retrieve_partial_search": True},
            },
        )
        for fi, fac in enumerate(ctx.facilities)
    ]
    for i, patient, encounter, start, locations, clinician, nurse in primary_visits(
        ctx, identifiers
    ):
        facility = encounter.facility
        active = encounter.status == "in_progress"
        end = encounter.period.get("end")
        end = datetime.fromisoformat(end) if end else None
        case = ctx.cases[i]
        cond_code, label, site_code, site, note = case[:5]
        onset = case.onset or ("Established before this visit" if case.chronic else "")
        resolved = bool(
            ctx.stays[i]
            and ctx.stays[i][0].advice
            and case.code
            in {
                "385093006",
                "38362002",
                "85189001",
                "72892002",
                "449711005",
                "5505005",
                "420422005",
                "36689008",
            }
        )
        condition = ctx.put(
            "emr.Condition",
            f"condition-{i}",
            patient=patient,
            encounter=encounter,
            clinical_status="resolved" if resolved else "active",
            verification_status="confirmed",
            category="chronic_condition" if case.chronic else "encounter_diagnosis",
            severity=case.severity,
            onset={"onset_string": onset} if onset else {},
            recorded_date=start,
            code=coding(SNOMED, cond_code, label),
            body_site=coding(SNOMED, site_code, site),
            initial_fields={"note": note},
            created_by=clinician,
            updated_by=clinician,
        )
        documented = start + timedelta(minutes=10)
        ctx.stamp(condition, min(documented, end) if end else documented)
        ctx.conditions.append(condition)
        if end and start + timedelta(minutes=3) > end:
            ctx.first_vitals.append(None)
            continue
        vitals = triage_vitals(
            ctx, i, start + timedelta(minutes=3), case, patient, nurse
        )
        ctx.first_vitals.append(vitals["pulse"])
        if end and start + timedelta(minutes=20) > end:
            continue
        recorded = start + timedelta(minutes=25)
        recorded = min(recorded, end) if end else recorded
        proc = ctx.put(
            "emr.Procedure",
            f"procedure-{i}",
            patient=patient,
            encounter=encounter,
            status="completed",
            is_primary_source=True,
            recorded_date=recorded,
            occurrence={
                "occurrence_datetime": (start + timedelta(minutes=20)).isoformat()
            },
            code=coding(SNOMED, "5880005", "Physical examination procedure"),
            body_site=[coding(SNOMED, site_code, site)],
            note=note,
            created_by=clinician,
            updated_by=clinician,
        )
        ctx.stamp(proc, recorded)
        alert = None
        if i == 0:
            alert = (
                "CAREGAP",
                "low",
                "condition",
                condition,
                "Physiotherapy assessment requested for persistent mobility limitation.",
            )
        elif case == PRE_ECLAMPSIA:
            alert = (
                "OBSA",
                "moderate",
                "observation",
                vitals["systolic"],
                "Obstetric team reviewed the raised admission blood pressure and arranged repeat measurements.",
            )
        elif case.oxygen <= 93:  # noqa: PLR2004 -- respiratory illness with low oxygen saturation.
            alert = (
                "OBSA",
                "moderate",
                "observation",
                vitals["spo2"],
                "Breathing and oxygen requirements reassessed at the bedside.",
            )
        if alert and (not end or start + timedelta(minutes=26) <= end):
            category, severity, resource_type, resource, mitigation_note = alert
            issue = ctx.put(
                "emr.DetectedIssue",
                f"issue-{i}",
                patient=patient,
                encounter=encounter,
                status="active" if active else "inactive",
                severity=severity,
                category=category,
                created_by=nurse,
                updated_by=clinician,
            )
            ctx.stamp(issue, start + timedelta(minutes=26))
            ctx.put(
                "emr.DetectedIssueResource",
                f"issue-obs-{i}",
                detected_issue=issue,
                resource_type=resource_type,
                resource_id=resource.external_id,
            )
            if not end or start + timedelta(minutes=33) <= end:
                mitigation = ctx.put(
                    "emr.DetectedIssueMitigation",
                    f"mitigation-{i}",
                    detected_issue=issue,
                    note=mitigation_note,
                    created_by=clinician,
                    updated_by=clinician,
                )
                ctx.stamp(mitigation, start + timedelta(minutes=33))
        # The facility's adult recall programme is offered at stable chronic-care visits.
        if (
            not ctx.stays[i]
            and case.chronic
            and age_at(patient, start.date()) >= ADULT_AGE
        ):
            completed = i % 2 == 0 and (not end or start + timedelta(minutes=32) <= end)
            group = ctx.put(
                "emr.ImmunizationRecommendation",
                f"group-{i}",
                patient=patient,
                encounter=encounter,
                is_group=True,
                forecast_status="complete" if completed else "due",
                description="Seasonal review",
            )
            rec = ctx.put(
                "emr.ImmunizationRecommendation",
                f"rec-{i}",
                patient=patient,
                encounter=encounter,
                is_group=False,
                parent=group,
                forecast_status="complete" if completed else "due",
                description="Influenza vaccination",
                dose_number="1",
                codes=[VACCINE],
                earliest_date=start.date(),
                due_date=(start + timedelta(days=7)).date(),
                overdue_date=(start + timedelta(days=21)).date(),
            )
            for row in (group, rec):
                ctx.stamp(row, start)
            if completed:
                immun = ctx.put(
                    "emr.Immunization",
                    f"immun-{i}",
                    patient=patient,
                    encounter=encounter,
                    facility=facility,
                    status="completed",
                    code=VACCINE,
                    primary_source=True,
                    recommendation=rec,
                    administered_by=nurse,
                    location=locations[0],
                    occurrence=start + timedelta(minutes=32),
                    note="Seasonal influenza vaccination given during the outpatient review.",
                    created_by=nurse,
                    updated_by=nurse,
                )
                ctx.stamp(immun, start + timedelta(minutes=32))


def _referral_destination(ctx, i, site, case, report):
    if i % 2 and report and report.status != "registered":
        dest = 0 if site == 1 else 1
        return (
            dest,
            ctx.staff[1 + 6 * dest],
            True,
            f"{report.code['display']} result review",
        )
    specialty_by_condition = {
        "30989003": "Orthopedics",  # Knee pain
        "247373008": "Orthopedics",  # Wrist pain
        "279039007": "Orthopedics",  # Low back pain
        "239873007": "Orthopedics",  # Knee osteoarthritis
        "37796009": "Neurology",  # Migraine
        "38341003": "Cardiology",  # Hypertension
        "55822004": "Cardiology",  # Hyperlipidaemia
    }
    specialty = specialty_by_condition.get(case.code)
    for dest in (1, 0):
        if dest != site and specialty in ctx.specialists[dest]:
            return dest, ctx.specialists[dest][specialty], False, case.referral
    return None


def _referral_offers(ctx):
    offers = []
    for fi, facility in enumerate(ctx.facilities):
        group = []
        for j, kind in enumerate(("Consultation", "Laboratory review")):
            offer = ctx.put(
                "emr.ReferralAvailability",
                f"offering-{fi}-{j}",
                entity_type="facility" if j == 0 else "internal_organization",
                facility=facility,
                internal_organization=ctx.teams[fi][2] if j else None,
                name=f"{kind} — {facility.name}",
                description="Send a clinical summary and the supporting results.",
                status="active",
                is_public=True,
                referral_type="lab" if j else "consultation",
                care_team=[team_member(ctx.staff[1 + fi * 6])],
            )
            for form, typ in (
                (ctx.referral_questionnaires[fi], "request"),
                (ctx.referral_response_questionnaires[fi], "response"),
            ):
                ReferralAvailabilityQuestionnaire.objects.update_or_create(
                    availability=offer,
                    questionnaire=form,
                    defaults={"questionnaire_type": typ},
                )
            group.append(offer)
        offers.append(group)
    return offers


def seed_referrals(ctx):
    ctx.referrals = {}
    offers = _referral_offers(ctx)
    for i, patient in enumerate(ctx.patients):
        if ctx.stays[i] or i % 5:
            continue
        encounter = ctx.encounters[i]
        fi = site_for_encounter(ctx, encounter)
        case = ctx.cases[i]
        report = ctx.reports[i]
        destination = _referral_destination(ctx, i, fi, case, report)
        if destination is None:
            continue
        dest, receiving, lab_review, title = destination
        sending = ctx.staff[1 + 6 * fi]
        start = datetime.fromisoformat(encounter.period["start"]) + timedelta(
            minutes=30
        )
        if report:
            start = max(start, report.created_date + timedelta(minutes=5))
        if start > ctx.at:
            continue
        state = (
            "pending",
            "in_progress",
            "completed",
            "draft",
            "rejected",
            "completed",
            "cancelled",
        )[i % 7]
        if i == 0:
            state = "in_progress"
        if start + timedelta(hours=1) > ctx.at and state in (
            "in_progress",
            "completed",
        ):
            state = "pending"
        offer = offers[dest][int(lab_review)]
        note = case.note
        editor = (
            receiving if state in ("in_progress", "completed", "rejected") else sending
        )
        thread = ctx.put(
            "emr.NoteThread",
            f"thread-{i}",
            thread_type="referral",
            patient=patient,
            encounter=encounter,
            title=title,
            created_by=sending,
            updated_by=editor,
        )
        ctx.stamp(thread, start)
        referral = ctx.put(
            "emr.Referral",
            f"referral-{i}",
            patient=patient,
            encounter=encounter,
            title=title,
            note=note,
            availability=offer,
            status=state,
            thread=thread,
            assignees=[team_member(receiving)],
            created_by=sending,
            updated_by=editor,
        )
        ctx.referrals[i] = referral
        ctx.stamp(referral, start)
        for resource, rtype in (
            (ctx.conditions[i], "condition"),
            (ctx.first_vitals[i], "observation"),
            (ctx.reports[i], "diagnostic_report"),
        ):
            if resource:
                resource_link = ctx.put(
                    "emr.ReferralResource",
                    f"attached-{rtype}-{i}",
                    referral=referral,
                    resource_type=rtype,
                    resource_id=resource.external_id,
                    attachment_type="source",
                )
                ctx.stamp(resource_link, start)
        if state != "draft":
            msg = ctx.put(
                "emr.NoteMessage",
                f"message-{i}-request",
                thread=thread,
                message=f"{note} Please review the attached encounter findings.",
                created_by=sending,
                updated_by=sending,
            )
            ctx.stamp(msg, start)
        responses = [(ctx.referral_questionnaires[dest], "request", note, sending)]
        if state in ("completed", "in_progress"):
            response_note = (
                f"{ctx.facilities[dest].name} has accepted the case for review."
                if i == 0
                else "The receiving service reviewed the handover and contacted the referring team."
            )
            responses.append(
                (
                    ctx.referral_response_questionnaires[dest],
                    "response",
                    response_note,
                    receiving,
                )
            )
            reply = ctx.put(
                "emr.NoteMessage",
                f"message-{i}-reply",
                thread=thread,
                message=response_note,
                created_by=receiving,
                updated_by=receiving,
            )
            ctx.stamp(reply, start + timedelta(hours=1))
        for form, form_type, answer, owner in responses:
            row = ctx.put(
                "emr.ReferralQuestionnaireResponse",
                f"response-{i}-{form_type}",
                referral=referral,
                questionnaire=form,
                questionnaire_type=form_type,
                status="completed",
                questionnaire_response={
                    "results": [
                        {
                            "question_id": str(form.questions[0]["id"]),
                            "values": [{"value": answer}],
                        }
                    ]
                },
                created_by=owner,
                updated_by=owner,
            )
            prepare_referral_questionnaire_response(
                row, expected_questionnaire_type=form_type
            )
            row.save()
            ctx.stamp(
                row, start if form_type == "request" else start + timedelta(hours=1)
            )


def seed_history(ctx):
    ctx.prior_encounters = {}
    for i, (patient, encounter) in enumerate(
        zip(ctx.patients, ctx.encounters, strict=True)
    ):
        fi = site_for_encounter(ctx, encounter)
        site, doctor, nurse = (
            ctx.facilities[fi],
            ctx.staff[1 + 6 * fi],
            ctx.staff[2 + 6 * fi],
        )
        start = datetime.fromisoformat(encounter.period["start"])
        if i % 4 == 0:
            earlier = start - timedelta(days=14 + i % 21)
            earlier_end = earlier + timedelta(minutes=55)
            prior = ctx.put(
                "emr.Encounter",
                f"prior-visit-{i}",
                patient=patient,
                facility=site,
                status="completed",
                encounter_class="amb",
                priority="routine",
                external_identifier=f"PRE-{i + 1:04}",
                care_team=[team_member(doctor)],
                period={"start": earlier.isoformat(), "end": earlier_end.isoformat()},
                status_history={
                    "history": [
                        {"status": "in_progress", "moved_at": earlier.isoformat()},
                        {"status": "completed", "moved_at": earlier_end.isoformat()},
                    ]
                },
                discharge_summary_advice="Return for the planned follow-up with prior observations.",
                created_by=doctor,
                updated_by=nurse,
            )
            ctx.put(
                "emr.EncounterOrganization",
                f"prior-team-{i}",
                encounter=prior,
                organization=ctx.teams[fi][0],
            )
            ctx.prior_encounters[i] = prior
            ctx.stamp(prior, earlier)
            prior_vital = ctx.put(
                "emr.Observation",
                f"prior-pressure-{i}",
                patient=patient,
                encounter=prior,
                effective_datetime=earlier + timedelta(minutes=6),
                status="final",
                subject_type="encounter",
                subject_id=prior.external_id,
                main_code=coding(LOINC, "8480-6", "Systolic blood pressure"),
                value_type="quantity",
                value={
                    "value": str(
                        vital_signs(i, age_at(patient, earlier.date()))["systolic"]
                    ),
                    "unit": coding(UCUM, "mm[Hg]", "mmHg"),
                },
                data_entered_by=nurse,
                created_by=nurse,
                updated_by=nurse,
            )
            ctx.stamp(prior_vital, earlier + timedelta(minutes=6))

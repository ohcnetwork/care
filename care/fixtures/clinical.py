from datetime import date, datetime, timedelta

from care.emr.api.viewsets.referral import prepare_referral_questionnaire_response
from care.emr.models.referral import ReferralAvailabilityQuestionnaire
from care.fixtures.cohort import stable_id
from care.fixtures.network import site_for_encounter

ACTIVE_CASES = range(18)
INPATIENT_CASES = range(9, ACTIVE_CASES.stop)

SNOMED = "http://snomed.info/sct"
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
FIRST = (
    "Maya",
    "Arun",
    "Diya",
    "Rohan",
    "Leela",
    "Kabir",
    "Ananya",
    "Aditya",
    "Neha",
    "Dev",
    "Tara",
    "Aman",
    "Isha",
    "Ravi",
    "Meera",
    "Vivek",
    "Aditi",
    "Samar",
    "Nila",
    "Arjun",
    "Sana",
    "Rahul",
    "Veena",
    "Varun",
    "Naina",
    "Nikhil",
    "Riya",
    "Vishal",
    "Priya",
    "Kiran",
)
LAST = (
    "Nair",
    "Menon",
    "Das",
    "Shah",
    "Sen",
    "Rao",
    "Sethi",
    "Paul",
    "Kapoor",
    "Roy",
    "Basu",
    "Saha",
    "Dutta",
    "Pillai",
    "Joshi",
    "Prasad",
    "Kumar",
    "Ghosh",
    "Nath",
    "Patel",
)
# Condition, body site, narrative. Each tuple describes a different care pathway.
PRESENTATIONS = (
    (
        "30989003",
        "Knee pain",
        "72696002",
        "Knee region",
        "Mobility review after several weeks of knee discomfort.",
        "Mobility and rehabilitation review",
    ),
    (
        "386661006",
        "Fever",
        "38266002",
        "Entire body",
        "Return visit after a recent febrile illness.",
        "Post-illness review",
    ),
    (
        "44054006",
        "Type 2 diabetes mellitus",
        "38266002",
        "Entire body",
        "Planned review of the home monitoring record.",
        "Chronic care review",
    ),
    (
        "38341003",
        "Hypertensive disorder",
        "80891009",
        "Heart",
        "Continuity visit for blood pressure review.",
        "Blood pressure follow-up",
    ),
    (
        "247373008",
        "Wrist pain",
        "8205005",
        "Wrist region",
        "Review of wrist movement and daily activities.",
        "Hand and wrist assessment",
    ),
    (
        "84229001",
        "Fatigue",
        "38266002",
        "Entire body",
        "Review of persistent tiredness and recent results.",
        "General medicine consultation",
    ),
)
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
    ctx, idx, suffix, moment, value, code, display, units, author, *, report=None
):
    patient, encounter = ctx.patients[idx], ctx.encounters[idx]
    row = ctx.put(
        "emr.Observation",
        f"{idx}-{suffix}",
        patient=patient,
        encounter=encounter,
        status="amended" if suffix == "pulse" and idx % 11 == 5 else "final",  # noqa: PLR2004 -- every eleventh pulse is corrected.
        value_type="quantity",
        value={"value": str(value), "unit": coding(UCUM, *units)},
        subject_type="encounter",
        subject_id=encounter.external_id,
        effective_datetime=moment,
        main_code=coding(LOINC, code, display),
        category=coding(
            "http://terminology.hl7.org/CodeSystem/observation-category",
            "laboratory" if report else "vital-signs",
            "Laboratory" if report else "Vital Signs",
        ),
        performer={"type": "user", "id": str(author.external_id)},
        diagnostic_report=report,
        data_entered_by=author,
        created_by=author,
        updated_by=author,
        note="",
    )
    ctx.stamp(row, moment)
    return row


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


def seed_visit(ctx, i, fi, clinician, nurse):
    facility, teams = ctx.facilities[fi], ctx.teams[fi]
    name = FIRST[i % 30] + " " + LAST[(i // 30 + (i % 30) * 7) % 20]
    dob = (
        date(1982, 4, 18)
        if i == 0
        else date(ctx.at.year - 20 - (11 * i) % 61, 1 + i % 12, 1 + i % 27)
    )
    patient = ctx.put(
        "emr.Patient",
        f"patient-{i}",
        name=name,
        gender="male" if i % 2 else "female",
        date_of_birth=dob,
        year_of_birth=dob.year,
        blood_group=("O_positive", "A_positive", "B_positive", "AB_negative")[i % 4],
        phone_number=f"+447700900{i:03}",
        geo_organization=ctx.geo,
        address=f"{4 + (i * 7) % 301} {('Lake Road', 'Cedar Lane', 'Park Walk', 'Orchard Street')[i % 4]}, {ctx.geo.name}",
        pincode=682000 + fi,
        created_by=clinician,
        updated_by=nurse,
    )
    # Simulate recent encounters alongside the past three months. Keep appointments on the show date.
    active = i in ACTIVE_CASES
    inpatient = i in INPATIENT_CASES
    start = ctx.at - timedelta(
        days=(1 if active else 2 + (i * 13) % 88), minutes=(i * 11) % 90
    )
    end = None if active else start + timedelta(hours=3)
    state = "in_progress" if active else "completed"
    timeline = [{"status": "in_progress", "moved_at": start.isoformat()}]
    if end:
        timeline.append({"status": "completed", "moved_at": end.isoformat()})
    location = (
        ctx.beds[fi][(i - INPATIENT_CASES.start) // len(ctx.facilities)]
        if inpatient
        else None
    )
    encounter, created = ctx.put_with_status(
        "emr.Encounter",
        f"encounter-{i}",
        patient=patient,
        facility=facility,
        priority="urgent" if i % 13 == 2 else "routine",  # noqa: PLR2004 -- one urgent visit in each group of thirteen.
        care_team=[team_member(clinician)],
        external_identifier=f"VIS-{i + 1:04}",
        initial_fields={
            "status": state,
            "encounter_class": "imp" if inpatient else "amb",
            "period": {
                "start": start.isoformat(),
                "end": end.isoformat() if end else None,
            },
            "status_history": {"history": timeline},
        },
        created_by=nurse,
        updated_by=clinician,
    )
    ctx.put(
        "emr.EncounterOrganization",
        f"enc-team-{i}",
        encounter=encounter,
        organization=teams[1 if inpatient else 0],
    )
    # Bed placements belong to the running workflow after the first admission.
    # Only rows created together in this transaction are eligible. A replay or an
    # existing, occupied bed cannot reopen a completed association or displace its occupant.
    if created and location and location.pk in ctx.new_admission_beds:
        ctx.new_admission_beds.remove(location.pk)
        ctx.put(
            "emr.FacilityLocationEncounter",
            f"bed-assignment-{i}",
            encounter=encounter,
            location=location,
            status="active",
            start_datetime=start,
            end_datetime=None,
        )
        encounter.current_location = location
        encounter.save(update_fields=["current_location"])
        location.current_encounter = encounter
        location.system_availability_status = "reserved"
        location.operational_status = "O"
        location.save(
            update_fields=[
                "current_encounter",
                "system_availability_status",
                "operational_status",
            ]
        )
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
        yield i, patient, encounter, start, locations, clinician, nurse


def seed_clinical(ctx):
    for fi, facility in enumerate(ctx.facilities):
        ctx.put(
            "emr.ImmunizationPolicy",
            f"policy-{fi}",
            facility=facility,
            name="Seasonal immunization review",
            description="Synthetic adult recall programme for the demonstration.",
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
        cond_code, label, site_code, site, note, _ = PRESENTATIONS[i % 6]
        condition = ctx.put(
            "emr.Condition",
            f"condition-{i}",
            patient=patient,
            encounter=encounter,
            clinical_status="active" if active or i % 3 else "resolved",
            verification_status="confirmed",
            category="chronic_condition" if i % 6 in (2, 3) else "encounter_diagnosis",
            severity="mild",
            onset={"onset_datetime": (start - timedelta(days=i % 12 + 1)).isoformat()},
            recorded_date=start,
            code=coding(SNOMED, cond_code, label),
            body_site=coding(SNOMED, site_code, site),
            note=note,
            created_by=clinician,
            updated_by=clinician,
        )
        ctx.stamp(condition, start + timedelta(minutes=10))
        ctx.conditions.append(condition)
        pulse = observation(
            ctx,
            i,
            "pulse",
            start + timedelta(minutes=3),
            66 + (i * 7) % 29,
            "8867-4",
            "Heart rate",
            ("/min", "beats/min"),
            nurse,
        )
        ctx.first_vitals.append(pulse)
        observation(
            ctx,
            i,
            "systolic",
            start + timedelta(minutes=4),
            112 + i % 37,
            "8480-6",
            "Systolic blood pressure",
            ("mm[Hg]", "mmHg"),
            nurse,
        )
        observation(
            ctx,
            i,
            "diastolic",
            start + timedelta(minutes=4),
            68 + i % 19,
            "8462-4",
            "Diastolic blood pressure",
            ("mm[Hg]", "mmHg"),
            nurse,
        )
        proc = ctx.put(
            "emr.Procedure",
            f"procedure-{i}",
            patient=patient,
            encounter=encounter,
            status="completed",
            is_primary_source=True,
            recorded_date=start + timedelta(minutes=25),
            occurrence={
                "occurrence_datetime": (start + timedelta(minutes=20)).isoformat()
            },
            code=coding(SNOMED, "5880005", "Physical examination procedure"),
            body_site=[coding(SNOMED, site_code, site)],
            outcome="successful",
            note=note,
            created_by=clinician,
            updated_by=clinician,
        )
        ctx.stamp(proc, start + timedelta(minutes=25))
        active_request = active and i != 0
        order = ctx.put(
            "emr.ServiceRequest",
            f"lab-{i}",
            patient=patient,
            encounter=encounter,
            facility=facility,
            category="laboratory",
            status="active" if active_request else "completed",
            intent="order",
            priority="routine",
            title="Hemoglobin",
            code=coding(LOINC, "718-7", "Hemoglobin"),
            locations=[locations[2].pk],
            occurance=start + timedelta(minutes=23),
            requester=clinician,
            note="Outpatient baseline panel.",
            created_by=clinician,
            updated_by=clinician,
        )
        ctx.stamp(order, start + timedelta(minutes=23))
        ctx.service_requests.append(order)
        report = None
        if not active_request:
            report = ctx.put(
                "emr.DiagnosticReport",
                f"report-{i}",
                patient=patient,
                encounter=encounter,
                facility=facility,
                service_request=order,
                status="final",
                category=coding(
                    "http://terminology.hl7.org/CodeSystem/v2-0074", "LAB", "Laboratory"
                ),
                code=coding(LOINC, "718-7", "Hemoglobin"),
                conclusion="Result reviewed and available for follow-up.",
                created_by=nurse,
                updated_by=clinician,
            )
            ctx.stamp(report, start + timedelta(minutes=105))
            observation(
                ctx,
                i,
                "hb",
                start + timedelta(minutes=65),
                round(12.6 + (i % 20) / 10, 1),
                "718-7",
                "Hemoglobin",
                ("g/dL", "g/dL"),
                nurse,
                report=report,
            )
        ctx.reports.append(report)
        severity = ("low", "moderate", "high")[i % 3]
        if severity != "high" or i % 7 == 2:  # noqa: PLR2004 -- retain one in seven high-severity examples.
            issue = ctx.put(
                "emr.DetectedIssue",
                f"issue-{i}",
                patient=patient,
                encounter=encounter,
                status="active" if active else "inactive",
                severity=severity,
                category="CAREGAP" if i % 2 == 0 else "OBSA",
                created_by=nurse,
                updated_by=clinician,
            )
            ctx.stamp(issue, start + timedelta(minutes=26))
            ctx.put(
                "emr.DetectedIssueResource",
                f"issue-obs-{i}",
                detected_issue=issue,
                resource_type="observation",
                resource_id=pulse.external_id,
            )
            mitigation = ctx.put(
                "emr.DetectedIssueMitigation",
                f"mitigation-{i}",
                detected_issue=issue,
                note=(
                    "Review assigned to the specialty team. Findings included in the handover."
                    if active
                    else "Clinician reconciled the observation at the return visit."
                ),
                created_by=clinician,
                updated_by=clinician,
            )
            ctx.stamp(mitigation, start + timedelta(minutes=33))
        if i % 2 == 0:
            completed = i % 4 == 0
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
                description="Seasonal influenza recall",
                dose_number="1",
                codes=[VACCINE],
                earliest_date=(start - timedelta(days=5)).date(),
                due_date=(start + timedelta(days=2)).date(),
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
                    note="Recorded at the seasonal review desk.",
                    created_by=nurse,
                    updated_by=nurse,
                )
                ctx.stamp(immun, start + timedelta(minutes=32))


def seed_referrals(ctx):
    ctx.referrals = {}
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
    for i, patient in enumerate(ctx.patients):
        if (
            i + 1
        ) % 5 == 0:  # Every fifth patient completes care at the first facility.
            continue
        encounter = ctx.encounters[i]
        fi = site_for_encounter(ctx, encounter)
        dest = (fi + 1) % len(ctx.facilities)
        sending, receiving = ctx.staff[1 + 6 * fi], ctx.staff[1 + 6 * dest]
        start = datetime.fromisoformat(encounter.period["start"]) + timedelta(
            minutes=110
        )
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
        offer = offers[dest][i % 2]
        title = PRESENTATIONS[i % 6][-1] if i % 2 == 0 else "Laboratory result review"
        note = PRESENTATIONS[i % 6][-2]
        thread = ctx.put(
            "emr.NoteThread",
            f"thread-{i}",
            thread_type="referral",
            patient=patient,
            encounter=encounter,
            title=title,
            created_by=sending,
            updated_by=receiving,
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
            updated_by=receiving,
        )
        ctx.referrals[i] = referral
        ctx.stamp(referral, start)
        for resource, rtype in (
            (ctx.conditions[i], "condition"),
            (ctx.first_vitals[i], "observation"),
            (ctx.reports[i], "diagnostic_report"),
        ):
            if resource:
                ctx.put(
                    "emr.ReferralResource",
                    f"attached-{rtype}-{i}",
                    referral=referral,
                    resource_type=rtype,
                    resource_id=resource.external_id,
                    attachment_type="source",
                )
        msg = ctx.put(
            "emr.NoteMessage",
            f"message-{i}-request",
            thread=thread,
            message=f"{note} Please review the attached encounter findings.",
            created_by=sending,
            updated_by=sending,
        )
        ctx.stamp(msg, start + timedelta(minutes=3))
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
                row, start + timedelta(minutes=1 if form_type == "request" else 60)
            )


def seed_history_and_medicines(ctx):
    from care.emr.models.medication_dispense import MedicationDispense
    from care.emr.resources.inventory.inventory_item.sync_inventory_item import (
        sync_inventory_item,
    )
    from care.fixtures.operations import paracetamol_for_facility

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
                    "value": str(118 + i % 31),
                    "unit": coding(UCUM, "mm[Hg]", "mmHg"),
                },
                data_entered_by=nurse,
                created_by=nurse,
                updated_by=nurse,
            )
            ctx.stamp(prior_vital, earlier + timedelta(minutes=6))
        dispense = (
            MedicationDispense.objects.filter(
                encounter=encounter,
                external_id=stable_id("emr.MedicationDispense", f"dispense-{i}"),
            )
            .select_related("item__product__product_knowledge")
            .first()
        )
        inpatient = encounter.encounter_class == "imp"
        if not dispense and not inpatient:
            continue
        product = (
            dispense.item.product.product_knowledge
            if dispense
            else paracetamol_for_facility(site)
        )
        at = start + timedelta(minutes=14)
        if dispense and dispense.when_prepared < at:
            # Store opening ledgers predate the show. Keep each dispense inside or after its originating visit.
            ready = at + timedelta(minutes=12)
            dispense.when_prepared = ready
            dispense.when_handed_over = (
                ready + timedelta(minutes=10)
                if dispense.status == "completed"
                else None
            )
            dispense.save(update_fields=["when_prepared", "when_handed_over"])
            ctx.stamp(dispense, ready)
            ctx.stamp(dispense.order, ready)
        finished = bool(dispense and dispense.status == "completed")
        status = "completed" if finished else "active"
        rx = ctx.put(
            "emr.MedicationRequestPrescription",
            f"rx-{i}",
            encounter=encounter,
            patient=patient,
            name="Visit medication order",
            status=status,
            prescribed_by=doctor,
            alternate_identifier=f"DEMO-ORDER-{i:04}",
            created_by=doctor,
            updated_by=doctor,
        )
        ctx.stamp(rx, at)
        request = ctx.put(
            "emr.MedicationRequest",
            f"med-{i}",
            encounter=encounter,
            patient=patient,
            status=status,
            intent="order",
            category="inpatient" if inpatient else "outpatient",
            priority="routine",
            do_not_perform=False,
            requested_product=product,
            requester=doctor,
            prescription=rx,
            dosage_instruction=[],
            authored_on=at,
            dispense_status="complete" if finished else "incomplete",
            created_by=doctor,
            updated_by=doctor,
        )
        ctx.stamp(request, at)
        if dispense:
            dispense.authorizing_request = request
            dispense.save(update_fields=["authorizing_request"])
        if finished:
            returned = dispense.when_handed_over + timedelta(hours=3)
            accepted = i % 2 == 0
            order = ctx.put(
                "emr.DeliveryOrder",
                f"return-{i}",
                name=f"Patient return · {patient.name}",
                destination=dispense.location,
                patient=patient,
                status="completed" if accepted else "draft",
            )
            ctx.stamp(order, returned)
            line = ctx.put(
                "emr.SupplyDelivery",
                f"return-line-{i}",
                order=order,
                status="completed" if accepted else "in_progress",
                supplied_item=None,
                supplied_inventory_item=dispense.item,
                delivery_type="product",
                supplied_item_condition="normal",
                supplied_item_quantity=1,
            )
            ctx.stamp(line, returned)
            sync_inventory_item(inventory_item=dispense.item)
        if inpatient:
            recorded = at + timedelta(minutes=22)
            row = ctx.put(
                "emr.MedicationAdministration",
                f"mar-{i}",
                patient=patient,
                encounter=encounter,
                request=request,
                administered_product=product,
                status="completed",
                category="inpatient",
                medication={},
                performer=[{"actor": str(nurse.external_id), "function": "performer"}],
                authored_on=at,
                occurrence_period_start=recorded,
                occurrence_period_end=recorded,
                recorded=recorded,
                note="Reviewed and signed on the observation ward.",
                created_by=nurse,
                updated_by=nurse,
            )
            ctx.stamp(row, recorded)

"""Requisitions, collection worklists and measured results from the facility catalogue."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from django.core.management import CommandError

from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.healthcare_service import HealthcareService
from care.emr.models.location import FacilityLocation
from care.emr.models.observation import Observation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.resource_category import ResourceCategory
from care.emr.models.specimen import Specimen
from care.emr.models.specimen_definition import SpecimenDefinition
from care.fixtures.base import slugify
from care.fixtures.constants import LAB_ANALYTES, LAB_TESTS, UCUM_H, analyte_definition
from care.fixtures.scripts.clinical import ADULT_AGE, age_at
from care.fixtures.scripts.cohort import stable_id
from care.fixtures.scripts.network import attending_clinician

TEST_KEYS = {
    "Complete Blood Count (CBC) Panel": "cbc",
    "Fasting Blood Glucose": "glucose",
    "Lipid Panel": "lipid",
    "Urinalysis": "urine",
    "Hemoglobin A1c": "a1c",
    "Basic metabolic panel": "metabolic",
    "Liver function panel": "lft",
    "Thyroid stimulating hormone": "tsh",
    "C-reactive protein": "crp",
    "Dengue NS1 antigen": "dengue",
    "Troponin I, high sensitivity": "troponin",
    "Prothrombin time and INR": "ptinr",
    "Erythrocyte sedimentation rate": "esr",
}

# Select the requisition from the documented indication. The same patient can
# have a released baseline study and a second specimen awaiting collection.
INDICATIONS = {
    "30989003": ("cbc", "Baseline blood counts at assessment for persistent symptoms."),
    "386661006": ("cbc", "Review the blood count following a febrile illness."),
    "44054006": ("a1c", "Assess glycaemic control at the diabetes follow-up."),
    "38341003": (
        "metabolic",
        "Review renal function and electrolytes during blood pressure follow-up.",
    ),
    "247373008": (
        "crp",
        "Check inflammatory activity with persistent wrist pain and morning stiffness.",
    ),
    "84229001": ("cbc", "Assess the blood count for persistent fatigue."),
    "68566005": ("urine", "Urinalysis for suspected urinary tract infection."),
    "40930008": ("tsh", "Annual thyroid function on replacement therapy."),
    "87522002": ("cbc", "Assess the degree of anaemia before iron replacement."),
    "55822004": ("lipid", "Fasting lipids three months after lifestyle changes."),
    "385093006": ("crp", "Inflammatory response at admission for pneumonia."),
    "38362002": ("dengue", "Rapid NS1 antigen for fever with body ache."),
    "401314000": ("troponin", "High-sensitivity troponin for acute chest pain."),
    "420422005": (
        "metabolic",
        "Electrolytes, glucose and renal function in ketoacidosis.",
    ),
    "195951007": ("cbc", "Blood count at admission for an infective exacerbation."),
    "449711005": ("crp", "Inflammatory marker to track the response to antibiotics."),
    "85189001": ("cbc", "Pre-operative blood count."),
    "422504002": ("ptinr", "Coagulation screen before antithrombotic treatment."),
    "42343007": ("metabolic", "Renal function and potassium on diuretic therapy."),
    "36689008": ("urine", "Urinalysis for fever with flank pain."),
    "5913000": ("ptinr", "Pre-operative coagulation screen."),
    "72892002": ("cbc", "Haemoglobin on admission to the labour room."),
    "398254007": ("lft", "Liver enzymes for raised blood pressure in pregnancy."),
    "49436004": ("tsh", "Thyroid function for new atrial fibrillation."),
    "17329003": ("urine", "Urinalysis for suspected ureteric stone."),
    "29857009": ("troponin", "Serial high-sensitivity troponin for chest pain."),
}
# Measurements that give the presenting diagnosis its laboratory context.
CASE_RESULTS = {
    "38362002": {"75377-2": "Positive"},  # Dengue NS1 antigen
    "401314000": {"89579-7": 842},  # NSTEMI on admission
    "29857009": {"89579-7": 6},  # Initial troponin during a chest-pain evaluation
    "420422005": {"2345-7": 486, "2028-9": 12},  # Hyperglycaemia and acidosis
    "87522002": {"718-7": 9.4, "4544-3": 30, "789-8": 4.1},  # Microcytic anaemia
    "68566005": {"5799-2": "Positive", "5802-4": "Positive"},  # Lower UTI
    "36689008": {"5799-2": "Positive", "5802-4": "Positive"},  # Pyelonephritis
    "17329003": {"5794-3": "Positive"},  # Blood on dipstick with ureteric colic
}
SYMPTOM_CODES = {
    "30989003",
    "386661006",
    "247373008",
    "84229001",
    "279039007",
    "29857009",
}
REPORT_CATEGORY = {
    "system": "http://terminology.hl7.org/CodeSystem/v2-0074",
    "code": "LAB",
    "display": "Laboratory",
}
OBSERVATION_CATEGORY = {
    "system": "http://terminology.hl7.org/CodeSystem/observation-category",
    "code": "laboratory",
    "display": "Laboratory",
}


@dataclass
class Study:
    activity: ActivityDefinition
    tube: SpecimenDefinition
    panel: ObservationDefinition
    analytes: tuple
    definitions: list


def _category(base, facility, resource_type):
    existing = ResourceCategory.objects.filter(
        facility=facility, title="Lab Tests", resource_type=resource_type
    ).first()
    return existing or base.api.create_resource_category(
        facility.external_id, "Lab Tests", resource_type
    )


def _add_test(base, site, facility, test):
    location = base.locations[site][2]
    lab = (
        HealthcareService.objects.filter(facility=facility, internal_type="lab")
        .order_by("pk")
        .first()
    )
    if lab:
        location = (
            FacilityLocation.objects.filter(pk__in=lab.locations, facility=facility)
            .order_by("pk")
            .first()
            or location
        )
        lab_id = lab.external_id
    else:
        lab = base.api.create_healthcare_service(
            facility.external_id,
            name="Pathology Lab",
            internal_type="lab",
            styling_metadata={"careIcon": "microscope"},
            locations=[location.external_id],
        )
        lab_id = lab.id
    base.api.create_lab_test(
        facility.external_id,
        test,
        service_id=lab_id,
        location_id=location.external_id,
        charge_category_slug=_category(base, facility, "charge_item_definition").slug,
        activity_category_slug=_category(base, facility, "activity_definition").slug,
    )


def _definition_for_analyte(base, facility, analyte):
    expected = analyte_definition(analyte)
    # A local definition may already occupy the friendly slug. Use a distinct
    # LOINC-based slug in that case, preserving the local definition and its uses.
    for slug_value in (slugify(analyte.label), f"demo-loinc-{analyte.code}"):
        slug = ObservationDefinition.calculate_slug_from_facility(
            facility.external_id, slug_value
        )
        existing = ObservationDefinition.objects.filter(
            facility=facility, slug=slug
        ).first()
        if not existing:
            created = base.api.create_observation_definition(
                facility=facility.external_id,
                title=analyte.label,
                slug_value=slug_value,
                category="laboratory",
                **expected,
            )
            return ObservationDefinition.objects.get(external_id=created.id)
        if existing.permitted_data_type == expected["permitted_data_type"] and all(
            (getattr(existing, field) or {}).get(key)
            == (expected.get(field) or {}).get(key)
            for field in ("code", "permitted_unit")
            for key in ("system", "code")
        ):
            return existing
    message = (
        f"Incompatible observation definitions for {analyte.label} at {facility.name}."
    )
    raise CommandError(message)


def _update_fields(obj, changes):
    changed = []
    for key, value in changes.items():
        if getattr(obj, key) != value:
            setattr(obj, key, value)
            changed.append(key)
    if changed:
        obj.save(update_fields=changed)


def _stock_definition(model, facility, title, activity):
    slug = model.calculate_slug_from_facility(facility.external_id, slugify(title))
    try:
        return model.objects.get(facility=facility, slug=slug)
    except (model.DoesNotExist, model.MultipleObjectsReturned) as exc:
        message = f"Cannot identify {title!r} for activity {activity.title!r} at {facility.name}."
        raise CommandError(message) from exc


def facility_catalogue(base, site, facility):
    catalogue = {}
    for test in LAB_TESTS:
        title = test["activity"]["title"]
        slug = ActivityDefinition.calculate_slug_from_facility(
            facility.external_id, slugify(title)
        )
        activities = ActivityDefinition.objects.filter(
            facility=facility, slug=slug, latest=True
        ).select_related("healthcare_service")
        if not activities.exists():
            _add_test(base, site, facility, test)
        activity = activities.get()
        # The API-created stock definitions have facility-scoped slugs. A local
        # activity revision may reorder its requirements or leave them empty.
        specimen = test["specimen"]
        data = test["observation"]
        tube = _stock_definition(
            SpecimenDefinition, facility, specimen["title"], activity
        )
        panel = _stock_definition(
            ObservationDefinition, facility, data["title"], activity
        )
        _update_fields(
            tube,
            {
                "type_collected": specimen["type_collected"],
                "type_tested": {
                    **(tube.type_tested or specimen["type_tested"]),
                    "is_derived": specimen["type_tested"]["is_derived"],
                },
            },
        )
        _update_fields(
            panel,
            {
                k: data.get(k)
                for k in (
                    "permitted_data_type",
                    "component",
                    "permitted_unit",
                    "qualified_ranges",
                    "code",
                    "description",
                )
            },
        )
        analytes = LAB_ANALYTES[title]
        definitions = (
            [panel]
            if len(analytes) == 1
            else [
                _definition_for_analyte(base, facility, analyte) for analyte in analytes
            ]
        )
        # Keep the stock panel attached and give every separately reportable component
        # a matching result definition. Existing local additions stay in the order menu.
        required = list(
            dict.fromkeys(
                [
                    *activity.observation_result_requirements,
                    panel.pk,
                    *(d.pk for d in definitions),
                ]
            )
        )
        _update_fields(
            activity,
            {
                "observation_result_requirements": required,
                "specimen_requirements": list(
                    dict.fromkeys([*activity.specimen_requirements, tube.pk])
                ),
                "diagnostic_report_codes": test["activity"]["diagnostic_report_codes"],
            },
        )
        catalogue[TEST_KEYS[title]] = Study(
            activity, tube, panel, analytes, definitions
        )
    return catalogue


# Reference intervals for the children's CBC and chemistry panels. Ages are
# completed years, with an exclusive upper bound. Sources: University of Iowa
# Pathology Handbook (haemoglobin, haematocrit, WBC, CO2, glucose, creatinine)
# and Mayo Pediatric Catalog CBC / CMAMA (RBC, platelets, electrolytes, calcium).
PAEDIATRIC_RANGES = {
    "718-7": ((1, 5, 10.9, 15), (5, 11, 11.9, 15)),
    "4544-3": ((1, 5, 31, 44), (5, 11, 35, 44)),
    "789-8": ((3, 6, 4, 5.1), (6, 11, 4.1, 5.2)),
    "6690-2": ((1, 2, 6, 17), (2, 4, 5.5, 15.5), (4, 6, 5, 15.5), (6, 18, 4.5, 13)),
    "777-3": ((3, 6, 187, 445), (6, 10, 187, 400), (10, 14, 177, 381)),
    "2160-0": (
        (1, 2, 0.2, 0.4),
        (2, 4, 0.3, 0.5),
        (4, 12, 0.4, 0.7),
        (12, 16, 0.5, 0.9),
    ),
    "2028-9": ((1, 18, 18, 27),),
    "2951-2": ((1, 18, 135, 145),),
    "2823-3": ((1, 18, 3.6, 5.2),),
    "2075-0": ((1, 18, 102, 112),),
    "3094-0": ((1, 18, 7, 20),),
    "2345-7": ((1, 18, 65, 139),),
    "17861-6": ((1, 18, 9.3, 10.6),),
}
PAEDIATRIC_SEX_RANGES = {
    ("718-7", "male"): ((11, 18, 12.7, 17),),
    ("718-7", "female"): ((11, 18, 11.9, 15),),
    ("4544-3", "male"): ((11, 18, 37, 48),),
    ("4544-3", "female"): ((11, 18, 34, 44),),
    ("789-8", "male"): (
        (1, 2, 4.03, 5.07),
        (2, 3, 3.89, 4.97),
        (11, 15, 4.2, 5.3),
        (15, 18, 4.3, 5.7),
    ),
    ("789-8", "female"): (
        (1, 2, 3.97, 5.01),
        (2, 3, 3.84, 4.92),
        (11, 15, 4.1, 5.1),
        (15, 18, 3.8, 5),
    ),
    ("777-3", "male"): ((1, 2, 206, 445), (2, 3, 202, 403), (14, 18, 139, 320)),
    ("777-3", "female"): ((1, 2, 214, 459), (2, 3, 189, 394), (14, 18, 158, 362)),
    ("2160-0", "male"): ((16, 18, 0.67, 1.17),),
    ("2160-0", "female"): ((16, 18, 0.51, 0.95),),
}


def _interpretation(analyte, value, patient, day):
    if not analyte.unit:
        label = "Normal" if value == "Negative" else "Abnormal"
        reference = {"interpretation": {"display": "Normal"}, "value": "Negative"}
    else:
        low, high = analyte.low, analyte.high
        age = age_at(patient, day)
        if age < ADULT_AGE:
            intervals = PAEDIATRIC_RANGES.get(
                analyte.code, ()
            ) + PAEDIATRIC_SEX_RANGES.get((analyte.code, patient.gender), ())
            for start, end, lower, upper in intervals:
                if start <= age < end:
                    low, high = lower, upper
                    break
            else:
                # Leave the flag blank when the laboratory has no matching interval.
                return {}, []
        label = "Normal"
        if low is not None and value < low:
            label = "Low"
        elif high is not None and value > high:
            label = "High"
        reference = {
            "interpretation": {"display": "Normal"},
            "min": low,
            "max": high,
            "unit": analyte.unit,
        }
    return {"display": label, "highlight": label != "Normal"}, [reference]


def _result(
    base, report, definition, analyte, value, moment, actor, key, correction=None
):
    result_value = {"value": str(value)}
    if analyte.unit:
        result_value["unit"] = analyte.unit_coding()
    interpretation, ranges = _interpretation(
        analyte, value, report.patient, moment.date()
    )
    result = base.put(
        "emr.Observation",
        key,
        patient=report.patient,
        encounter=report.encounter,
        diagnostic_report=report,
        observation_definition=definition,
        subject_type="encounter",
        subject_id=report.encounter.external_id,
        effective_datetime=moment,
        status="amended" if correction is not None else "final",
        value_type=definition.permitted_data_type,
        value=result_value,
        main_code=analyte.coding(),
        category=OBSERVATION_CATEGORY,
        performer={"type": "user", "id": str(actor.external_id)},
        data_entered_by=actor,
        created_by=actor,
        updated_by=actor,
        reference_range=ranges,
        interpretation=interpretation,
        note=f"Corrected after technical review. Previously reported as {correction} {analyte.unit}."
        if correction is not None
        else "",
    )
    base.stamp(result, moment)


def _sample_column(number, width):
    # Successive visits on the same clinical pathway recur every six patients.
    # Rotate their result profiles while keeping all measurements of one tube together.
    return (number + number // width) % width


def _report(
    base,
    request,
    study,
    actor,
    moment,
    state,
    key,
    first_reading,
    sample_number,
    previous_value=None,
    overrides=None,
):
    partial = state == "partial"
    registered = state == "registered"
    status = "final" if state == "corrected" else state
    unverified = state == "preliminary"
    conclusion = {
        "registered": "Specimen received; results pending verification.",
        "partial": "First results released; remaining measurements are pending.",
        "corrected": "Technical review complete. A corrected result has been issued.",
        "final": "Results verified and released.",
    }.get(state)
    if unverified:
        analyte = study.analytes[0]
        value = (overrides or {}).get(
            analyte.code,
            analyte.values[_sample_column(sample_number, len(analyte.values))],
        )
        if previous_value is not None:
            value = previous_value
        initial_result = (
            f"Preliminary {analyte.label}: {value} {analyte.unit or ''}".rstrip()
        )
        conclusion = f"{initial_result}. Verification pending."
    report = base.put(
        "emr.DiagnosticReport",
        key,
        patient=request.patient,
        encounter=request.encounter,
        facility=request.facility,
        service_request=request,
        status=status,
        category=REPORT_CATEGORY,
        code=study.panel.code,
        note="Amended result. The previous value and reason for correction are recorded on the observation."
        if state == "corrected"
        else "",
        conclusion=conclusion,
        created_by=actor,
        updated_by=actor,
    )
    base.stamp(report, moment)
    if unverified:
        # CARE observations support verified, amended and entered-in-error states.
        # Until verified, keep the measurement on the preliminary report.
        Observation.objects.filter(
            external_id=stable_id("emr.Observation", first_reading),
            diagnostic_report=report,
        ).update(deleted=True)
    if registered or unverified:
        return report
    measurements = list(zip(study.analytes, study.definitions, strict=True))
    if partial:
        measurements = measurements[:1]
    for index, (analyte, definition) in enumerate(measurements):
        value = analyte.values[_sample_column(sample_number, len(analyte.values))]
        value = (overrides or {}).get(analyte.code, value)
        _result(
            base,
            report,
            definition,
            analyte,
            value,
            moment,
            actor,
            first_reading if index == 0 else f"{key}-reading-{analyte.code}",
            previous_value if state == "corrected" and index == 0 else None,
        )
    return report


@dataclass
class LabKeys:
    order: str
    specimen: str
    report: str
    reading: str
    preliminary: str


def _seed_order(
    base,
    encounter,
    study,
    keys,
    state,
    number,
    indication,
    at,
    *,
    overrides=None,
    end=None,
):
    end_value = encounter.period.get("end")
    if end_value:
        encounter_end = datetime.fromisoformat(end_value)
        end = min(end, encounter_end) if end else encounter_end
    collected = state != "draft"
    collection_at = at + timedelta(minutes=6 + number % 11)
    if end and (collection_at if collected else at) > end:
        return None, None
    site = base.site_by_facility[encounter.facility_id]
    clinician = attending_clinician(base, encounter)
    collector = base.staff[2 + site * 6]
    analyst = base.staff[3 + site * 6]
    if state == "partial" and len(study.analytes) == 1:
        state = "preliminary"
    final = state in {"final", "corrected"}
    order = base.put(
        "emr.ServiceRequest",
        keys.order,
        facility=encounter.facility,
        patient=encounter.patient,
        encounter=encounter,
        title=study.activity.title,
        category="laboratory",
        intent="order",
        priority="urgent"
        if encounter.priority in {"emergency", "urgent", "stat"}
        else "routine",
        status="completed" if final else "active",
        occurance=at,
        code=study.activity.code,
        locations=study.activity.locations,
        healthcare_service=study.activity.healthcare_service,
        activity_definition=study.activity,
        requester=clinician,
        note=indication,
        created_by=clinician,
        updated_by=clinician,
    )
    base.stamp(order, at)
    received_at = collection_at + timedelta(minutes=5 + number % 8)
    sample_status = {"draft": "draft", "unsatisfactory": "unsatisfactory"}.get(
        state, "available"
    )
    collection = {}
    processing = []
    if collected:
        minimum = study.tube.type_tested["container"]["minimum_volume"]["quantity"]
        collection = {
            "quantity": {**minimum, "value": int(Decimal(str(minimum["value"]))) // 2}
            if state == "unsatisfactory"
            else minimum,
            "collector": str(collector.external_id),
            "collected_date_time": collection_at.isoformat(),
        }
        if study.activity.title == "Fasting Blood Glucose":
            collection.update(
                fasting_status_codeable_concept={
                    "system": "http://terminology.hl7.org/CodeSystem/v2-0916",
                    "code": "F",
                    "display": "Fasting",
                },
                fasting_status_duration={"value": 8 + number % 5, "unit": UCUM_H},
            )
        if study.tube.type_tested.get("is_derived") and state != "unsatisfactory":
            processing = [
                {
                    "description": "Separated by centrifugation before chemistry analysis.",
                    "performer": str(analyst.external_id),
                    "time_date_time": (received_at + timedelta(minutes=8)).isoformat(),
                }
            ]
    sample = base.put(
        "emr.Specimen",
        keys.specimen,
        facility=encounter.facility,
        patient=encounter.patient,
        encounter=encounter,
        service_request=order,
        specimen_definition=study.tube,
        specimen_type=study.tube.type_collected,
        status=sample_status,
        accession_identifier=f"LAB-{site + 1}-{str(order.external_id)[:8].upper()}",
        received_time=received_at if collected else None,
        collection=collection,
        processing=processing,
        note="Sample volume insufficient. A new collection has been requested."
        if state == "unsatisfactory"
        else "",
        created_by=collector,
        updated_by=analyst,
    )
    base.stamp(sample, received_at if collected else at)
    base.lab_orders[encounter.pk].append((order, sample))
    if state == "unsatisfactory":
        replacement = base.put(
            "emr.Specimen",
            f"{keys.specimen}-recollection",
            facility=encounter.facility,
            patient=encounter.patient,
            encounter=encounter,
            service_request=order,
            specimen_definition=study.tube,
            specimen_type=study.tube.type_collected,
            initial_fields={"status": "draft"},
            accession_identifier=f"{sample.accession_identifier}-R",
            note=f"Recollect after insufficient volume on {sample.accession_identifier}.",
            created_by=analyst,
            updated_by=analyst,
        )
        base.stamp(replacement, received_at)
    elif final:
        Specimen.objects.filter(
            external_id=stable_id("emr.Specimen", f"{keys.specimen}-recollection"),
            service_request=order,
            status="draft",
        ).update(deleted=True)
    if state in {"draft", "unsatisfactory"}:
        return order, None
    # Preliminary values precede final sign-off.
    moment = received_at + timedelta(minutes=35 + number % 29)
    previous_value = None
    if state == "corrected":
        first = study.analytes[0]
        column = _sample_column(number, len(first.values))
        previous_value = first.values[(column + 1) % len(first.values)]
    if state == "corrected":
        _report(
            base,
            order,
            study,
            analyst,
            moment,
            "preliminary",
            keys.preliminary,
            f"{keys.preliminary}-reading",
            number,
            previous_value,
            overrides,
        )
    return order, _report(
        base,
        order,
        study,
        analyst,
        received_at if state == "registered" else moment + timedelta(minutes=23),
        state,
        keys.report,
        keys.reading,
        number,
        previous_value,
        overrides,
    )


def presenting_results(code, stay, test):
    values = CASE_RESULTS.get(code, {}).copy()
    if stay and stay[0].trend and stay[0].trend[0] == test:
        _, analyte, readings = stay[0].trend
        values[analyte] = readings[0]
    return values


def load_specimens(base):
    base.lab_orders = defaultdict(list)
    base.lab_catalogue = {
        facility.pk: facility_catalogue(base, site, facility)
        for site, facility in enumerate(base.facilities)
    }
    # Old fixture versions issued some results during active visits. Preserve these
    # result/report identities and backfill their missing collection chains on replay.
    report_ids = [
        stable_id("emr.DiagnosticReport", f"report-{i}")
        for i in range(len(base.encounters))
    ]
    old_final_ids = set(
        DiagnosticReport.objects.filter(
            external_id__in=report_ids, status="final"
        ).values_list("external_id", flat=True)
    )
    original_visits = {encounter.pk for _, encounter in base.anchors["visits"]}
    for i, encounter in enumerate(base.encounters):
        code = base.conditions[i].code["code"]
        stay = base.stays[i]
        indication = INDICATIONS.get(code)
        if stay and code == "69776003":
            indication = (
                "metabolic",
                "Assess renal function and electrolytes after significant fluid losses.",
            )
        if not indication:
            base.service_requests.append(None)
            base.reports.append(None)
            continue
        test, reason = indication
        study = base.lab_catalogue[encounter.facility_id][test]
        at = datetime.fromisoformat(encounter.period["start"]) + timedelta(
            minutes=12 + i % 8
        )
        closed = (
            i == 0
            or encounter.pk in original_visits
            or encounter.status != "in_progress"
            or report_ids[i] in old_final_ids
            # Admission bloods are reported within the first day on the ward.
            or bool(stay and (stay[0].days >= 1 or code == "29857009"))
        )
        state = (
            ("corrected" if i == 0 else "final")
            if closed
            else ("draft", "unsatisfactory", "partial", "registered")[i % 4]
        )
        keys = LabKeys(
            f"lab-{i}",
            f"lab-specimen-{i}",
            f"report-{i}",
            f"{i}-hb",
            f"preliminary-{i}",
        )
        order, report = _seed_order(
            base,
            encounter,
            study,
            keys,
            state,
            i,
            reason,
            at,
            overrides=presenting_results(code, stay, test),
        )
        base.service_requests.append(order)
        base.reports.append(report)
        if code == "29857009" and stay:
            repeat = at + timedelta(hours=2)
            _seed_order(
                base,
                encounter,
                study,
                LabKeys(
                    f"repeat-troponin-{i}",
                    f"repeat-specimen-{i}",
                    f"repeat-report-{i}",
                    f"repeat-reading-{i}",
                    f"repeat-preliminary-{i}",
                ),
                "draft",
                i,
                "Repeat troponin after the initial chest-pain assessment.",
                repeat,
            )
        if code == "398254007":
            _seed_order(
                base,
                encounter,
                base.lab_catalogue[encounter.facility_id]["urine"],
                LabKeys(
                    f"antenatal-urine-{i}",
                    f"antenatal-specimen-{i}",
                    f"antenatal-report-{i}",
                    f"antenatal-reading-{i}",
                    f"antenatal-preliminary-{i}",
                ),
                "final",
                i,
                "Assess proteinuria with new hypertension in pregnancy.",
                at,
                overrides={"20454-5": "2+"},
            )


def load_diagnostic_history(base):
    for i, encounter in enumerate(base.encounters):
        actor = encounter.created_by or base.staff[0]
        at = datetime.fromisoformat(encounter.period["start"])
        observed, case = base.conditions[i], base.cases[i]
        # A symptom can also be the recorded diagnosis, such as undifferentiated fever.
        complaints = case.symptoms or ((None,) if case.code in SYMPTOM_CODES else ())
        end = encounter.period.get("end")
        if end and at + timedelta(minutes=3) > datetime.fromisoformat(end):
            complaints = ()
        for order, complaint in enumerate(complaints):
            symptom = base.put(
                "emr.Condition",
                f"visit-symptom-{i}" + (f"-{order}" if order else ""),
                patient=encounter.patient,
                encounter=encounter,
                category="problem_list_item",
                code={
                    "system": "http://snomed.info/sct",
                    "code": complaint[0],
                    "display": complaint[1],
                }
                if complaint
                else observed.code,
                body_site={} if complaint else observed.body_site,
                severity=observed.severity,
                clinical_status=observed.clinical_status,
                verification_status="confirmed",
                recorded_date=at + timedelta(minutes=3),
                onset=observed.onset,
                note="Patient-reported concern at intake.",
                created_by=actor,
                updated_by=actor,
            )
            base.stamp(symptom, at + timedelta(minutes=3))
        previous = base.prior_encounters.get(i)
        if previous and case.code == "44054006":
            key = f"followup-prior-{i}"
            keys = LabKeys(
                f"followup-prior-order-{i}",
                f"{key}-specimen",
                f"{key}-report",
                f"{key}-reading",
                f"{key}-preliminary",
            )
            _seed_order(
                base,
                previous,
                base.lab_catalogue[previous.facility_id]["glucose"],
                keys,
                "final",
                i // 4 + 1,
                "Fasting glucose at the previous visit, for comparison at follow-up.",
                datetime.fromisoformat(previous.period["start"])
                + timedelta(minutes=12),
            )

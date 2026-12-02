"""Requisitions, collection worklists and measured results from the facility catalogue."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.healthcare_service import HealthcareService
from care.emr.models.location import FacilityLocation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.resource_category import ResourceCategory
from care.emr.models.specimen_definition import SpecimenDefinition
from care.fixtures.base import slugify
from care.fixtures.cohort import stable_id
from care.fixtures.constants import LAB_ANALYTES, LAB_TESTS, UCUM_H, analyte_definition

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
        "lipid",
        "Cardiovascular risk review during the scheduled outpatient visit.",
    ),
    "84229001": ("cbc", "Assess the blood count for persistent fatigue."),
    "54398005": ("cbc", "Blood count to exclude bacterial infection."),
    "69776003": (
        "metabolic",
        "Check electrolytes and renal function after fluid losses.",
    ),
    "195967001": ("cbc", "Eosinophil count at the asthma review."),
    "279039007": (
        "crp",
        "Inflammatory marker to exclude an inflammatory cause of back pain.",
    ),
    "68566005": ("urine", "Urinalysis for suspected urinary tract infection."),
    "37796009": (
        "metabolic",
        "Baseline renal function before starting preventive treatment.",
    ),
    "40930008": ("tsh", "Annual thyroid function on replacement therapy."),
    "87522002": ("cbc", "Haemoglobin response to iron replacement."),
    "235595009": ("lft", "Liver function before long-term acid suppression."),
    "61582004": ("cbc", "Eosinophil count for persistent allergic symptoms."),
    "55822004": ("lipid", "Fasting lipids three months after lifestyle changes."),
    "239873007": ("crp", "Inflammatory marker to exclude inflammatory arthritis."),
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
    "5505005": ("cbc", "Blood count for a febrile infant."),
    "41497008": ("metabolic", "Electrolytes and glucose after a febrile seizure."),
    "72892002": ("cbc", "Haemoglobin on admission to the labour room."),
    "398254007": ("lft", "Liver enzymes for raised blood pressure in pregnancy."),
    "49436004": ("tsh", "Thyroid function for new atrial fibrillation."),
    "82271004": ("cbc", "Baseline blood count after a head injury."),
    "17329003": ("urine", "Urinalysis for suspected ureteric stone."),
    "284549007": ("cbc", "Baseline blood count before wound closure."),
    "29857009": ("troponin", "Serial high-sensitivity troponin for chest pain."),
}
ADDITIONAL_REASONS = {
    "cbc": "Review interval blood counts before follow-up.",
    "glucose": "Fasting sample requested for metabolic risk follow-up.",
    "lipid": "Review cardiovascular risk at the next consultation.",
    "urine": "Check urine chemistry during renal follow-up.",
    "metabolic": "Review renal function and electrolytes before the next visit.",
    "a1c": "Interval review of glycaemic control.",
}
DENGUE_CODE = "38362002"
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
    return existing or base.create_resource_category(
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
        lab = base.create_healthcare_service(
            facility.external_id,
            name="Pathology Lab",
            internal_type="lab",
            styling_metadata={"careIcon": "microscope"},
            locations=[location.external_id],
        )
        lab_id = lab.id
    base.create_lab_test(
        facility.external_id,
        test,
        service_id=lab_id,
        location_id=location.external_id,
        charge_category_slug=_category(base, facility, "charge_item_definition").slug,
        activity_category_slug=_category(base, facility, "activity_definition").slug,
    )


def _definition_for_analyte(base, facility, analyte):
    slug = ObservationDefinition.calculate_slug_from_facility(
        facility.external_id, slugify(analyte.label)
    )
    existing = ObservationDefinition.objects.filter(
        facility=facility, slug=slug
    ).first()
    if existing:
        return existing
    created = base.create_observation_definition(
        facility=facility.external_id,
        title=analyte.label,
        category="laboratory",
        **analyte_definition(analyte),
    )
    return ObservationDefinition.objects.get(external_id=created.id)


def _update_fields(obj, changes):
    changed = []
    for key, value in changes.items():
        if getattr(obj, key) != value:
            setattr(obj, key, value)
            changed.append(key)
    if changed:
        obj.save(update_fields=changed)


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
        tube = SpecimenDefinition.objects.get(pk=activity.specimen_requirements[0])
        _update_fields(tube, {"type_collected": test["specimen"]["type_collected"]})
        # The original definitions and their UUIDs remain the order's source of truth.
        panel = ObservationDefinition.objects.get(
            pk=activity.observation_result_requirements[0]
        )
        data = test["observation"]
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
                    *(d.pk for d in definitions),
                ]
            )
        )
        _update_fields(
            activity,
            {
                "observation_result_requirements": required,
                "diagnostic_report_codes": test["activity"]["diagnostic_report_codes"],
            },
        )
        catalogue[TEST_KEYS[title]] = Study(
            activity, tube, panel, analytes, definitions
        )
    return catalogue


def _interpretation(analyte, value):
    if not analyte.unit:
        label = "Normal" if value == "Negative" else "Abnormal"
        reference = {"interpretation": "Normal", "value": "Negative"}
    else:
        label = "Normal"
        if analyte.low is not None and value < analyte.low:
            label = "Low"
        elif analyte.high is not None and value > analyte.high:
            label = "High"
        reference = {
            "interpretation": "Normal",
            "min": analyte.low,
            "max": analyte.high,
            "unit": analyte.unit,
        }
    return {"display": label, "highlight": label != "Normal"}, [reference]


def _result(
    base, report, definition, analyte, value, moment, actor, key, correction=None
):
    result_value = {"value": str(value)}
    if analyte.unit:
        result_value["unit"] = analyte.unit_coding()
    interpretation, ranges = _interpretation(analyte, value)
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
        status="amended" if correction else "final",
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
        if correction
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
    partial = state in {"partial", "preliminary"}
    registered = state == "registered"
    status = "final" if state == "corrected" else state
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
        conclusion={
            "registered": "Specimen received; results pending verification.",
            "partial": "First results released; remaining measurements are pending.",
            "preliminary": "Initial result available for review.",
            "corrected": "Technical review complete. A corrected result has been issued.",
            "final": "Results verified and released.",
        }[state],
        created_by=actor,
        updated_by=actor,
    )
    base.stamp(report, moment)
    if registered:
        return report
    measurements = list(zip(study.analytes, study.definitions, strict=True))
    if partial:
        measurements = measurements[:1]
    for index, (analyte, definition) in enumerate(measurements):
        value = analyte.values[_sample_column(sample_number, len(analyte.values))]
        value = (overrides or {}).get(analyte.code, value)
        if state == "preliminary" and previous_value is not None:
            value = previous_value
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
    preliminary=False,
    overrides=None,
):
    site = base.site_by_facility[encounter.facility_id]
    clinician = base.staff[1 + site * 6]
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
        if study.activity.title == "Complete Blood Count (CBC) Panel"
        and number % 7 == 1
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
    collected = state != "draft"
    collection_at = at + timedelta(minutes=6 + number % 11)
    received_at = collection_at + timedelta(minutes=5 + number % 8)
    sample_status = {"draft": "draft", "unsatisfactory": "unsatisfactory"}.get(
        state, "available"
    )
    collection = {}
    processing = []
    if collected:
        collection = {
            "quantity": study.tube.type_tested["container"]["minimum_volume"][
                "quantity"
            ],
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
        if (
            study.tube.type_collected["code"] in {"SER", "PLAS"}
            and state != "unsatisfactory"
        ):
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
    if state in {"draft", "unsatisfactory"}:
        return order, None
    # Reporting takes place after accession; preliminary values precede the final sign-off.
    moment = received_at + timedelta(minutes=35 + number % 29)
    previous_value = None
    if state == "corrected":
        first = study.analytes[0]
        column = _sample_column(number, len(first.values))
        previous_value = first.values[(column + 1) % len(first.values)]
    if preliminary or state == "corrected":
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


def admission_results(stay, test):
    """Measured values that define an admission, such as a positive dengue antigen."""
    if not stay:
        return None
    admission = stay[0]
    values = {}
    if admission.diagnosis.code == DENGUE_CODE:
        values["75377-2"] = "Positive"
    if admission.trend and admission.trend[0] == test:
        values[admission.trend[1]] = admission.trend[2][0]
    return values


def load_specimens(base):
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
        test, reason = INDICATIONS.get(
            code, ("metabolic", "Baseline renal function and electrolytes.")
        )
        study = base.lab_catalogue[encounter.facility_id][test]
        at = datetime.fromisoformat(encounter.period["start"]) + timedelta(
            minutes=12 + i % 8
        )
        stay = base.stays[i]
        closed = (
            i == 0
            or encounter.pk in original_visits
            or encounter.status != "in_progress"
            or report_ids[i] in old_final_ids
            # Admission bloods are reported within the first day on the ward.
            or bool(stay and stay[0].days >= 1)
        )
        state = (
            ("corrected" if i % 16 == 0 else "final")
            if closed
            else ("draft", "registered", "partial")[i % 3]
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
            preliminary=closed and i % 6 == 0,
            overrides=admission_results(stay, test),
        )
        base.service_requests.append(order)
        base.reports.append(report)
    for site, facility in enumerate(base.facilities):
        candidates = [enc for enc in base.encounters if enc.facility_id == facility.pk][
            :18
        ]
        for j, encounter in enumerate(candidates):
            at = datetime.fromisoformat(encounter.period["start"]) + timedelta(
                minutes=3
            )
            for index, test in enumerate(
                ("cbc", "glucose", ("lipid", "urine", "a1c", "metabolic")[j % 4])
            ):
                # Keep the CBC/glucose worklist keys written by the original fixture.
                key = f"{site}-{test}-{j}"
                keys = LabKeys(
                    f"tube-order-{key}",
                    f"tube-sample-{key}",
                    f"tube-report-{key}",
                    f"tube-reading-{key}",
                    f"tube-previous-{key}",
                )
                state = (
                    "draft",
                    "registered",
                    "partial",
                    "unsatisfactory",
                    "final",
                    "final",
                )[(j + index + site) % 6]
                if encounter.status == "completed":
                    state = "final"
                _seed_order(
                    base,
                    encounter,
                    base.lab_catalogue[facility.pk][test],
                    keys,
                    state,
                    7 * j + index + site,
                    ADDITIONAL_REASONS[test],
                    at + timedelta(minutes=index),
                )


def load_diagnostic_history(base):
    for i, encounter in enumerate(base.encounters):
        actor = encounter.created_by or base.staff[0]
        at = datetime.fromisoformat(encounter.period["start"])
        observed, case = base.conditions[i], base.cases[i]
        # An acute visit records what the patient reported. Without listed
        # symptoms, the presenting complaint is the diagnosis itself.
        complaints = () if case.chronic else (case.symptoms or (None,))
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
        if previous:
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

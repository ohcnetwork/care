"""Use the facility test catalogue to populate collection worklists and clinical history."""

from datetime import datetime, timedelta

from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.healthcare_service import HealthcareService
from care.emr.models.resource_category import ResourceCategory
from care.emr.models.specimen_definition import SpecimenDefinition
from care.fixtures.base import slugify
from care.fixtures.constants import LAB_TESTS

BLOOD_TESTS = {
    "Complete Blood Count (CBC) Panel": "cbc",
    "Fasting Blood Glucose": "glucose",
}


def _activity(facility, title):
    return ActivityDefinition.objects.filter(
        facility=facility,
        latest=True,
        deleted=False,
        slug=ActivityDefinition.calculate_slug_from_facility(
            facility.external_id, slugify(title)
        ),
    )


def _category(base, facility, resource_type):
    existing = ResourceCategory.objects.filter(
        facility=facility, title="Lab Tests", resource_type=resource_type, deleted=False
    ).first()
    return existing or base.create_resource_category(
        facility.external_id, "Lab Tests", resource_type
    )


def _add_test(base, site, facility, test):
    """Extend smaller facilities with the same catalogue definition as the primary lab."""
    location = base.locations[site][2]
    facility_id = facility.external_id
    lab = (
        HealthcareService.objects.filter(
            facility=facility, internal_type="lab", deleted=False
        )
        .order_by("pk")
        .first()
    )
    if lab is None:
        lab = base.create_healthcare_service(
            facility_id,
            name="Pathology Lab",
            internal_type="lab",
            styling_metadata={"careIcon": "microscope"},
            locations=[location.external_id],
        )
        lab_id = lab.id
    else:
        lab_id = lab.external_id
    base.create_lab_test(
        facility_id,
        test,
        service_id=lab_id,
        location_id=location.external_id,
        charge_category_slug=_category(base, facility, "charge_item_definition").slug,
        activity_category_slug=_category(base, facility, "activity_definition").slug,
    )


def load_specimens(base):
    for site, facility in enumerate(base.facilities):
        candidates = [enc for enc in base.encounters if enc.facility_id == facility.pk][
            :18
        ]
        for test in LAB_TESTS:
            title = test["activity"]["title"]
            if title not in BLOOD_TESTS:
                continue
            slug = BLOOD_TESTS[title]
            activities = _activity(facility, title).select_related("healthcare_service")
            if not activities.exists():
                _add_test(base, site, facility, test)
            activity = activities.get()
            tube = SpecimenDefinition.objects.get(pk=activity.specimen_requirements[0])
            for j, encounter in enumerate(candidates):
                # Keep the first five active orders open for the collection queue.
                finished = encounter.status == "completed" or (j >= 5 and j % 3 == 0)  # noqa: PLR2004
                at = datetime.fromisoformat(encounter.period["start"]) + timedelta(
                    minutes=3
                )
                request = base.put(
                    "emr.ServiceRequest",
                    f"tube-order-{site}-{slug}-{j}",
                    facility=facility,
                    patient=encounter.patient,
                    encounter=encounter,
                    title=activity.title,
                    category="laboratory",
                    intent="order",
                    priority="urgent" if j % 7 == 1 else "routine",
                    status="completed" if finished else "active",
                    occurance=at,
                    code=activity.code,
                    locations=activity.locations,
                    healthcare_service=activity.healthcare_service,
                    activity_definition=activity,
                    requester=base.staff[0],
                )
                base.stamp(request, at)
                sample = base.put(
                    "emr.Specimen",
                    f"tube-sample-{site}-{slug}-{j}",
                    facility=facility,
                    patient=encounter.patient,
                    encounter=encounter,
                    service_request=request,
                    specimen_definition=tube,
                    specimen_type=tube.type_collected,
                    status="available" if finished else "draft",
                    accession_identifier=f"LAB-{site + 1}-{slug.upper()}-{j + 1:03d}",
                    received_time=at + timedelta(minutes=12) if finished else None,
                    collection={
                        "quantity": tube.type_tested["container"]["minimum_volume"][
                            "quantity"
                        ],
                        "collector": str(base.staff[0].external_id),
                        "collected_date_time": (at + timedelta(minutes=8)).isoformat(),
                    }
                    if finished
                    else {},
                )
                base.stamp(sample, at + timedelta(minutes=12 if finished else 1))


def load_diagnostic_history(base):
    for i, encounter in enumerate(base.encounters):
        actor = encounter.created_by or base.staff[0]
        at = datetime.fromisoformat(encounter.period["start"])
        if i % 6 in (0, 1, 4, 5):
            observed = base.conditions[i]
            symptom = base.put(
                "emr.Condition",
                f"visit-symptom-{i}",
                patient=encounter.patient,
                encounter=encounter,
                category="problem_list_item",
                code=observed.code,
                body_site=observed.body_site,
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
            glucose = _activity(previous.facility, "Fasting Blood Glucose").get()
            previous_at = datetime.fromisoformat(previous.period["start"]) + timedelta(
                minutes=12
            )
            older_order = base.put(
                "emr.ServiceRequest",
                f"followup-prior-order-{i}",
                patient=encounter.patient,
                encounter=previous,
                facility=previous.facility,
                title="Prior glucose measurement",
                category="laboratory",
                status="completed",
                intent="order",
                priority="routine",
                requester=actor,
                code=glucose.code,
                occurance=previous_at,
                locations=glucose.locations,
                healthcare_service=glucose.healthcare_service,
                activity_definition=glucose,
                note="Baseline investigation from the previous visit.",
            )
            base.stamp(older_order, previous_at)
        final = base.reports[i]
        if final and i % 6 == 0:
            preliminary = base.put(
                "emr.DiagnosticReport",
                f"preliminary-{i}",
                patient=encounter.patient,
                encounter=encounter,
                facility=encounter.facility,
                service_request=base.service_requests[i],
                status="preliminary",
                category=final.category,
                code=final.code,
                conclusion="Specimen received. Final review is pending.",
                created_by=actor,
                updated_by=actor,
            )
            base.stamp(preliminary, at + timedelta(minutes=45))

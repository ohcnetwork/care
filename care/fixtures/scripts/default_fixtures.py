import os
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from care.emr.models.encounter import Encounter
from care.emr.resources.encounter.constants import StatusChoices
from care.emr.resources.location.spec import (
    FacilityLocationFormChoices,
    FacilityLocationModeChoices,
    FacilityLocationOperationalStatusChoices,
)
from care.emr.resources.organization.spec import OrganizationTypeChoices
from care.fixtures.billing import load_billing
from care.fixtures.constants import (
    DEFAULT_AVAILABILITY,
    FACILITY_DEPARTMENTS,
    INVENTORY_ITEMS,
    LAB_TESTS,
    MANAGING_ORG_USERS,
    HealthcareServiceInternalType,
)
from care.fixtures.context import care_fixture_context, fixture_time
from care.fixtures.scripts.billing import load_visit_accounts
from care.fixtures.scripts.charting import load_bedside_records
from care.fixtures.scripts.clinical import (
    seed_clinical,
    seed_history,
    seed_referrals,
)
from care.fixtures.scripts.cohort import DefaultCohort, lock_cohort
from care.fixtures.scripts.configuration import load_configuration
from care.fixtures.scripts.diagnostics import load_diagnostic_history, load_specimens
from care.fixtures.scripts.foundation import (
    DEFAULT_USERS,
    PRIMARY_FACILITY,
    SECONDARY_FACILITY,
    existing_foundation,
    materialize_foundation,
    remember_foundation,
)
from care.fixtures.scripts.medications import load_medication_history
from care.fixtures.scripts.network import seed_network
from care.fixtures.scripts.operations import (
    STOCK_APPOINTMENT_NOTES,
    load_clinic_sessions,
    load_stock_movements,
)
from care.fixtures.scripts.profiles import (
    DEPARTMENT_PROFILES,
    EQUIPMENT,
    ERNAKULAM,
    KERALA,
    PATIENTS,
    PRIMARY_SITE,
    REFERRAL_SITE,
    ROOM_PROFILES,
    SUPPLIERS,
    staff_details,
)
from care.fixtures.scripts.questionnaires import load_questionnaires
from care.fixtures.scripts.reports import load_documents


def log(message):
    print(message)  # noqa: T201


def create_foundation(base, clinic_time=None):  # noqa: PLR0915
    password = "Ohcn@123"

    geo_organization = base.create_organization(
        org_type=OrganizationTypeChoices.govt.value, name="Kerala", metadata=KERALA
    )
    base.create_organization(
        org_type=OrganizationTypeChoices.govt.value,
        parent=geo_organization.id,
        name="Ernakulam",
        metadata=ERNAKULAM,
    )
    suppliers = [
        base.create_organization(
            org_type=OrganizationTypeChoices.product_supplier.value, name=name
        )
        for name in SUPPLIERS
    ]
    role_org_names = [
        "Volunteer",
        "Doctor",
        "Staff",
        "Nurse",
        "Administrator",
        "Facility Admin",
    ]
    role_orgs = {}
    for name in role_org_names:
        role_orgs[name] = base.create_organization(
            org_type=OrganizationTypeChoices.role.value, name=name
        )
    log("Loading organizations completed")

    facility = base.create_facility(
        geo_organization.id,
        name=PRIMARY_FACILITY,
        facility_type="Private Hospital",
        **PRIMARY_SITE,
    )
    facility_id = facility.id
    log("Loading facility completed")

    existing = base.get_facility_organizations(facility_id)
    departments = {}
    admin_org = next((o for o in existing if o.name == "Administration"), None)
    if admin_org:
        departments["Administration"] = admin_org
    for name in FACILITY_DEPARTMENTS:
        departments[name] = base.create_facility_organization(
            facility_id,
            name=name,
            org_type="dept",
            description=DEPARTMENT_PROFILES[name],
        )
    general_medicine = departments["General Medicine"]
    log("Loading departments completed")

    ward = base.create_location(
        facility_id,
        name="Ward A",
        description=ROOM_PROFILES["Ward A"],
        form=FacilityLocationFormChoices.wa.value,
        mode=FacilityLocationModeChoices.kind.value,
        organizations=[general_medicine.id],
    )
    for idx in range(1, 6):
        base.create_location(
            facility_id,
            name=f"Bed {idx}",
            description=f"General medicine observation bed {idx} in {ward.name}.",
            parent=ward.id,
            form=FacilityLocationFormChoices.bd.value,
            mode=FacilityLocationModeChoices.instance.value,
            operational_status=FacilityLocationOperationalStatusChoices.U.value,
            organizations=[general_medicine.id],
        )
    log("Loading locations completed")

    for label, bedside_name, asset_code in EQUIPMENT:
        base.create_device(
            facility_id,
            registered_name=label,
            user_friendly_name=bedside_name,
            identifier=f"EKM-{asset_code}",
            serial_number=f"SIM-{asset_code}",
        )
    log("Loading devices completed")

    roles = base.get_roles()
    created_users = {}
    for role_name, username in DEFAULT_USERS.items():
        if role_name not in roles or role_name not in role_orgs:
            continue
        user = base.create_user(
            geo_organization.id,
            role_orgs=[
                {
                    "organization": role_orgs[role_name].id,
                    "role": roles[role_name].id,
                }
            ],
            username=username,
            **staff_details(username),
            email=f"{username}@care.test",
            password=password,
        )
        created_users[role_name] = user
    log("Loading users completed")

    clinic_time = clinic_time or timezone.localtime()
    patients = [
        base.create_patient(
            geo_organization.id, **profile.registration(clinic_time.date(), index)
        )
        for index, profile in enumerate(PATIENTS)
    ]
    log("Loading patients completed")

    encounters = {}
    morning = clinic_time.replace(hour=7, minute=0, second=0, microsecond=0)
    for index, patient in enumerate(patients):
        started = (morning + timedelta(minutes=index * 5)).isoformat()
        visit = base.create_encounter(
            patient.id,
            facility_id,
            organizations=[general_medicine.id],
            status=StatusChoices.in_progress.value,
            encounter_class="amb",
            priority="routine",
            period={"start": started},
        )
        # The API stamps the initial status transition with wall-clock time. Keep it
        # consistent with the clinic day without changing the registration timestamp.
        Encounter.objects.filter(external_id=visit.id).update(
            status_history={
                "history": [
                    {"status": StatusChoices.in_progress.value, "moved_at": started}
                ]
            }
        )
        encounters[patient.id] = visit
    log("Loading encounters completed")

    admin_org = departments.get("Administration")
    if admin_org:
        for role_name in ("Facility Admin", "Nurse", "Staff"):
            user = created_users.get(role_name)
            role = roles.get(role_name)
            if user and role:
                base.add_user_to_facility_organization(
                    facility_id, admin_org.id, user.id, role.id
                )
    log("Loading facility organization memberships completed")

    secondary = base.create_facility(
        geo_organization.id,
        name=SECONDARY_FACILITY,
        facility_type="Private Hospital",
        **REFERRAL_SITE,
    )
    log("Loading secondary facility completed")

    base.load_templates_from_file(facility=facility_id)
    log("Loading report templates completed")

    load_lab_definitions(base, facility_id, departments)
    log("Loading lab definitions completed")

    load_inventory(base, facility_id, departments, suppliers, ward)
    log("Loading inventory completed")

    load_billing(base, facility_id, patients, encounters, at=clinic_time)
    log("Loading billing (accounts, charge items, invoices) completed")

    load_scheduling(
        base, facility_id, created_users, patients, departments, roles, clinic_time
    )
    log("Loading scheduling completed")

    setup_managing_organization(base, role_orgs, geo_organization.id, password)
    log("Loading managing organization completed")

    return remember_foundation(
        [facility.id, secondary.id], [encounters[p.id].id for p in patients]
    )


def load_fixtures(api):
    """Extend the standard fixture's facilities, staff, patients and catalogues."""
    # API date validation, appointment availability and age-based tariffs all
    # use the clinic day, including when replaying a historical cohort.
    with DefaultCohort(api).initialize_cohort() as base, fixture_time(base.at):
        identities = base.cohort_metadata
        if not base.cohort_exists:
            identities.update(
                existing_foundation(api) or create_foundation(api, base.at)
            )
        base.anchors = materialize_foundation(identities)
        api.load_questionnaires_from_file([str(base.anchors["geo"].external_id)])
        seed_network(base)
        seed_clinical(base)
        seed_history(base)
        load_questionnaires(base)
        load_specimens(base)
        load_diagnostic_history(base)
        load_bedside_records(base)
        seed_referrals(base)
        for site in range(len(base.facilities)):
            load_stock_movements(base, site)
        load_visit_accounts(base)
        for site in range(len(base.facilities)):
            load_clinic_sessions(base, site)
        load_medication_history(base)
        load_configuration(base)
        if os.environ.get("CARE_DEMO_FILES") == "1":
            load_documents(base)
        log(
            f"Loaded {len(base.patients)} patients across {len(base.facilities)} "
            f"facilities for {base.at.date()}. Open {base.patients[0].name} at "
            f"{base.facilities[0].name} to follow the referral and billing walkthrough."
        )


def load_lab_definitions(base, facility_id, departments):
    laboratory = departments["Laboratory"]
    administration = departments.get("Administration")

    lab_location = base.create_location(
        facility_id,
        name="Bio-Chemistry Lab",
        description=ROOM_PROFILES["Bio-Chemistry Lab"],
        form=FacilityLocationFormChoices.ro.value,
        mode=FacilityLocationModeChoices.kind.value,
        organizations=[laboratory.id],
    )
    base.add_organization_to_location(facility_id, lab_location.id, laboratory.id)
    if administration:
        base.add_organization_to_location(
            facility_id, lab_location.id, administration.id
        )

    lab_charge_category = base.create_resource_category(
        facility_id, "Lab Tests", "charge_item_definition"
    )
    lab_activity_category = base.create_resource_category(
        facility_id, "Lab Tests", "activity_definition"
    )

    lab_service = base.create_healthcare_service(
        facility_id,
        name="Pathology Lab",
        extra_details="Processes outpatient and ward specimens in the Bio-Chemistry Lab. Booking staff can track collection, sample receipt and the final report.",
        managing_organization=laboratory.id,
        internal_type=HealthcareServiceInternalType.lab.value,
        styling_metadata={"careIcon": "microscope"},
        locations=[lab_location.id],
    )

    for test in LAB_TESTS:
        base.create_lab_test(
            facility_id,
            test,
            service_id=lab_service.id,
            location_id=lab_location.id,
            charge_category_slug=lab_charge_category.slug,
            activity_category_slug=lab_activity_category.slug,
        )


def load_inventory(base, facility_id, departments, suppliers, transfer_destination):
    pharmacy = departments["Pharmacy"]

    pharmacy_location = base.create_location(
        facility_id,
        name="Pharmacy",
        description=ROOM_PROFILES["Pharmacy"],
        form=FacilityLocationFormChoices.ro.value,
        mode=FacilityLocationModeChoices.kind.value,
        organizations=[pharmacy.id],
    )

    base.create_healthcare_service(
        facility_id,
        name="Main Pharmacy",
        extra_details="Dispenses outpatient prescriptions and supplies Ward A from the on-site pharmacy.",
        managing_organization=pharmacy.id,
        internal_type=HealthcareServiceInternalType.pharmacy.value,
        styling_metadata={},
        locations=[pharmacy_location.id],
    )

    opening_items = [item for item in INVENTORY_ITEMS if item.get("stock_quantity")]
    category_names = {item["category"] for item in opening_items}
    categories = {}
    for category_name in category_names:
        categories[category_name] = {
            "product_knowledge": base.create_resource_category(
                facility_id, category_name, "product_knowledge"
            ).slug,
            "charge_item_definition": base.create_resource_category(
                facility_id, category_name, "charge_item_definition"
            ).slug,
        }

    supplier_orders = {}
    for idx, supplier in enumerate(suppliers):
        request_order = base.create_request_order(
            facility_id,
            name=f"Initial Stock Request — {supplier.name}",
            destination=pharmacy_location.id,
            supplier=supplier.id,
        )
        delivery_order = base.create_delivery_order(
            facility_id,
            name=f"Initial Stock Delivery — {supplier.name}",
            destination=pharmacy_location.id,
            supplier=supplier.id,
        )
        supplier_orders[idx] = (request_order, delivery_order)

    transfer_seed = None
    for idx, item in enumerate(opening_items):
        request_order, delivery_order = supplier_orders[idx % len(suppliers)]

        product, product_knowledge = base.create_facility_product(
            facility_id,
            item,
            categories[item["category"]],
        )

        supply_request = base.create_supply_request(
            order=request_order.id,
            item=product_knowledge.id,
            quantity=item["stock_quantity"],
        )

        delivery = base.create_supply_delivery(
            order=delivery_order.id,
            supplied_item=product.id,
            supplied_item_quantity=item["stock_quantity"],
            supply_request=supply_request.id,
        )

        base.update_supply_delivery(
            delivery.id, status="completed", order=delivery_order.id
        )

        if transfer_seed is None:
            transfer_seed = (product, item["stock_quantity"])

    if transfer_seed and transfer_destination:
        product, stock_quantity = transfer_seed
        transfer_quantity = max(1, stock_quantity // 4)

        pharmacy_inventory_items = base.list_inventory_items(
            facility_id, pharmacy_location.id
        )
        pharmacy_item = next(
            (
                ii
                for ii in pharmacy_inventory_items
                if ii["product"]["id"] == product.id
            ),
            None,
        )
        if pharmacy_item:
            transfer_request_order = base.create_request_order(
                facility_id,
                name="Ward Top-up Request",
                origin=pharmacy_location.id,
                destination=transfer_destination.id,
            )
            transfer_delivery_order = base.create_delivery_order(
                facility_id,
                name="Ward Top-up Delivery",
                origin=pharmacy_location.id,
                destination=transfer_destination.id,
            )
            transfer_supply_request = base.create_supply_request(
                order=transfer_request_order.id,
                item=product.product_knowledge["id"],
                quantity=transfer_quantity,
            )
            transfer_delivery = base.create_supply_delivery(
                order=transfer_delivery_order.id,
                supplied_inventory_item=pharmacy_item["id"],
                supplied_item_quantity=transfer_quantity,
                supply_request=transfer_supply_request.id,
            )
            base.update_supply_delivery(
                transfer_delivery.id,
                status="completed",
                order=transfer_delivery_order.id,
            )


def setup_managing_organization(base, role_orgs, geo_id, password):
    """Create a managing organization, link it to all role orgs, and assign users."""
    role_org_roles = base.get_role_org_roles()

    managing_org = base.create_organization(
        org_type=OrganizationTypeChoices.role.value, name="Health Department"
    )
    managing_org_id = managing_org.id

    for _name, org in role_orgs.items():
        base.link_managing_org(org.id, managing_org_id)

    for user_def in MANAGING_ORG_USERS:
        role_id = role_org_roles[user_def["role"]].id

        if user_def["action"] == "create":
            user = base.create_user(
                geo_id,
                username=user_def["username"],
                **staff_details(user_def["username"]),
                email=f"{user_def['username']}@care.test",
                password=password,
            )
            base.assign_org_role(managing_org_id, user.id, role_id)

        elif user_def["action"] == "assign":
            user_data = base.get_user(user_def["username"])
            base.assign_org_role(managing_org_id, user_data.id, role_id)


def load_scheduling(
    base, facility_id, created_users, patients, departments, roles, clinic_time
):
    """Create schedules, token slots, queues, and sample appointments."""
    now = clinic_time
    valid_from = (now + timedelta(days=1)).strftime("%Y-%m-%dT00:00:00")
    valid_to = (now + timedelta(days=8)).strftime("%Y-%m-%dT23:59:59")

    doctor = created_users.get("Doctor")
    if not doctor:
        return

    admin_org = departments.get("Administration")
    doctor_role = roles.get("Doctor")
    if admin_org and doctor_role:
        base.add_user_to_facility_organization(
            facility_id, admin_org.id, doctor.id, doctor_role.id
        )

    base.create_schedule(
        facility_id,
        resource_type="practitioner",
        resource_id=doctor.id,
        name="Doctor Consultation Schedule",
        valid_from=valid_from,
        valid_to=valid_to,
        availabilities=[DEFAULT_AVAILABILITY],
    )

    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    base.create_token_queue(
        facility_id,
        resource_type="practitioner",
        resource_id=doctor.id,
        date=tomorrow,
    )
    base.create_token_sub_queue(
        facility_id,
        resource_type="practitioner",
        resource_id=doctor.id,
        name="Consultation Room 1",
    )
    base.create_token_category(
        facility_id,
        resource_type="practitioner",
        name="General Consultation",
        shorthand="GEN",
    )

    slots_response = base.get_slots_for_day(
        facility_id,
        resource_type="practitioner",
        resource_id=doctor.id,
        day=tomorrow,
    )
    slots = slots_response.get("results", [])
    if slots:
        booked_patients = patients[: min(3, len(patients), len(slots))]
        for idx, patient in enumerate(booked_patients):
            base.create_appointment(
                facility_id,
                slot_id=slots[idx].id,
                patient_id=patient.id,
                note=STOCK_APPOINTMENT_NOTES[idx],
            )


if __name__ == "__main__":
    # Serialize the default load before syncing roles or creating the fixture admin.
    with transaction.atomic():
        lock_cohort()
        with care_fixture_context() as base:
            load_fixtures(base)

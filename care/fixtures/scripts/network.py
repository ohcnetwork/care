"""Extend the default facility network with connected clinical and operational teams."""

import os

from django.conf import settings

from care.emr.models.device import Device
from care.emr.models.organization import (
    FacilityOrganization,
    FacilityOrganizationUser,
    Organization,
)
from care.fixtures.scripts.casebook import ROOMS, WARDS
from care.fixtures.scripts.foundation import (
    LEGACY_CLINIC_NAME,
    LEGACY_PRIMARY_NAME,
    LEGACY_SECONDARY_NAME,
    rename_legacy_site,
)
from care.fixtures.scripts.profiles import (
    DEPARTMENT_PROFILES,
    EQUIPMENT,
    ERNAKULAM,
    FAMILY_CLINIC,
    KERALA,
    PRIMARY_SITE,
    REFERRAL_SITE,
    ROOM_PROFILES,
)
from care.security.models import RoleModel

DEPARTMENTS = (
    "General Medicine",
    "Cardiology",
    "Laboratory",
    "Pharmacy",
    "Central Stores",
)
LOCATIONS = (
    "Outpatient Medicine",
    "Specialty Review",
    "Diagnostic Services",
    "Pharmacy",
    "Central Stores",
)
STAFF_ROLES = (
    "Doctor",
    "Nurse",
    "Staff",
    "Administrator",
    "Volunteer",
    "Facility Admin",
)
# Specialist-site and community-clinic rosters follow STAFF_ROLES in order.
SATELLITE_STAFF = (
    ("Nikhil", "Menon", "male"),
    ("Saira", "Yusuf", "female"),
    ("Anoop", "Sivan", "male"),
    ("Veena", "Mathew", "female"),
    ("Riya", "Das", "female"),
    ("Arvind", "Rao", "male"),
    ("Meera", "Nair", "female"),
    ("Manoj", "Paul", "male"),
    ("Fahima", "Ali", "female"),
    ("Dev", "Sadanandan", "male"),
    ("Neethu", "Ravi", "female"),
    ("Hari", "Soman", "male"),
)


# Username, name, gender, role and department for each site's wider clinical team.
SPECIALISTS = (
    (
        ("care-dr-rajeev", "Rajeev", "Menon", "male", "Doctor", "Emergency"),
        ("care-dr-susan", "Susan", "Kurian", "female", "Doctor", "Pediatrics"),
        (
            "care-dr-priya",
            "Priya",
            "Raghavan",
            "female",
            "Doctor",
            "Obstetrics & Gynecology",
        ),
        ("care-dr-ashraf", "Mohammed", "Ashraf", "male", "Doctor", "Orthopedics"),
        ("care-dr-jacob", "Thomas", "Jacob", "male", "Doctor", "Cardiology"),
        ("care-dr-lakshmi", "Lakshmi", "Pillai", "female", "Doctor", "Radiology"),
        ("care-nurse-bindu", "Bindu", "Mathew", "female", "Nurse", "General Medicine"),
        ("care-nurse-jincy", "Jincy", "Varghese", "female", "Nurse", "Emergency"),
        ("care-nurse-reshma", "Reshma", "Salim", "female", "Nurse", "Pediatrics"),
        (
            "care-nurse-shiny",
            "Shiny",
            "Joseph",
            "female",
            "Nurse",
            "Obstetrics & Gynecology",
        ),
        ("care-lab-ajith", "Ajith", "Kumar", "male", "Staff", "Laboratory"),
        ("care-pharm-sneha", "Sneha", "George", "female", "Pharmacist", "Pharmacy"),
        ("care-dr-asha", "Asha", "Menon", "female", "Doctor", "General Surgery"),
        ("care-dr-binu", "Binu", "Kurian", "male", "Doctor", "General Medicine"),
    ),
    (
        ("care-dr-kuruvilla", "George", "Kuruvilla", "male", "Doctor", "Cardiology"),
        ("care-dr-anil", "Anil", "Narayanan", "male", "Doctor", "Neurology"),
        ("care-dr-sherin", "Sherin", "Abraham", "female", "Doctor", "Emergency"),
        ("care-dr-vinod", "Vinod", "Shenoy", "male", "Doctor", "Orthopedics"),
        ("care-nurse-deepthi", "Deepthi", "Raj", "female", "Nurse", "Cardiology"),
        ("care-nurse-jomon", "Jomon", "Peter", "male", "Nurse", "Emergency"),
        ("care-pharm-anju", "Anju", "Thomas", "female", "Pharmacist", "Pharmacy"),
    ),
    (
        ("care-dr-ramesh", "Ramesh", "Pai", "male", "Doctor", "General Medicine"),
        ("care-nurse-sindhu", "Sindhu", "Babu", "female", "Nurse", "General Medicine"),
        ("care-pharm-nivin", "Nivin", "John", "male", "Pharmacist", "Pharmacy"),
    ),
)


def fill_missing(record, values):
    changes = {
        key: value
        for key, value in values.items()
        if value and not getattr(record, key)
    }
    if changes:
        for key, value in changes.items():
            setattr(record, key, value)
        record.save(update_fields=list(changes))


def enrich_stock_foundation(base):
    primary, secondary = base.anchors["facilities"]
    for facility, profile, legacy in (
        (primary, PRIMARY_SITE, LEGACY_PRIMARY_NAME),
        (secondary, REFERRAL_SITE, LEGACY_SECONDARY_NAME),
    ):
        rename_legacy_site(facility, legacy, profile["name"])
        fill_missing(facility, {"description": profile["description"]})
    geo = base.anchors["geo"]
    if geo.name == "Kerala":
        fill_missing(geo, {"metadata": KERALA})
        district = Organization.objects.filter(
            parent=geo,
            name="Ernakulam",
            org_type="govt",
            created_by=base.user,
            created_date__range=(geo.created_date, primary.created_date),
        ).first()
        if district:
            fill_missing(district, {"metadata": ERNAKULAM})
    for name, department in base.anchors["departments"].items():
        if department.name == name:
            fill_missing(department, {"description": DEPARTMENT_PROFILES[name]})
    for name, room in base.anchors["locations"].items():
        if room.name == name:
            fill_missing(room, {"description": ROOM_PROFILES[name]})

    # An original bootstrap created these five numbered devices between the two
    # facilities, with generated DEV- identifiers and blank detailed asset fields.
    # Keep the original identifier and any locally edited equipment profile.
    numbered_assets = {
        f"Device {index}": row for index, row in enumerate(EQUIPMENT, start=1)
    }
    originals = Device.objects.filter(
        facility=primary,
        created_by=base.user,
        registered_name__in=numbered_assets,
        created_date__range=(primary.created_date, secondary.created_date),
        identifier__regex=r"^DEV-[0-9]{4}$",
    )
    for device in originals:
        if any(
            (
                device.user_friendly_name,
                device.serial_number,
                device.manufacturer,
                device.model_number,
            )
        ):
            continue
        label, bedside_name, _ = numbered_assets[device.registered_name]
        device.registered_name = label
        device.user_friendly_name = bedside_name
        device.save(update_fields=["registered_name", "user_friendly_name"])


def site_for_encounter(base, encounter):
    return base.site_by_facility[encounter.facility_id]


def attending_clinician(base, encounter):
    site = site_for_encounter(base, encounter)
    for user_id in encounter.care_team_users:
        if user_id in base.clinicians:
            return base.clinicians[user_id]
    return base.staff[1 + site * len(STAFF_ROLES)]


def provider_profile(index, role):
    qualifications = []
    if role == "Doctor":
        degree = settings.USER_QUALIFICATION_DEGREES[0]
        qualifications.append(
            {
                "registration_number": f"DEMO-{index:04}",
                "issuer": "Simulation Training Council",
                "degree": {"system": degree["system"], "code": degree["code"]},
                "meta": {},
            }
        )
    languages = ("eng", ("mal", "hin", "tam")[index % 3])
    communication = [
        {
            "language": {"code": language, "system": "urn:iso:std:iso:639:-3"},
            "preferred": offset == 0,
            "proficiency": "C1",
        }
        for offset, language in enumerate(languages)
    ]
    return {"communication": communication, "qualifications": qualifications}


def set_staff_login(user, created):
    """Named staff have no password unless CARE_FIXTURE_STAFF_PASSWORD sets one."""
    password = os.environ.get("CARE_FIXTURE_STAFF_PASSWORD")
    if password:
        user.set_password(password)
    elif created:
        user.set_unusable_password()
    else:
        return
    user.save(update_fields=["password"])


def load_staff(base):
    # The existing admin retains their credentials and is the author of shared settings.
    base.staff.append(base.user)
    for site in range(len(base.facilities)):
        for offset, role_name in enumerate(STAFF_ROLES):
            index = 1 + site * len(STAFF_ROLES) + offset
            profile = provider_profile(index, role_name)
            if site == 0:
                user = base.anchors["users"][role_name]
                # Fill missing fixture profile details without replacing edits or changing the login.
                fill_missing(user, profile)
            else:
                username = f"care-fixture-staff-{index:02}"
                first_name, last_name, gender = SATELLITE_STAFF[
                    (site - 1) * len(STAFF_ROLES) + offset
                ]
                user, created = base.put_with_status(
                    "users.User",
                    f"staff-{index}",
                    initial_fields={
                        "username": username,
                        "first_name": first_name,
                        "last_name": last_name,
                        "email": f"{username}@example.invalid",
                        "is_active": True,
                        "gender": gender,
                        "prefix": "Dr" if role_name == "Doctor" else "",
                        **profile,
                    },
                )
                set_staff_login(user, created)
                if not created:
                    fill_missing(user, profile)
            base.staff.append(user)
    service, created = base.put_with_status(
        "users.User",
        "staff-19",
        initial_fields={
            "username": "care-fixture-integration",
            "first_name": "Laboratory",
            "last_name": "Results Interface",
            "is_service_account": True,
            "is_active": True,
            "email": "integration@example.invalid",
        },
    )
    if created:
        service.set_unusable_password()
        service.save(update_fields=["password"])
    base.staff.append(service)


def load_site_rooms(base, site, facility):
    primary = site == 0
    departments = dict(base.anchors["departments"]) if primary else {}
    base.departments.append(departments)
    known_rooms = base.anchors["locations"] if primary else {}
    room_fields = {
        "facility": facility,
        "mode": "kind",
        "status": "active",
        "operational_status": "O",
        "system_availability_status": "available",
        "form": "ro",
    }
    building = base.put(
        "emr.FacilityLocation",
        f"building-{site}",
        **(room_fields | {"form": "bu"}),
        initial_fields={
            "name": "Main Building",
            "description": ROOM_PROFILES["Main Building"],
        },
    )
    teams, rooms = [], []
    clinic_rooms = list(zip(DEPARTMENTS, LOCATIONS, strict=True))
    if site == 2:  # noqa: PLR2004 -- the family health centre.
        clinic_rooms[1] = ("General Medicine", "Chronic Disease Clinic")
    for index, (department, room_name) in enumerate(clinic_rooms):
        team = departments.get(department)
        if team is None:
            team = base.put(
                "emr.FacilityOrganization",
                f"team-{site}-{index}",
                facility=facility,
                name=department,
                parent=facility.default_internal_organization,
                org_type="dept",
                initial_fields={"description": DEPARTMENT_PROFILES[department]},
            )
        departments[department] = team
        anchor_name = "Bio-Chemistry Lab" if department == "Laboratory" else room_name
        room = known_rooms.get(anchor_name)
        usage = (
            "store" if department in {"Pharmacy", "Central Stores"} else "consumption"
        )
        if room is None:
            room = base.put(
                "emr.FacilityLocation",
                f"location-{site}-{index}",
                **room_fields,
                initial_fields={
                    "name": room_name,
                    "description": ROOM_PROFILES[room_name],
                },
                parent=building,
                inventory_usage=usage,
            )
            base.put(
                "emr.FacilityLocationOrganization",
                f"location-org-{site}-{index}",
                organization=team,
                location=room,
            )
        elif room.inventory_usage == "none":
            # Original fixture rooms predate their inventory roles.
            room.inventory_usage = usage
            room.save(update_fields=["inventory_usage"])
        teams.append(team)
        rooms.append(room)

    anchored_beds = list(base.anchors["beds"]) if primary else []
    ward = base.put(
        "emr.FacilityLocation",
        f"observation-unit-{site}",
        **(room_fields | {"form": "wa"}),
        initial_fields={"name": "Short-stay Observation Unit"},
        parent=building,
        description="Short-stay assessment and monitoring before discharge or referral.",
    )
    _share_location(base, f"observation-unit-{site}", ward, facility, teams[0])
    new_beds = []
    for i in range(3):
        bed, created = base.put_with_status(
            "emr.FacilityLocation",
            f"bed-{site}-{i}",
            facility=facility,
            parent=ward,
            form="bd",
            mode="instance",
            initial_fields={
                "name": f"Observation bay {i + 1:02}",
                "description": f"Short-stay observation space {i + 1} for monitored reviews.",
                "status": "active",
                "operational_status": "U",
                "system_availability_status": "available",
            },
        )
        new_beds.append(bed)
        if created:
            base.new_admission_beds.add(bed.pk)
    # Keep the original Ward A beds available for transfers.
    base.beds.append(new_beds + anchored_beds)
    base.teams.append(teams)
    base.locations.append(rooms)
    load_specialists(base, site, facility, departments)
    load_wards(base, site, facility, building, departments, new_beds)
    for index, role_name in enumerate(STAFF_ROLES):
        user = base.staff[1 + len(STAFF_ROLES) * site + index]
        if role_name in ("Administrator", "Volunteer", "Facility Admin"):
            org = facility.default_internal_organization
        else:
            org = departments[
                "Laboratory" if role_name == "Staff" else "General Medicine"
            ]
        if not org:
            continue
        if not FacilityOrganizationUser.objects.filter(
            organization=org, user=user
        ).exists():
            base.put(
                "emr.FacilityOrganizationUser",
                f"team-member-{site}-{index}",
                organization=org,
                user=user,
                role=RoleModel.objects.get(name=role_name),
            )
    facility.sync_cache()


def department(base, site, facility, departments, name):
    """Use the stock department where one exists; the other sites gain their own."""
    team = (
        departments.get(name)
        or FacilityOrganization.objects.filter(
            facility=facility, name=name, org_type="dept"
        ).first()
    )
    departments[name] = team or base.put(
        "emr.FacilityOrganization",
        f"team-{site}-{name.lower().replace(' ', '-')}",
        facility=facility,
        name=name,
        parent=facility.default_internal_organization,
        org_type="dept",
        initial_fields={"description": DEPARTMENT_PROFILES[name]},
    )
    return departments[name]


def _share_location(base, key, location, facility, team):
    """Open a unit to its own department and to the facility-wide administration team."""
    for suffix, organization in (
        ("org", team),
        ("root", facility.default_internal_organization),
    ):
        if organization:
            base.put(
                "emr.FacilityLocationOrganization",
                f"{key}-{suffix}",
                organization=organization,
                location=location,
            )


def load_specialists(base, site, facility, departments):
    """Named consultants, ward nurses and technicians for each department."""
    consultants = {}
    for order, (username, first, last, gender, role, team_name) in enumerate(
        SPECIALISTS[site]
    ):
        profile = provider_profile(40 + site * 20 + order, role)
        user, created = base.put_with_status(
            "users.User",
            f"specialist-{site}-{order}",
            initial_fields={
                "username": username,
                "first_name": first,
                "last_name": last,
                "email": f"{username}@example.invalid",
                "is_active": True,
                "gender": gender,
                "prefix": "Dr" if role == "Doctor" else "",
                "geo_organization": base.geo,
                **profile,
            },
        )
        set_staff_login(user, created)
        team = department(base, site, facility, departments, team_name)
        if not FacilityOrganizationUser.objects.filter(
            organization=team, user=user
        ).exists():
            base.put(
                "emr.FacilityOrganizationUser",
                f"specialist-member-{site}-{order}",
                organization=team,
                user=user,
                role=RoleModel.objects.get(name=role),
            )
        if role == "Doctor":
            base.clinicians[user.pk] = user
            consultants.setdefault(team_name, user)
        elif team_name == "Pharmacy":
            base.pharmacists[site] = user
    base.specialists.append(consultants)
    # The site's own role accounts can open every unit, as at the first hospital.
    root = facility.default_internal_organization
    for index, role_name in enumerate(STAFF_ROLES):
        user = base.staff[1 + len(STAFF_ROLES) * site + index]
        if (
            site
            and root
            and role_name in ("Doctor", "Nurse", "Facility Admin")
            and not FacilityOrganizationUser.objects.filter(
                organization=root, user=user
            ).exists()
        ):
            base.put(
                "emr.FacilityOrganizationUser",
                f"root-member-{site}-{index}",
                organization=root,
                user=user,
                role=RoleModel.objects.get(name=role_name),
            )


def load_wards(base, site, facility, building, departments, observation_beds):
    """Add the inpatient units, procedure rooms and their beds for one site."""
    wards = {"OBS": (observation_beds, base.teams[site][0])}
    shared = {
        "facility": facility,
        "status": "active",
        "system_availability_status": "available",
    }
    for order, (name, owner, description) in enumerate(ROOMS[site]):
        room = base.put(
            "emr.FacilityLocation",
            f"room-{site}-{order}",
            **shared,
            form="ro",
            mode="kind",
            parent=building,
            operational_status="O",
            initial_fields={"name": name, "description": description},
        )
        _share_location(
            base,
            f"room-{site}-{order}",
            room,
            facility,
            department(base, site, facility, departments, owner),
        )
    for code, name, count, owner, description in WARDS[site]:
        team = department(base, site, facility, departments, owner)
        ward = base.put(
            "emr.FacilityLocation",
            f"ward-{site}-{code}",
            **shared,
            form="wa",
            mode="kind",
            parent=building,
            operational_status="O",
            initial_fields={"name": name, "description": description},
        )
        _share_location(base, f"ward-{site}-{code}", ward, facility, team)
        beds = []
        for number in range(1, count + 1):
            bed, created = base.put_with_status(
                "emr.FacilityLocation",
                f"ward-bed-{site}-{code}-{number}",
                facility=facility,
                parent=ward,
                form="bd",
                mode="instance",
                initial_fields={
                    "name": f"{code}-{number:02}",
                    "description": f"{name} bed {number}.",
                    "status": "active",
                    "operational_status": "U",
                    "system_availability_status": "available",
                },
            )
            beds.append(bed)
            if created:
                base.new_admission_beds.add(bed.pk)
        wards[code] = (beds, team)
    base.wards.append(wards)


def seed_network(base):
    base.new_admission_beds = set()
    base.wards, base.specialists, base.clinicians = [], [], {}
    enrich_stock_foundation(base)
    base.geo = base.anchors["geo"]
    base.facilities.extend(base.anchors["facilities"])
    clinic = base.put(
        "facility.Facility",
        "facility-2",
        initial_fields={
            "facility_type": 802,
            "geo_organization": base.geo,
            "is_public": True,
            "verified": True,
            "is_active": True,
            "created_by": base.user,
            **FAMILY_CLINIC,
            "features": [],
        },
    )
    rename_legacy_site(clinic, LEGACY_CLINIC_NAME, FAMILY_CLINIC["name"])
    # Earlier fixtures stored this exact generated address and clinic description.
    if (
        clinic.address == f"20 Garden Road, {base.geo.name}"
        and clinic.pincode == FAMILY_CLINIC["pincode"]
    ):
        clinic.address = FAMILY_CLINIC["address"]
        clinic.save(update_fields=["address"])
    if clinic.description == "Family medicine and community follow-up":
        clinic.description = FAMILY_CLINIC["description"]
        clinic.save(update_fields=["description"])
    fill_missing(
        clinic,
        {field: FAMILY_CLINIC[field] for field in ("description", "phone_number")},
    )
    base.facilities.append(clinic)
    base.site_by_facility = {
        facility.pk: site for site, facility in enumerate(base.facilities)
    }
    load_staff(base)
    for site, facility in enumerate(base.facilities):
        load_site_rooms(base, site, facility)

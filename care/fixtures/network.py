"""Extend the default facility network with connected clinical and operational teams."""

from django.conf import settings

from care.emr.models.organization import FacilityOrganizationUser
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
FIRST_NAMES = (
    "Sana",
    "Dev",
    "Rina",
    "Arun",
    "Veena",
    "Jay",
    "Ira",
    "Rahul",
    "Rekha",
    "Neil",
    "Pia",
    "Kiran",
)
LAST_NAMES = ("Pillai", "Menon", "Sen", "Rao", "Shah", "Nair", "Dutta", "Sethi", "Paul")


def site_for_encounter(base, encounter):
    return base.site_by_facility[encounter.facility_id]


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
                changes = {
                    field: value
                    for field, value in profile.items()
                    if value and not getattr(user, field)
                }
                for field, value in changes.items():
                    setattr(user, field, value)
                if changes:
                    user.save(update_fields=list(changes))
            else:
                username = f"care-fixture-staff-{index:02}"
                user = base.put(
                    "users.User",
                    f"staff-{index}",
                    username=username,
                    first_name=FIRST_NAMES[(index - 1) % len(FIRST_NAMES)],
                    last_name=LAST_NAMES[index % len(LAST_NAMES)],
                    email=f"{username}@example.invalid",
                    is_active=True,
                    gender="female" if index % 2 == 0 else "male",
                    **profile,
                )
                if user.has_usable_password():
                    user.set_unusable_password()
                    user.save(update_fields=["password"])
            base.staff.append(user)
    service = base.put(
        "users.User",
        "staff-19",
        username="care-fixture-integration",
        first_name="Demo",
        last_name="Integration",
        is_service_account=True,
        is_active=True,
        email="integration@example.invalid",
    )
    if service.has_usable_password():
        service.set_unusable_password()
        service.save(update_fields=["password"])
    base.staff.append(service)


def load_site_rooms(base, site, facility):
    primary = site == 0
    departments = base.anchors["departments"] if primary else {}
    known_rooms = base.anchors["locations"] if primary else {}
    room_fields = {
        "facility": facility,
        "mode": "kind",
        "status": "active",
        "operational_status": "O",
        "system_availability_status": "available",
        "form": "ro",
        "description": "",
    }
    building = base.put(
        "emr.FacilityLocation",
        f"building-{site}",
        **(room_fields | {"name": "Main Building", "form": "bu"}),
    )
    teams, rooms = [], []
    for index, (department, room_name) in enumerate(
        zip(DEPARTMENTS, LOCATIONS, strict=True)
    ):
        team = departments.get(department)
        if team is None:
            team = base.put(
                "emr.FacilityOrganization",
                f"team-{site}-{index}",
                facility=facility,
                name=department,
                parent=facility.default_internal_organization,
                org_type="dept",
            )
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
                name=room_name,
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
    ward = known_rooms.get("Ward A", rooms[1])
    new_beds = []
    for i in range(max(3, 8 - len(anchored_beds))):
        bed, created = base.put_with_status(
            "emr.FacilityLocation",
            f"bed-{site}-{i}",
            facility=facility,
            name=f"Observation bay {i + 1:02}",
            parent=ward,
            form="bd",
            mode="instance",
            description="",
            initial_fields={
                "status": "active",
                "operational_status": "U",
                "system_availability_status": "available",
            },
        )
        new_beds.append(bed)
        if created:
            base.new_admission_beds.add(bed.pk)
    # The added observation bays carry fixture admissions. Ward A's existing beds retain their assignments.
    base.beds.append(new_beds + anchored_beds)
    base.teams.append(teams)
    base.locations.append(rooms)
    for index, role_name in enumerate(STAFF_ROLES):
        user = base.staff[1 + len(STAFF_ROLES) * site + index]
        org = teams[index % len(teams)]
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


def seed_network(base):
    base.new_admission_beds = set()
    base.geo = base.anchors["geo"]
    base.facilities.extend(base.anchors["facilities"])
    base.facilities.append(
        base.put(
            "facility.Facility",
            "facility-2",
            name="Harborview Family Clinic",
            facility_type=802,
            geo_organization=base.geo,
            is_public=True,
            verified=True,
            is_active=True,
            address=f"20 Garden Road, {base.geo.name}",
            pincode=682002,
            created_by=base.user,
            description="Family medicine and community follow-up",
            features=[3],
        )
    )
    base.site_by_facility = {
        facility.pk: site for site, facility in enumerate(base.facilities)
    }
    load_staff(base)
    for site, facility in enumerate(base.facilities):
        load_site_rooms(base, site, facility)

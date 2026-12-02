from django.conf import settings

from care.security.models import RoleModel
from care.security.roles.role import FACILITY_ADMIN_ROLE

SITES = (
    "Cedar Grove Community Hospital",
    "Meridian Specialty Centre",
    "Harborview Family Clinic",
)
TEAMS = (
    "Outpatient Medicine",
    "Specialty Review",
    "Diagnostic Services",
    "Pharmacy",
    "Central Stores",
)
FIRST = (
    "Anita",
    "Ravi",
    "Leela",
    "Vikram",
    "Meera",
    "Nikhil",
    "Sara",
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
LAST = ("Pillai", "Menon", "Sen", "Rao", "Shah", "Nair", "Dutta", "Sethi", "Paul")


def seed_network(ctx):
    service_account_index = 1 + 6 * len(
        SITES
    )  # The presenter and the clinical teams precede the integration user.
    for i in range(service_account_index + 1):
        first, last = (
            ("Asha", "Menon") if i == 0 else (FIRST[(i - 1) % 18], LAST[(i * 5) % 9])
        )
        username = "care31_presenter" if i == 0 else f"care31_staff_{i:02}"
        service = i == service_account_index
        user = ctx.put(
            "users.User",
            f"staff-{i}",
            username=username,
            first_name="Demo" if service else first,
            last_name="Integration" if service else last,
            email=f"{username}@example.invalid",
            is_active=True,
            is_superuser=i == 0,
            is_staff=False,
            is_service_account=service,
            phone_number="",
            gender="female" if i % 2 == 0 else "male",
            communication=[]
            if service
            else [
                {
                    "language": {"code": lang, "system": "urn:iso:std:iso:639:-3"},
                    "preferred": j == 0,
                    "proficiency": "C1",
                }
                for j, lang in enumerate(("eng", ("mal", "hin", "tam")[i % 3]))
            ],
            qualifications=[]
            if service or i % 3
            else [
                {
                    "registration_number": f"DEMO-{i:04}",
                    "issuer": "Simulation Training Council",
                    "degree": {
                        k: v
                        for k, v in settings.USER_QUALIFICATION_DEGREES[0].items()
                        if k in ("system", "code")
                    },
                    "meta": {},
                }
            ],
        )
        if i == 0:
            if not user.check_password(ctx.password):
                user.set_password(ctx.password)
                user.save(update_fields=["password"])
        elif user.has_usable_password():
            user.set_unusable_password()
            user.save(update_fields=["password"])
        ctx.staff.append(user)

    district = ctx.put(
        "emr.Organization",
        "district",
        name="Greenwater District",
        org_type="govt",
        metadata={"country": "India", "govt_org_type": "district"},
    )
    for f, name in enumerate(SITES):
        facility = ctx.put(
            "facility.Facility",
            f"facility-{f}",
            name=name,
            facility_type=(803, 2, 802)[f],
            geo_organization=district,
            is_public=True,
            verified=True,
            is_active=True,
            description=(
                "Community medicine and referral services",
                "Specialist consultations and diagnostic services",
                "Family medicine and community follow-up",
            )[f],
            address=f"{10 + f * 5} Garden Road, Greenwater District",
            phone_number="",
            pincode=682000 + f,
            features=([1, 3, 5], [1, 3, 6], [3])[f],
        )
        ctx.facilities.append(facility)
        teams, locs, beds = [], [], []
        base = {
            "facility": facility,
            "mode": "kind",
            "status": "active",
            "operational_status": "O",
            "system_availability_status": "available",
            "form": "ro",
            "description": "",
        }
        building = ctx.put(
            "emr.FacilityLocation",
            f"building-{f}",
            **(base | {"name": "Main Building", "form": "bu"}),
        )
        for j, team_name in enumerate(TEAMS):
            team = ctx.put(
                "emr.FacilityOrganization",
                f"team-{f}-{j}",
                facility=facility,
                name=team_name,
                parent=facility.default_internal_organization,
                org_type="dept",
            )
            loc = ctx.put(
                "emr.FacilityLocation",
                f"location-{f}-{j}",
                **base,
                name=team_name,
                parent=building,
                inventory_usage=(
                    "consumption",
                    "consumption",
                    "consumption",
                    "store",
                    "store",
                )[j],
            )
            ctx.put(
                "emr.FacilityLocationOrganization",
                f"location-org-{f}-{j}",
                organization=team,
                location=loc,
            )
            teams.append(team)
            locs.append(loc)
        for j in range(8):
            bed = ctx.put(
                "emr.FacilityLocation",
                f"bed-{f}-{j}",
                **(
                    base
                    | {
                        "name": f"Observation bay {j + 1:02}",
                        "parent": locs[1],
                        "form": "bd",
                        "mode": "instance",
                        "operational_status": "U",
                    }
                ),
            )
            beds.append(bed)
        role = RoleModel.objects.get(name=FACILITY_ADMIN_ROLE.name)
        for j in range(6):
            ctx.put(
                "emr.FacilityOrganizationUser",
                f"team-member-{f}-{j}",
                organization=teams[j % 5],
                user=ctx.staff[1 + 6 * f + j],
                role=role,
            )
        facility.sync_cache()
        ctx.teams.append(teams)
        ctx.locations.append(locs)
        ctx.beds.append(beds)
    ctx.geo = district

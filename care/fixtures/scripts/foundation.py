"""Find the original API-created fixture records and retain their public identities."""

from django.core.management import CommandError
from django.db.models.functions import Lower, Trim

from care.emr.models.encounter import Encounter
from care.emr.models.location import FacilityLocation
from care.emr.models.organization import FacilityOrganization
from care.facility.models.facility import Facility
from care.fixtures.constants import FACILITY_DEPARTMENTS
from care.fixtures.scripts.profiles import PRIMARY_SITE, REFERRAL_SITE
from care.users.models import User

LEGACY_PRIMARY_NAME = "FACILITY WITH PATIENTS"
LEGACY_SECONDARY_NAME = "SECONDARY FACILITY"
LEGACY_CLINIC_NAME = "Harborview Family Clinic"
DEFAULT_USERS = {
    "Doctor": "care-doctor",
    "Staff": "care-staff",
    "Nurse": "care-nurse",
    "Administrator": "care-admin",
    "Volunteer": "care-volunteer",
    "Facility Admin": "care-fac-admin",
}
STOCK_PATIENTS = 10
STOCK_BEDS = 5


def check_site_name(name, external_id=None):
    if (
        Facility.objects.alias(normalized_name=Lower(Trim("name")))
        .filter(normalized_name=name.strip().lower())
        .exclude(external_id=external_id)
        .exists()
    ):
        message = f"Another facility already uses the default fixture name {name!r}."
        raise CommandError(message)


def rename_legacy_site(site, legacy, current):
    if site.name in {legacy, current}:
        check_site_name(current, site.external_id)
        if site.name == legacy:
            site.name = current
            site.save(update_fields=["name"])


def existing_foundation(base):
    """Find the original fixture by its clinical records before it has saved IDs."""
    # The stock administrator is attached to the primary site's Administration
    # organization. Its biochemistry lab is created just after the second site.
    labs = FacilityLocation.objects.filter(
        name="Bio-Chemistry Lab",
        facility__created_by=base.user,
        facility__geo_organization__name="Kerala",
        facility__default_internal_organization__facilityorganizationuser__user__username=DEFAULT_USERS[
            "Facility Admin"
        ],
    ).select_related("facility")
    if not labs:
        if Facility.objects.filter(
            name__in=[LEGACY_PRIMARY_NAME, LEGACY_SECONDARY_NAME]
        ).exists():
            raise CommandError(
                "Could not identify the two original default fixture facilities."
            )
        for profile in (PRIMARY_SITE, REFERRAL_SITE):
            check_site_name(profile["name"])
        return None
    if len(labs) != 1:
        raise CommandError(
            "Could not identify the two original default fixture facilities."
        )
    lab = labs[0]
    primary = lab.facility
    candidates = Facility.objects.filter(
        pk__gt=primary.pk,
        created_by=base.user,
        geo_organization=primary.geo_organization,
        created_date__range=(primary.created_date, lab.created_date),
    )
    if len(candidates) != 1:
        raise CommandError(
            "Could not identify the two original default fixture facilities."
        )
    secondary = candidates[0]
    # The original secondary had no visits or staff assignments to identify it.
    # A different facility in the creation window is not enough evidence.
    if secondary.name not in {LEGACY_SECONDARY_NAME, REFERRAL_SITE["name"]}:
        raise CommandError(
            "Could not identify the original default fixture secondary facility."
        )

    period = (primary.created_date, secondary.created_date)
    visits = list(
        Encounter.objects.filter(
            facility=primary,
            created_by=base.user,
            created_date__range=period,
            patient__created_by=base.user,
            patient__geo_organization_id=primary.geo_organization_id,
            patient__created_date__range=period,
            encounterorganization__organization__name="General Medicine",
            encounterorganization__organization__facility=primary,
        )
        .select_related("patient")
        .order_by("pk")
    )
    if (
        len(visits) != STOCK_PATIENTS
        or len({v.patient_id for v in visits}) != STOCK_PATIENTS
    ):
        raise CommandError(
            "Could not uniquely identify the ten visits from the original default fixture."
        )
    return remember_foundation(
        [primary.external_id, secondary.external_id], [v.external_id for v in visits]
    )


def named_ids(rows, names):
    identities = {obj.name: str(obj.external_id) for obj in rows}
    if len(rows) != len(names) or set(identities) != set(names):
        message = f"Missing or ambiguous default fixture records: {', '.join(names)}."
        raise CommandError(message)
    return identities


def remember_foundation(facility_ids, encounter_ids):
    primary = Facility.objects.get(external_id=facility_ids[0])
    departments = [*FACILITY_DEPARTMENTS, "Administration"]
    locations = ["Ward A", "Bio-Chemistry Lab", "Pharmacy"]
    users = {
        u.username: str(u.external_id)
        for u in User.objects.filter(
            username__in=DEFAULT_USERS.values(),
            geo_organization_id=primary.geo_organization_id,
        )
    }
    if set(users) != set(DEFAULT_USERS.values()):
        raise CommandError("The default fixture's six role users are required.")
    rooms = FacilityLocation.objects.filter(facility=primary)
    location_ids = named_ids(rooms.filter(name__in=locations), locations)
    beds = list(
        rooms.filter(
            parent__external_id=location_ids["Ward A"],
            name__in=[f"Bed {i + 1}" for i in range(STOCK_BEDS)],
        )
        .order_by("pk")
        .values_list("external_id", flat=True)
    )
    if len(beds) != STOCK_BEDS:
        raise CommandError("Could not identify the five default Ward A beds.")
    return {
        "facilities": [str(pk) for pk in facility_ids],
        "visits": [str(pk) for pk in encounter_ids],
        "users": {role: users[name] for role, name in DEFAULT_USERS.items()},
        "departments": named_ids(
            FacilityOrganization.objects.filter(facility=primary, name__in=departments),
            departments,
        ),
        "locations": location_ids,
        "beds": [str(pk) for pk in beds],
    }


def resolve_ids(queryset, identities):
    rows = {
        str(obj.external_id): obj for obj in queryset.filter(external_id__in=identities)
    }
    try:
        return [rows[key] for key in identities]
    except KeyError as missing:
        message = f"Missing saved default fixture {queryset.model.__name__} {missing.args[0]}."
        raise CommandError(message) from missing


def materialize_foundation(saved):
    facilities = resolve_ids(
        Facility.objects.select_related("geo_organization"), saved["facilities"]
    )
    encounters = resolve_ids(
        Encounter.objects.select_related("patient"), saved["visits"]
    )
    anchors = {
        "geo": facilities[0].geo_organization,
        "facilities": facilities,
        "visits": [(enc.patient, enc) for enc in encounters],
        "beds": resolve_ids(FacilityLocation.objects.all(), saved["beds"]),
    }
    for key, model in (
        ("departments", FacilityOrganization),
        ("locations", FacilityLocation),
        ("users", User),
    ):
        by_name = saved[key]
        anchors[key] = dict(
            zip(
                by_name,
                resolve_ids(model.objects.all(), list(by_name.values())),
                strict=True,
            )
        )
    return anchors

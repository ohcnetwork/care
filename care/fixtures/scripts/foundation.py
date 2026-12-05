"""Find the original API-created fixture records and retain their public identities."""

from django.core.management import CommandError

from care.emr.models.encounter import Encounter
from care.emr.models.location import FacilityLocation
from care.emr.models.organization import FacilityOrganization
from care.facility.models.facility import Facility
from care.fixtures.constants import FACILITY_DEPARTMENTS
from care.users.models import User

PRIMARY_FACILITY = "FACILITY WITH PATIENTS"
SECONDARY_FACILITY = "SECONDARY FACILITY"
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


def existing_foundation(base):
    """Recognize the original fixture's single ordered batch of ten active visits.

    Facility names alone are insufficient. Only adopt visits authored by the
    fixture admin, between creation of the two facilities, with the original
    geography and General Medicine membership. Subsequent patients are excluded.
    """
    names = (PRIMARY_FACILITY, SECONDARY_FACILITY)
    sites = Facility.objects.filter(name__in=names)
    if not sites.exists():
        return None
    primary = sites.filter(name=PRIMARY_FACILITY, created_by=base.user).first()
    secondary = sites.filter(name=SECONDARY_FACILITY, created_by=base.user).first()
    if (
        sites.count() != len(names)
        or not primary
        or not secondary
        or not primary.geo_organization_id
        or primary.geo_organization_id != secondary.geo_organization_id
        or primary.geo_organization.name != "Kerala"
    ):
        raise CommandError(
            "Could not identify the two original default fixture facilities."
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

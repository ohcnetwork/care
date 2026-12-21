"""OPD schedules and booked appointments for every doctor who signs in to the
AIIMS demo (the Doctor personas in ``people.py``).

Run it on an instance that already has the AIIMS demo:

    python manage.py load_fixtures --path care/fixtures/aiims/doctor_schedules.py

Each doctor gets a Monday-Saturday 09:00-13:00 schedule from today for four
weeks, then appointments for today and the next six days. It is safe to rerun:
a doctor whose demo schedule already covers today keeps it, and a day that
already has bookings for a doctor is left alone. Run it again after four weeks
for a fresh schedule.

Every seeded patient is still admitted, so appointments go to outpatients: ones
these scripts registered earlier with no active encounter at that facility, then
new registrations (with the next UHID). The today's-encounters script opens an
encounter for each appointment that has started.
"""

from datetime import datetime, timedelta
from itertools import count

from django.utils import timezone

from care.emr.models.encounter import Encounter
from care.emr.models.organization import Organization
from care.emr.models.patient import Patient, PatientIdentifierConfig
from care.emr.models.scheduling.booking import TokenBooking
from care.emr.models.scheduling.schedule import Schedule
from care.emr.resources.encounter.constants import COMPLETED_CHOICES
from care.facility.models import Facility
from care.fixtures.aiims import people, sites
from care.fixtures.aiims.seed import (
    BLOOD_GROUPS,
    FIRST_FEMALE,
    FIRST_MALE,
    LOCALITIES,
    SURNAMES,
    UHID_START,
    patient_phone,
)
from care.fixtures.context import care_fixture_context, fixture_time
from care.users.models import User

SCHEDULE_NAME = "OPD consultation (demo)"
SCHEDULE_DAYS = 28
BOOKING_DAYS = 7  # today and the next six days
BOOKINGS_PER_DAY = 6
SLOT_MINUTES = 15
OPD_HOURS = ("09:00:00", "13:00:00")
WORKDAYS = range(6)  # CARE's day_of_week: 0 is Monday
OUTPATIENT = "aiims_outpatient"  # Patient.meta key; its value is the site key
NOTES = (
    "Follow-up visit",
    "Review with reports",
    "New referral",
    "Medication review",
    "Post-discharge review",
)


def log(message):
    print(message)  # noqa: T201


def doctors():
    """(persona, user, facility, site) for each Doctor persona."""
    by_key = {site.key: site for site in sites.SITES}
    for persona in people.PERSONAS:
        if persona.role == "Doctor":
            site = by_key[persona.facility]
            yield (
                persona,
                User.objects.get(username=persona.username),
                Facility.objects.get(name=site.name),
                site,
            )


def free_patients(site, facility, day):
    """Outpatients of the site with no active encounter at the facility and no
    booking there that day, in an order that shifts each day."""
    encounters = Encounter.objects.filter(facility=facility)
    patients = list(
        Patient.objects.filter(**{f"meta__{OUTPATIENT}": site.key})
        .exclude(
            id__in=encounters.exclude(status__in=COMPLETED_CHOICES).values("patient")
        )
        .exclude(
            id__in=TokenBooking.objects.filter(
                token_slot__resource__facility=facility,
                token_slot__start_datetime__date=day,
            ).values("patient")
        )
        .order_by("id")
    )
    if not patients:
        return []
    start = day.toordinal() * 7 % len(patients)
    return patients[start:] + patients[:start]


def register(api, site):
    """A new outpatient at the site, numbered like the seed's registrations."""
    n = Patient.objects.count()
    female = n % 2
    names = FIRST_FEMALE if female else FIRST_MALE
    first = names[n * 7 % len(names)]
    district = next(g.name for g in sites.GEO_AREAS if g.key == site.geo)
    uhid = PatientIdentifierConfig.objects.get(config__display="UHID")
    record = api.create_patient(
        str(Organization.objects.get(org_type="govt", name=district).external_id),
        name=f"{first} {SURNAMES[n * 11 % len(SURNAMES)]}",
        gender="female" if female else "male",
        phone_number=patient_phone(n),
        address=f"{LOCALITIES[n % len(LOCALITIES)]}, {district}",
        pincode=site.pincode,
        date_of_birth=f"{1950 + n * 13 % 55}-{1 + n % 12:02}-{1 + n % 28:02}",
        blood_group=BLOOD_GROUPS[n % len(BLOOD_GROUPS)],
        identifiers=[
            {"config": str(uhid.external_id), "value": str(UHID_START - 1 + n + 1)}
        ],
    )
    patient = Patient.objects.get(external_id=record.id)
    patient.meta = {**patient.meta, OUTPATIENT: site.key}
    patient.save(update_fields=["meta"])
    return patient


def outpatients(api, site, facility, day):
    """Free outpatients first, then new registrations, without end."""
    yield from free_patients(site, facility, day)
    for _ in count():
        yield register(api, site)


def demo_schedule(user, facility, today):
    return Schedule.objects.filter(
        resource__user=user,
        resource__facility=facility,
        name=SCHEDULE_NAME,
        valid_from__date__lte=today,
        valid_to__date__gte=today,
    ).first()


def create_schedule(api, user, facility, today):
    if demo_schedule(user, facility, today):
        return False
    valid_to = today + timedelta(days=SCHEDULE_DAYS - 1)
    api.create_schedule(
        str(facility.external_id),
        resource_type="practitioner",
        resource_id=str(user.external_id),
        name=SCHEDULE_NAME,
        valid_from=f"{today}T00:00:00",
        valid_to=f"{valid_to}T23:59:59",
        availabilities=[
            {
                "name": "OPD",
                "slot_type": "appointment",
                "slot_size_in_minutes": SLOT_MINUTES,
                "tokens_per_slot": 1,
                "reason": "OPD consultation",
                "availability": [
                    {
                        "day_of_week": day,
                        "start_time": OPD_HOURS[0],
                        "end_time": OPD_HOURS[1],
                    }
                    for day in WORKDAYS
                ],
            }
        ],
    )
    return True


def book_day(api, user, facility, day, patients):
    """Book a spread of the day's slots; return how many were booked."""
    booked = TokenBooking.objects.filter(
        token_slot__resource__user=user,
        token_slot__resource__facility=facility,
        token_slot__start_datetime__date=day,
    )
    if booked.exists():
        return 0
    slots = api.get_slots_for_day(
        str(facility.external_id),
        resource_type="practitioner",
        resource_id=str(user.external_id),
        day=str(day),
    ).get("results", [])
    if not slots:
        return 0  # Sunday, or past the schedule
    step = max(1, len(slots) // BOOKINGS_PER_DAY)
    made = 0
    for index, slot in enumerate(slots[::step][:BOOKINGS_PER_DAY]):
        patient = next(patients)
        api.create_appointment(
            str(facility.external_id),
            slot_id=slot.id,
            patient_id=str(patient.external_id),
            note=NOTES[index % len(NOTES)],
        )
        made += 1
    return made


def load(api):
    now = timezone.localtime()
    today = now.date()
    staff = list(doctors())
    created = sum(create_schedule(api, user, f, today) for _, user, f, _ in staff)
    log(f"{created} doctor schedules created ({len(staff) - created} already set)")
    booked = 0
    # The booking API refuses slots that have started, so book on a midnight
    # clock: today's early slots stay bookable whatever the hour.
    with fixture_time(
        timezone.make_aware(datetime.combine(today, datetime.min.time()))
    ):
        for offset in range(BOOKING_DAYS):
            day = today + timedelta(days=offset)
            pools = {}
            for _, user, facility, site in staff:
                if facility.id not in pools:
                    pools[facility.id] = outpatients(api, site, facility, day)
                booked += book_day(api, user, facility, day, pools[facility.id])
    log(
        f"{booked} appointments booked from {today} to {today + timedelta(days=BOOKING_DAYS - 1)}"
    )


if __name__ == "__main__":
    with care_fixture_context() as base:
        load(base)

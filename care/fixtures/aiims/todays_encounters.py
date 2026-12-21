"""Today's OPD encounters for every doctor who signs in to the AIIMS demo.

Run it on an instance that already has the AIIMS demo, after
``doctor_schedules.py`` if you want appointments checked in:

    python manage.py load_fixtures --path care/fixtures/aiims/todays_encounters.py

For each Doctor persona it opens an encounter for every appointment booked with
them today whose slot has started (the appointment links to the encounter), then
adds walk-ins (free outpatients, then new registrations) until the doctor has
``MIN_PER_DOCTOR`` patients today. The two
most recent are in consultation and the rest are completed. Emergency doctors
get emergency encounters; everyone else gets OPD (ambulatory) ones.

It is safe to rerun: a doctor who already has today's encounters is skipped.
Run it each morning for a fresh day; it first completes earlier days' demo
visits that were left in consultation.
"""

from datetime import datetime, timedelta

from django.utils import timezone

from care.emr.models.encounter import Encounter
from care.emr.models.organization import FacilityOrganization
from care.emr.models.scheduling.booking import TokenBooking
from care.emr.resources.encounter.constants import COMPLETED_CHOICES
from care.fixtures.aiims.doctor_schedules import doctors, outpatients
from care.fixtures.aiims.seed import SNOMED, coding
from care.fixtures.context import care_fixture_context

MIN_PER_DOCTOR = 4
IN_CONSULTATION = 2  # the most recent visits are still open
VISIT_MINUTES = 15
WALK_IN_GAP = timedelta(minutes=20)
MARK = "aiims_daily"  # Encounter.meta key; its value is the day


def log(message):
    print(message)  # noqa: T201


def has_active_encounter(patient, facility):
    return (
        Encounter.objects.filter(patient=patient, facility=facility)
        .exclude(status__in=COMPLETED_CHOICES)
        .exists()
    )


def visits(api, user, facility, site, today, now, taken):
    """(start, patient, booking) for the doctor's visits today, oldest first."""
    bookings = TokenBooking.objects.filter(
        token_slot__resource__user=user,
        token_slot__resource__facility=facility,
        token_slot__start_datetime__date=today,
        token_slot__start_datetime__lte=now,
        status="booked",
    ).select_related("token_slot", "patient")
    out = []
    for booking in bookings.order_by("token_slot__start_datetime"):
        if booking.patient_id in taken or has_active_encounter(
            booking.patient, facility
        ):
            continue
        taken.add(booking.patient_id)
        out.append((booking.token_slot.start_datetime, booking.patient, booking))
    # Free outpatients (none booked today), then new registrations.
    walk_ins = (p for p in outpatients(api, site, facility, today) if p.id not in taken)
    for gap in range(1, MIN_PER_DOCTOR - len(out) + 1):
        patient = next(walk_ins)
        taken.add(patient.id)
        out.append((now - gap * WALK_IN_GAP, patient, None))
    return sorted(out, key=lambda visit: visit[0])


def open_encounter(api, persona, user, facility, dept, visit, in_progress, today):
    start, patient, booking = visit
    emergency = "Emergency" in persona.department
    status = "in_progress" if in_progress else "completed"
    period = {"start": start.isoformat()}
    if not in_progress:
        period["end"] = (start + timedelta(minutes=VISIT_MINUTES)).isoformat()
    record = api.create_encounter(
        str(patient.external_id),
        str(facility.external_id),
        organizations=[str(dept.external_id)],
        status=status,
        encounter_class="emer" if emergency else "amb",
        priority="emergency" if emergency else "routine",
        period=period,
        **({"appointment": str(booking.external_id)} if booking else {}),
    )
    encounter = Encounter.objects.get(external_id=record.id)
    encounter.care_team = [
        {
            "user_id": user.pk,
            "role": coding(SNOMED, "158965000", "Medical practitioner"),
        }
    ]
    encounter.status_history = {
        "history": [{"status": status, "moved_at": period["start"]}]
    }
    encounter.meta = {**encounter.meta, MARK: str(today), "doctor": user.username}
    encounter.created_by = encounter.updated_by = user
    encounter.save(
        update_fields=[
            "care_team",
            "status_history",
            "meta",
            "created_by",
            "updated_by",
        ]
    )
    Encounter.objects.filter(pk=encounter.pk).update(created_date=start)
    if booking:
        booking.status = "in_consultation" if in_progress else "fulfilled"
        booking.save(update_fields=["status"])


def close_earlier_days(today):
    """Complete earlier days' demo visits left in consultation, so doctors'
    lists don't fill up with yesterday's open encounters."""
    stale = Encounter.objects.filter(
        **{f"meta__{MARK}__lt": str(today)}, status="in_progress"
    ).select_related("appointment")
    for encounter in stale:
        end = datetime.fromisoformat(encounter.period["start"]) + timedelta(
            minutes=VISIT_MINUTES
        )
        encounter.status = "completed"
        encounter.period = {**encounter.period, "end": end.isoformat()}
        encounter.status_history["history"].append(
            {"status": "completed", "moved_at": end.isoformat()}
        )
        encounter.save(update_fields=["status", "period", "status_history"])
        if encounter.appointment:
            encounter.appointment.status = "fulfilled"
            encounter.appointment.save(update_fields=["status"])
    return len(stale)


def load(api):
    now = timezone.localtime()
    today = now.date()
    closed = close_earlier_days(today)
    if closed:
        log(f"{closed} earlier visits still in consultation marked completed")
    taken = {}  # facility id -> patients already seen today
    made = skipped = 0
    for persona, user, facility, site in doctors():
        if Encounter.objects.filter(
            facility=facility,
            **{f"meta__{MARK}": str(today)},
            meta__doctor=user.username,
        ).exists():
            skipped += 1
            continue
        dept = FacilityOrganization.objects.get(
            facility=facility, name=persona.department
        )
        seen = taken.setdefault(
            facility.id,
            set(
                Encounter.objects.filter(
                    facility=facility, **{f"meta__{MARK}": str(today)}
                ).values_list("patient_id", flat=True)
            ),
        )
        todays = visits(api, user, facility, site, today, now, seen)
        for index, visit in enumerate(todays):
            in_progress = index >= len(todays) - IN_CONSULTATION
            open_encounter(
                api, persona, user, facility, dept, visit, in_progress, today
            )
        made += len(todays)
    log(f"{made} encounters opened for {today} ({skipped} doctors already had theirs)")


if __name__ == "__main__":
    with care_fixture_context() as base:
        load(base)

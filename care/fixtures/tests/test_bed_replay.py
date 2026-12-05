from datetime import timedelta

from django.core.management import call_command
from django.utils import timezone

from care.emr.models.location import FacilityLocationEncounter
from care.fixtures.base import CareFixtureBase
from care.fixtures.scripts.clinical import seed_visit
from care.fixtures.scripts.cohort import DefaultCohort
from care.fixtures.scripts.network import load_site_rooms
from care.utils.tests.base import CareAPITestBase


class AdmissionReplayTests(CareAPITestBase):
    def setUp(self):
        super().setUp()
        call_command("sync_permissions_roles")
        self.actor = self.create_user()
        self.facility = self.create_facility(self.actor)
        self.geo = self.create_organization()
        self.at = timezone.now()

    def seed_admission(self):
        base = DefaultCohort(CareFixtureBase(self.client))
        base.at = self.at
        base.geo = self.geo
        base.facilities = [self.facility]
        base.staff = [self.actor] * 7
        base.anchors = {"locations": {}, "departments": {}, "beds": []}
        base.teams, base.locations, base.beds = [], [], []
        base.wards, base.specialists, base.clinicians = [], [], {}
        base.new_admission_beds = set()
        load_site_rooms(base, 0, self.facility)
        _, encounter, _ = seed_visit(base, 13, 0, self.actor, self.actor)
        return encounter, base.beds[0]

    @staticmethod
    def place(encounter, bed, at):
        assignment = FacilityLocationEncounter.objects.create(
            encounter=encounter, location=bed, status="active", start_datetime=at
        )
        encounter.current_location = bed
        encounter.save(update_fields=["current_location"])
        bed.current_encounter = encounter
        bed.system_availability_status, bed.operational_status = "reserved", "O"
        bed.save(
            update_fields=[
                "current_encounter",
                "system_availability_status",
                "operational_status",
            ]
        )
        return assignment

    def test_moved_patient_and_new_occupant_keep_their_beds(self):
        encounter, beds = self.seed_admission()
        first = FacilityLocationEncounter.objects.get(
            encounter=encounter, status="active"
        )
        original, destination = first.location, beds[0]
        end = first.start_datetime + timedelta(hours=1)
        first.status, first.end_datetime = "completed", end
        first.save()
        moved = self.place(encounter, destination, end)
        other = self.create_encounter(
            self.create_patient(),
            self.facility,
            self.facility.default_internal_organization,
        )
        replacement = self.place(other, original, end)
        self.seed_admission()
        for expected, bay, assignment in [
            (encounter, destination, moved),
            (other, original, replacement),
        ]:
            expected.refresh_from_db()
            bay.refresh_from_db()
            self.assertEqual(expected.current_location_id, bay.pk)
            self.assertEqual(bay.current_encounter_id, expected.pk)
            self.assertEqual(
                (bay.system_availability_status, bay.operational_status),
                ("reserved", "O"),
            )
            self.assertEqual(
                FacilityLocationEncounter.objects.get(location=bay, status="active").pk,
                assignment.pk,
            )
        first.refresh_from_db()
        self.assertEqual((first.status, first.end_datetime), ("completed", end))

    def test_discharged_encounter_stays_closed_and_bed_stays_vacant(self):
        encounter, _ = self.seed_admission()
        first = FacilityLocationEncounter.objects.get(
            encounter=encounter, status="active"
        )
        bed = first.location
        end = first.start_datetime + timedelta(hours=2)
        first.status, first.end_datetime = "completed", end
        first.save()
        encounter.status, encounter.current_location = "discharged", None
        encounter.period = {"end": end.isoformat()}
        encounter.status_history["history"].append(
            {"status": "discharged", "moved_at": end.isoformat()}
        )
        encounter.save()
        (
            bed.current_encounter,
            bed.system_availability_status,
            bed.operational_status,
        ) = None, "available", "U"
        bed.save()
        self.seed_admission()
        encounter.refresh_from_db()
        bed.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual((first.status, first.end_datetime), ("completed", end))
        self.assertEqual(
            (encounter.status, encounter.current_location_id), ("discharged", None)
        )
        self.assertEqual(encounter.period["end"], end.isoformat())
        self.assertEqual(
            encounter.status_history["history"][-1]["status"], "discharged"
        )
        self.assertEqual(
            (
                bed.current_encounter_id,
                bed.system_availability_status,
                bed.operational_status,
            ),
            (None, "available", "U"),
        )
        self.assertFalse(
            FacilityLocationEncounter.objects.filter(
                encounter=encounter, status="active"
            ).exists()
        )

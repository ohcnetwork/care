import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import StringIO
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db.models import Count, F
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from care.emr.models.account import Account
from care.emr.models.activity_definition import ActivityDefinition
from care.emr.models.allergy_intolerance import AllergyIntolerance
from care.emr.models.charge_item import ChargeItem
from care.emr.models.condition import Condition
from care.emr.models.device import Device
from care.emr.models.diagnostic_report import DiagnosticReport
from care.emr.models.encounter import Encounter
from care.emr.models.invoice import Invoice
from care.emr.models.location import FacilityLocation
from care.emr.models.medication_dispense import MedicationDispense
from care.emr.models.medication_request import MedicationRequest
from care.emr.models.notes import NoteMessage
from care.emr.models.observation import Observation
from care.emr.models.observation_definition import ObservationDefinition
from care.emr.models.patient import Patient
from care.emr.models.payment_reconciliation import PaymentReconciliation
from care.emr.models.procedure import Procedure
from care.emr.models.product import Product
from care.emr.models.questionnaire import Questionnaire
from care.emr.models.referral import Referral
from care.emr.models.scheduling.booking import TokenBooking
from care.emr.models.specimen import Specimen
from care.emr.resources.charge_item.apply_charge_item_definition import (
    apply_charge_item_definition,
)
from care.facility.models.facility import Facility
from care.fixtures.context import care_fixture_context
from care.fixtures.scripts.cohort import cohort_options, stable_id
from care.fixtures.scripts.default_fixtures import create_foundation
from care.users.models import User

STOCK_LAB_ACTIVITIES = (
    "Complete Blood Count (CBC) Panel",
    "Fasting Blood Glucose",
    "Lipid Panel",
    "Urinalysis",
)


def original_lab_definitions(facility):
    return {
        lab.title: (
            lab.external_id,
            set(
                ObservationDefinition.objects.filter(
                    pk__in=lab.observation_result_requirements
                ).values_list("external_id", flat=True)
            ),
        )
        for lab in ActivityDefinition.objects.filter(
            facility=facility, title__in=STOCK_LAB_ACTIVITIES, latest=True
        )
    }


def billed_history(visits):
    accounts = Account.objects.filter(primary_encounter_id__in=visits).order_by("pk")
    invoices = Invoice.objects.filter(account__in=accounts).order_by("pk")
    payments = PaymentReconciliation.objects.filter(account__in=accounts).order_by("pk")
    return {
        "accounts": list(
            accounts.values_list(
                "external_id", "patient_id", "primary_encounter_id", "total_balance"
            )
        ),
        "invoices": list(
            invoices.values_list(
                "external_id",
                "account_id",
                "patient_id",
                "number",
                "status",
                "total_gross",
            )
        ),
        "payments": list(
            payments.values_list(
                "external_id",
                "facility_id",
                "account_id",
                "target_invoice_id",
                "amount",
            )
        ),
    }


class LoadFixtureCommandTests(SimpleTestCase):
    @override_settings(IS_PRODUCTION=True)
    def test_production_guard_runs_before_fixture_code(self):
        with TemporaryDirectory() as folder:
            script = Path(folder) / "fixture.py"
            script.write_text(
                "raise AssertionError('fixture executed')", encoding="utf-8"
            )
            with self.assertRaisesMessage(CommandError, "production"):
                call_command(
                    "load_fixtures", path=script, stdout=StringIO(), stderr=StringIO()
                )

    @override_settings(IS_PRODUCTION=False)
    def test_custom_path_runs_only_the_requested_script_as_main(self):
        with TemporaryDirectory() as folder:
            script = Path(folder) / "example.py"
            script.write_text(
                "from pathlib import Path\n"
                "if __name__ == '__main__':\n"
                "    Path(__file__).with_suffix('.result').write_text('loaded')\n",
                encoding="utf-8",
            )
            call_command("load_fixtures", path=script, stdout=StringIO())
            self.assertEqual(script.with_suffix(".result").read_text(), "loaded")


class CohortOptionsTests(SimpleTestCase):
    def test_first_load_defaults_to_the_local_day_and_144_charts(self):
        with patch.dict(os.environ, clear=True):
            self.assertEqual(
                cohort_options({}),
                (timezone.localdate(timezone=timezone.get_default_timezone()), 144),
            )

    def test_rejects_dates_outside_the_supported_clinical_history(self):
        for day in ("0001-01-01", "9999-12-31"):
            with (
                self.subTest(day=day),
                patch.dict(os.environ, CARE_DEMO_DATE=day, clear=True),
                self.assertRaisesMessage(CommandError, "CARE_DEMO_DATE"),
            ):
                cohort_options({})

    def test_replay_recovers_persisted_date_and_patient_count(self):
        saved = {"day": "2025-06-09", "population": 32}
        with patch.dict(os.environ, clear=True):
            self.assertEqual(cohort_options(saved), (date(2025, 6, 9), 32))

        for overrides in (
            {"CARE_DEMO_DATE": "2025-06-10"},
            {"CARE_DEMO_PATIENTS": "33"},
        ):
            with (
                self.subTest(overrides=overrides),
                patch.dict(os.environ, overrides, clear=True),
                self.assertRaisesMessage(CommandError, "different population or date"),
            ):
                cohort_options(saved)


@override_settings(DEBUG=True, IS_PRODUCTION=False)
class DefaultFixtureUpgradeTests(TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ))
        for variable in ("CARE_DEMO_PATIENTS", "CARE_DEMO_DATE", "CARE_DEMO_FILES"):
            os.environ.pop(variable, None)

    def test_incompatible_demo_cohorts_are_preserved(self):
        for marker, message in (
            ("care31_fixture", "standalone Care 3.1 demo hospital"),
            ("care_default_fixtures", "different version of the default demo cohort"),
        ):
            original_meta = {marker: {"day": "2025-06-09", "population": 144}}
            patient, _ = Patient.objects.update_or_create(
                external_id=stable_id("emr.Patient", "patient-0"),
                defaults={"name": "Maya Nair", "meta": original_meta},
            )
            with (
                self.subTest(marker=marker),
                self.assertRaisesMessage(CommandError, message),
            ):
                call_command("load_fixtures", stdout=StringIO())
            patient.refresh_from_db()
            self.assertEqual(patient.meta, original_meta)
            self.assertFalse(Facility.objects.exists())
            self.assertFalse(User.objects.filter(username="admin").exists())

    def test_an_unrelated_site_with_a_stock_name_is_not_adopted(self):
        call_command("sync_permissions_roles", stdout=StringIO())
        admin = User.objects.create(username="admin", is_superuser=True, is_staff=True)
        other = Facility.objects.create(
            name="FACILITY WITH PATIENTS",
            facility_type=2,
            created_by=admin,
            description="Existing local facility",
        )
        secondary = Facility.objects.create(
            name="SECONDARY FACILITY", facility_type=2, created_by=admin
        )
        for name, secondary_name, error in (
            (
                "FACILITY WITH PATIENTS",
                "SECONDARY FACILITY",
                "original default fixture",
            ),
            (
                "  ohc general hospital  ",
                "Unrelated Clinic",
                "already uses the default fixture name",
            ),
        ):
            other.name, secondary.name = name, secondary_name
            other.save(update_fields=["name"])
            secondary.save(update_fields=["name"])
            with self.subTest(name=name), self.assertRaisesMessage(CommandError, error):
                call_command("load_fixtures", stdout=StringIO())
            other.refresh_from_db()
            self.assertEqual(other.name, name)
        self.assertEqual(other.description, "Existing local facility")
        self.assertSetEqual(
            set(Facility.objects.values_list("pk", flat=True)), {other.pk, secondary.pk}
        )
        self.assertFalse(Patient.objects.exists())

    @classmethod
    def create_original_hospitals(cls):
        with care_fixture_context() as base:
            original = create_foundation(base)
            primary = Facility.objects.get(external_id=original["facilities"][0])
            base.load_questionnaires_from_file(
                [str(primary.geo_organization.external_id)]
            )
        facility, secondary = [
            Facility.objects.get(external_id=identity)
            for identity in original["facilities"]
        ]
        # The original develop fixture shipped these names before the cohort marker.
        facility.name = "FACILITY WITH PATIENTS"
        facility.save(update_fields=["name"])
        secondary.name = "SECONDARY FACILITY"
        secondary.save(update_fields=["name"])
        cls.set_legacy_device_names(facility)
        return facility, secondary

    def test_upgrade_and_replay_extend_the_existing_billed_visits(self):
        # These API-created facilities and patients have random IDs and no cohort marker.
        facility, secondary = self.create_original_hospitals()
        stock_form = Questionnaire.objects.filter(
            slug="respiratory-support", auth_context="instance"
        )
        original_form_id = stock_form.get().external_id
        self.assertIn("Kadavanthra", facility.address)
        self.assertTrue(
            User.objects.filter(
                username="care-doctor", first_name="Anjana", last_name="Varma"
            ).exists()
        )
        first_chart = Patient.objects.get(name="Latha Kurian", pincode=682020)
        first_chart.name = "Locally edited patient"
        first_chart.save(update_fields=["name"])
        stock_labs, lot_ids = self.restore_old_catalogue_values(facility)
        original_visits = set(
            Encounter.objects.filter(facility=facility).values_list("patient_id", "id")
        )
        original_account_visits = list(
            Account.objects.filter(facility=facility).values_list(
                "primary_encounter_id", flat=True
            )
        )
        original_billing = billed_history(original_account_visits)
        self.assertEqual(len(original_visits), 10)
        self.assertEqual(len(original_account_visits), 2)
        self.assertTrue(original_billing["invoices"])
        self.assertTrue(original_billing["payments"])

        admin = User.objects.get(username="admin")
        admin.set_password("changed-after-initial-fixtures")
        admin.save(update_fields=["password"])
        unrelated = Patient.objects.create(name="Unrelated local patient")

        with patch.dict(
            os.environ, CARE_DEMO_PATIENTS="24", CARE_DEMO_DATE="2025-06-09"
        ):
            call_command("load_fixtures", stdout=StringIO())

        self.assertEqual(Patient.objects.exclude(pk=unrelated.pk).count(), 24)
        self.assertEqual(Facility.objects.count(), 3)
        self.assertEqual(stock_form.get().external_id, original_form_id)
        self.assertSetEqual(
            set(
                Procedure.objects.filter(
                    encounter_id__in=[visit for _, visit in original_visits]
                ).values_list("patient_id", "encounter_id")
            ),
            original_visits,
        )
        self.assertEqual(billed_history(original_account_visits), original_billing)

        maya = Patient.objects.get(name="Maya Nair")
        referral = Referral.objects.get(patient=maya)
        self.assertEqual(referral.encounter.facility, facility)
        facility.refresh_from_db()
        self.assertEqual(facility.name, "OHC General Hospital")
        self.assertEqual(referral.availability.facility_id, secondary.pk)
        self.assertEqual(referral.availability.facility.name, "OHC Specialty Hospital")
        clinic = Facility.objects.get(name="OHC Family Clinic")
        self.assertTrue(
            referral.resources.filter(resource_type="diagnostic_report").exists()
        )
        self.assert_catalogue_upgraded_in_place(facility, stock_labs, lot_ids)
        self.assert_laboratory_results(maya, original_visits)
        self.assert_pharmacy_orders(maya)
        self.assert_occupied_wards()
        self.assert_safe_prescribing_and_clinic_day()

        self.assert_replay_keeps_public_ids(clinic, secondary, referral)
        self.assertEqual(stock_form.get().external_id, original_form_id)
        first_chart.refresh_from_db()
        self.assertEqual(first_chart.name, "Locally edited patient")
        self.assertEqual(billed_history(original_account_visits), original_billing)
        unrelated.refresh_from_db()
        self.assertEqual(unrelated.name, "Unrelated local patient")
        admin.refresh_from_db()
        self.assertTrue(admin.check_password("changed-after-initial-fixtures"))

    @staticmethod
    def set_legacy_device_names(facility):
        original = Device.objects.filter(facility=facility)
        for identifier, number, nickname in (
            ("EKM-ECG-01", 1, ""),
            ("EKM-MON-01", 2, "Recovery monitor"),
        ):
            original.filter(identifier=identifier).update(
                identifier=f"DEV-{number:04d}",
                registered_name=f"Device {number}",
                user_friendly_name=nickname,
                serial_number="",
            )

    def assert_legacy_device_names(self, facility):
        original = Device.objects.filter(facility=facility)
        recorder = original.get(identifier="DEV-0001")
        self.assertEqual(recorder.registered_name, "Portable ECG recorder")
        self.assertEqual(recorder.user_friendly_name, "Cardiology ECG cart")
        monitor = original.get(identifier="DEV-0002")
        self.assertEqual(monitor.registered_name, "Device 2")
        self.assertEqual(monitor.user_friendly_name, "Recovery monitor")

    def assert_replay_keeps_public_ids(self, clinic, secondary, referral):
        # A saved preview cohort can have both an old default and a local name.
        clinic.name = "Harborview Family Clinic"
        clinic.save(update_fields=["name"])
        secondary.name = "Custom Demo Hospital"
        secondary.save(update_fields=["name"])
        room = FacilityLocation.objects.get(
            external_id=stable_id("emr.FacilityLocation", "room-0-0")
        )
        room.name = "Local triage room"
        room.save(update_fields=["name"])
        cohort_models = (
            Facility,
            Patient,
            Encounter,
            Account,
            Invoice,
            PaymentReconciliation,
            Procedure,
            Referral,
            Questionnaire,
            ActivityDefinition,
            ObservationDefinition,
            Product,
            Specimen,
            DiagnosticReport,
            Observation,
            MedicationDispense,
        )
        row_ids = {
            model: set(model.objects.values_list("external_id", flat=True))
            for model in cohort_models
        }
        call_command("load_fixtures", stdout=StringIO())
        room.refresh_from_db()
        self.assertEqual(room.name, "Local triage room")
        clinic.refresh_from_db()
        secondary.refresh_from_db()
        self.assertEqual(clinic.name, "OHC Family Clinic")
        self.assertEqual(secondary.name, "Custom Demo Hospital")
        referral.availability.refresh_from_db()
        self.assertIn(secondary.name, referral.availability.name)
        for model, expected in row_ids.items():
            with self.subTest(model=model.__name__):
                self.assertSetEqual(
                    set(model.objects.values_list("external_id", flat=True)), expected
                )

    def restore_old_catalogue_values(self, facility):
        stock_labs = original_lab_definitions(facility)
        self.assertSetEqual(set(stock_labs), set(STOCK_LAB_ACTIVITIES))
        glucose = ObservationDefinition.objects.get(
            facility=facility, title="Fasting Blood Glucose"
        )
        # Older installations had no recorded glucose unit and stocked
        # amoxicillin capsules under a tablet definition.
        glucose.permitted_unit = None
        glucose.save(update_fields=["permitted_unit"])
        lot = Product.objects.select_related(
            "product_knowledge", "charge_item_definition"
        ).get(facility=facility, batch__lot_number="AMX-2026-001")
        antibiotic = lot.product_knowledge
        antibiotic.name = "Amoxicillin"
        antibiotic.names = []
        antibiotic.names_cache = None
        antibiotic.base_unit = {
            "code": "{tbl}",
            "display": "tablets",
            "system": "http://unitsofmeasure.org",
        }
        antibiotic.definitional["dosage_form"] = {
            "code": "421026006",
            "display": "Oral tablet",
            "system": "http://snomed.info/sct",
        }
        antibiotic.save(
            update_fields=["name", "names", "names_cache", "base_unit", "definitional"]
        )
        lot_ids = (
            lot.external_id,
            antibiotic.external_id,
            lot.charge_item_definition.external_id,
        )
        return stock_labs, lot_ids

    def assert_catalogue_upgraded_in_place(self, facility, stock_labs, lot_ids):
        self.assert_legacy_device_names(facility)
        # Catalogue enrichment keeps the stock public IDs, including historical
        # links from the original purchases and billed catalogue entries.
        upgraded_labs = original_lab_definitions(facility)
        for title, (activity_id, observation_ids) in stock_labs.items():
            with self.subTest(activity=title):
                updated_id, updated_observations = upgraded_labs[title]
                self.assertEqual(activity_id, updated_id)
                self.assertTrue(observation_ids)
                self.assertTrue(observation_ids.issubset(updated_observations))
        glucose = ObservationDefinition.objects.get(
            facility=facility, title="Fasting Blood Glucose"
        )
        self.assertEqual(glucose.permitted_unit["code"], "mg/dL")
        lot = Product.objects.select_related(
            "product_knowledge", "charge_item_definition"
        ).get(facility=facility, batch__lot_number="AMX-2026-001")
        antibiotic = lot.product_knowledge
        self.assertEqual(
            (
                lot.external_id,
                lot.product_knowledge.external_id,
                lot.charge_item_definition.external_id,
            ),
            lot_ids,
        )
        self.assertEqual(antibiotic.base_unit["code"], "{capsule}")
        self.assertEqual(antibiotic.definitional["dosage_form"]["code"], "420692007")
        self.assertTrue(antibiotic.names_cache)
        for site in Facility.objects.all():
            with self.subTest(site=site.name):
                studies = ActivityDefinition.objects.filter(
                    facility=site, latest=True
                ).values_list("title", flat=True)
                self.assertTrue(
                    {
                        *STOCK_LAB_ACTIVITIES,
                        "Hemoglobin A1c",
                        "Basic metabolic panel",
                    }.issubset(studies)
                )
                products = Product.objects.filter(facility=site).values_list(
                    "product_knowledge__alternate_identifier", flat=True
                )
                # Oral medicine, inhaler, collection consumable and nutrition are
                # individually searchable in each facility's stocked lot catalogue.
                self.assertTrue(
                    {
                        "AMX500-CAP",
                        "MET500-IR",
                        "SAL100-MDI",
                        "CUP60-STR",
                        "ONS40-VAN",
                    }.issubset(products)
                )

    def assert_laboratory_results(self, maya, original_visits):
        report = DiagnosticReport.objects.get(
            external_id=stable_id("emr.DiagnosticReport", "report-0"),
            patient=maya,
            status="final",
        )
        order = report.service_request
        self.assertEqual(
            order.activity_definition.title, "Complete Blood Count (CBC) Panel"
        )
        sample = Specimen.objects.get(service_request=order, status="available")
        self.assertIn(
            sample.specimen_definition_id,
            order.activity_definition.specimen_requirements,
        )
        self.assertEqual(sample.encounter_id, report.encounter_id)
        self.assertEqual(sample.patient_id, maya.pk)
        self.assertIsNotNone(sample.received_time)
        self.assertTrue(sample.collection.get("collected_date_time"))
        self.assertLessEqual(
            datetime.fromisoformat(sample.collection["collected_date_time"]),
            sample.received_time,
        )
        results = Observation.objects.filter(diagnostic_report=report)
        haemoglobin = results.get(external_id=stable_id("emr.Observation", "0-hb"))
        self.assertEqual(haemoglobin.main_code["code"], "718-7")
        self.assertEqual(haemoglobin.value["unit"]["code"], "g/dL")
        self.assertEqual(haemoglobin.status, "amended")
        previous = DiagnosticReport.objects.get(
            service_request=order, status="preliminary"
        )
        self.assertFalse(
            Observation.objects.filter(diagnostic_report=previous).exists()
        )
        self.assertIn("Preliminary Hemoglobin: 11.6 g/dL", previous.conclusion)
        self.assertIn("11.6 g/dL", haemoglobin.note)
        self.assertEqual(haemoglobin.value["value"], "13.7")
        self.assertGreater(results.count(), 1)
        charges = ChargeItem.objects.filter(
            service_resource="service_request",
            service_resource_id=str(order.external_id),
        )
        charge = charges.get(
            charge_item_definition_id__in=order.activity_definition.charge_item_definitions
        )
        collection = charges.get(note=f"Accession {sample.accession_identifier}")
        self.assertEqual(collection.account_id, charge.account_id)
        self.assertEqual(
            (charge.patient_id, charge.encounter_id, charge.facility_id),
            (maya.pk, order.encounter_id, order.facility_id),
        )
        self.assertEqual(charge.account.primary_encounter_id, order.encounter_id)
        self.assertIn(
            charge.charge_item_definition_id,
            order.activity_definition.charge_item_definitions,
        )
        expected = apply_charge_item_definition(
            charge.charge_item_definition,
            maya,
            order.facility,
            encounter=order.encounter,
            account=charge.account,
            quantity=charge.quantity,
        )
        self.assertEqual(charge.unit_price_components, expected.unit_price_components)
        self.assertEqual(charge.total_price, expected.total_price)
        self.assertLessEqual(sample.received_time, haemoglobin.effective_datetime)
        unreported = Specimen.objects.filter(status__in=["draft", "unsatisfactory"])
        self.assertSetEqual(
            set(unreported.values_list("status", flat=True)),
            {"draft", "unsatisfactory"},
        )
        awaiting_collection = unreported.exclude(
            service_request_id__in=Specimen.objects.filter(
                status="available", received_time__isnull=False
            ).values("service_request_id")
        )
        self.assertTrue(awaiting_collection.exists())
        self.assertFalse(
            DiagnosticReport.objects.filter(
                status="final",
                service_request_id__in=awaiting_collection.values("service_request_id"),
            ).exists()
        )
        for sample in unreported.filter(status="unsatisfactory").select_related(
            "specimen_definition"
        ):
            minimum = sample.specimen_definition.type_tested["container"][
                "minimum_volume"
            ]["quantity"]
            self.assertLess(
                Decimal(str(sample.collection["quantity"]["value"])),
                Decimal(str(minimum["value"])),
            )
        visit_ids = [visit for _, visit in original_visits]
        measured_visits = Observation.objects.filter(
            encounter_id__in=visit_ids,
            diagnostic_report__status="final",
        ).values_list("patient_id", "encounter_id")
        self.assertTrue(measured_visits.exists())
        self.assertTrue(set(measured_visits).issubset(original_visits))

    def assert_occupied_wards(self):
        for site in Facility.objects.exclude(name="OHC Family Clinic"):
            admitted = Encounter.objects.filter(
                facility=site, encounter_class="imp", status="in_progress"
            ).select_related("current_location__parent", "patient")
            self.assertTrue(admitted.exists())
            for stay in admitted:
                with self.subTest(site=site.name, patient=stay.patient.name):
                    bed = stay.current_location
                    self.assertEqual(bed.current_encounter_id, stay.pk)
                    self.assertEqual(bed.parent.form, "wa")
                    temperatures = Observation.objects.filter(
                        encounter=stay, main_code__code="8310-5"
                    )
                    self.assertGreater(temperatures.count(), 1)
                    self.assertTrue(
                        NoteMessage.objects.filter(
                            thread__encounter=stay, thread__thread_type="patient"
                        ).exists()
                    )
        # The dengue admission carries its positive antigen and a daily platelet count.
        dengue = Encounter.objects.get(patient__name="Nila George")
        results = Observation.objects.filter(
            encounter=dengue, diagnostic_report__status="final"
        )
        self.assertEqual(
            results.get(main_code__code="75377-2").value["value"], "Positive"
        )
        platelets = results.filter(main_code__code="777-3").order_by(
            "effective_datetime"
        )
        self.assertEqual(
            [reading.value["value"] for reading in platelets], ["118", "74", "52", "86"]
        )

        ketoacidosis = Condition.objects.get(
            code__code="420422005", category="encounter_diagnosis"
        )
        bedside = Observation.objects.filter(encounter=ketoacidosis.encounter)
        for code, longest_gap in (
            ("8310-5", timedelta(hours=1)),
            ("41653-7", timedelta(hours=2)),
        ):
            times = list(
                bedside.filter(main_code__code=code)
                .order_by("effective_datetime")
                .values_list("effective_datetime", flat=True)
            )
            self.assertGreater(len(times), 1)
            self.assertGreaterEqual(times[-1] - times[0], timedelta(hours=20))
            self.assertLessEqual(
                max(second - first for first, second in pairwise(times)), longest_gap
            )

    def assert_safe_prescribing_and_clinic_day(self):
        self.assertTrue(AllergyIntolerance.objects.exists())
        penicillin_allergic = AllergyIntolerance.objects.filter(
            code__code="764146007"
        ).values("patient_id")
        self.assertFalse(
            MedicationRequest.objects.filter(
                patient_id__in=penicillin_allergic,
                requested_product__alternate_identifier__in=[
                    "AMX500-CAP",
                    "AMC625-TAB",
                    "CEF1G-INJ",
                ],
            ).exists()
        )
        seen_today = TokenBooking.objects.filter(
            status="fulfilled", token_slot__start_datetime__date=date(2025, 6, 9)
        )
        duplicate_bookings = (
            TokenBooking.objects.filter(
                token_slot__start_datetime__date=date(2025, 6, 9)
            )
            .values("patient_id", "token_slot__resource__facility_id")
            .annotate(bookings=Count("pk"))
            .filter(bookings__gt=1)
        )
        self.assertFalse(duplicate_bookings.exists())
        self.assertTrue(seen_today.exists())
        self.assertFalse(seen_today.filter(associated_encounter__isnull=True).exists())
        self.assertFalse(
            seen_today.filter(token_slot__resource__resource_type="location")
            .exclude(
                charge_item__service_resource="appointment",
                charge_item__patient_id=F("patient_id"),
                charge_item__charge_item_definition_id=F(
                    "token_slot__availability__schedule__charge_item_definition_id"
                ),
            )
            .exists()
        )

    def assert_pharmacy_orders(self, maya):
        dispense = MedicationDispense.objects.select_related(
            "item__product__product_knowledge",
            "authorizing_request__prescription",
            "location",
        ).get(
            external_id=stable_id("emr.MedicationDispense", "dispense-0"), patient=maya
        )
        request = dispense.authorizing_request
        self.assertEqual(
            dispense.item.product.product_knowledge_id, request.requested_product_id
        )
        self.assertEqual(dispense.location.facility_id, dispense.encounter.facility_id)
        self.assertEqual(request.encounter_id, dispense.encounter_id)
        self.assertEqual(request.prescription.patient_id, maya.pk)
        self.assertIsNotNone(request.prescription.prescribed_by_id)
        self.assertTrue(request.dosage_instruction)
        self.assertEqual(dispense.dosage_instruction, request.dosage_instruction)
        self.assertEqual(dispense.status, "completed")
        self.assertEqual(request.dispense_status, "complete")
        self.assertLessEqual(request.authored_on, dispense.when_handed_over)
        self.assertTrue(dispense.item.product.batch["lot_number"])

import os
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from care.emr.models.account import Account
from care.emr.models.encounter import Encounter
from care.emr.models.invoice import Invoice
from care.emr.models.patient import Patient
from care.emr.models.payment_reconciliation import PaymentReconciliation
from care.emr.models.procedure import Procedure
from care.emr.models.questionnaire import Questionnaire
from care.emr.models.referral import Referral
from care.facility.models.facility import Facility
from care.fixtures.cohort import cohort_options, stable_id
from care.fixtures.context import care_fixture_context
from care.fixtures.scripts.default_fixtures import create_foundation
from care.users.models import User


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

    def test_standalone_demo_data_is_preserved_on_identity_conflict(self):
        original_meta = {"care31_fixture": {"day": "2025-06-09", "population": 144}}
        patient = Patient.objects.create(
            external_id=stable_id("emr.Patient", "patient-0"),
            name="Maya Nair",
            meta=original_meta,
        )
        with self.assertRaisesMessage(
            CommandError, "standalone Care 3.1 demo hospital"
        ):
            call_command("load_fixtures", stdout=StringIO())
        patient.refresh_from_db()
        self.assertEqual(patient.meta, original_meta)
        self.assertFalse(Facility.objects.exists())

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
        with self.assertRaisesMessage(CommandError, "original default fixture"):
            call_command("load_fixtures", stdout=StringIO())
        other.refresh_from_db()
        self.assertEqual(other.description, "Existing local facility")
        self.assertSetEqual(
            set(Facility.objects.values_list("pk", flat=True)), {other.pk, secondary.pk}
        )
        self.assertFalse(Patient.objects.exists())

    def test_upgrade_and_replay_extend_the_existing_billed_visits(self):
        # Set up the same authenticated API-created graph as the original fixture.
        # It has no cohort marker and its patients and facilities have random IDs.
        with care_fixture_context() as base:
            create_foundation(base)
        stock_form = Questionnaire.objects.filter(
            slug="respiratory-support", auth_context="instance"
        )
        self.assertFalse(stock_form.exists())
        facility = Facility.objects.get(name="FACILITY WITH PATIENTS")
        original_visits = set(
            Encounter.objects.filter(facility=facility).values_list("patient_id", "id")
        )
        old_accounts = list(
            Account.objects.filter(facility=facility)
            .order_by("pk")
            .values_list("pk", "primary_encounter_id", "total_balance")
        )
        old_invoices = Invoice.objects.filter(
            account_id__in=[account_id for account_id, _, _ in old_accounts]
        ).order_by("pk")
        invoice_fields = (
            "pk",
            "account_id",
            "patient_id",
            "number",
            "status",
            "total_gross",
        )
        original_invoices = list(old_invoices.values_list(*invoice_fields))
        payments = PaymentReconciliation.objects.filter(
            account_id__in=[account_id for account_id, _, _ in old_accounts]
        ).order_by("pk")
        payment_fields = (
            "pk",
            "facility_id",
            "account_id",
            "target_invoice_id",
            "amount",
        )
        original_payments = list(payments.values_list(*payment_fields))
        self.assertEqual(len(original_visits), 10)
        self.assertEqual(len(old_accounts), 2)
        self.assertTrue(original_invoices)
        self.assertTrue(original_payments)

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
        self.assertEqual(stock_form.count(), 1)
        self.assertSetEqual(
            set(
                Procedure.objects.filter(
                    encounter_id__in=[visit for _, visit in original_visits]
                ).values_list("patient_id", "encounter_id")
            ),
            original_visits,
        )
        original_account_visits = [visit for _, visit, _ in old_accounts]
        self.assertEqual(
            list(
                Account.objects.filter(primary_encounter_id__in=original_account_visits)
                .order_by("pk")
                .values_list("pk", "primary_encounter_id", "total_balance")
            ),
            old_accounts,
        )
        self.assertEqual(
            list(old_invoices.values_list(*invoice_fields)), original_invoices
        )
        self.assertEqual(list(payments.values_list(*payment_fields)), original_payments)

        maya = Patient.objects.get(name="Maya Nair")
        referral = Referral.objects.get(patient=maya)
        self.assertEqual(referral.encounter.facility, facility)
        self.assertEqual(referral.availability.facility.name, "SECONDARY FACILITY")
        self.assertTrue(
            referral.resources.filter(resource_type="diagnostic_report").exists()
        )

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
        )
        row_ids = {
            model: set(model.objects.values_list("pk", flat=True))
            for model in cohort_models
        }
        call_command("load_fixtures", stdout=StringIO())
        for model, expected in row_ids.items():
            with self.subTest(model=model.__name__):
                self.assertSetEqual(
                    set(model.objects.values_list("pk", flat=True)), expected
                )
        self.assertEqual(
            list(old_invoices.values_list(*invoice_fields)), original_invoices
        )
        self.assertEqual(list(payments.values_list(*payment_fields)), original_payments)
        unrelated.refresh_from_db()
        self.assertEqual(unrelated.name, "Unrelated local patient")
        admin.refresh_from_db()
        self.assertTrue(admin.check_password("changed-after-initial-fixtures"))

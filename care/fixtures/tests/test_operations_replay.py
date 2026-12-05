import os
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.test import TestCase, override_settings

from care.emr.models.charge_item_definition import ChargeItemDefinition
from care.emr.models.encounter import Encounter
from care.emr.models.inventory_item import InventoryItem
from care.emr.models.product import Product
from care.emr.models.scheduling.booking import TokenBooking, TokenSlot
from care.fixtures.scripts.cohort import stable_id


@override_settings(DEBUG=True, IS_PRODUCTION=False)
class OperationsReplayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch.dict(
            os.environ, CARE_DEMO_PATIENTS="24", CARE_DEMO_DATE="2025-06-09"
        ):
            call_command("load_fixtures", stdout=StringIO())

    def test_completed_consultation_and_other_bookings_keep_their_slots(self):
        bookings = TokenBooking.objects.filter(
            token_slot__resource__resource_type="location"
        )
        attended = bookings.filter(status="fulfilled", token__isnull=False).earliest(
            "pk"
        )
        token = attended.token
        desk = token.sub_queue
        # The encounter is completed, but the clinic queue still shows the consultation.
        attended.status = "in_consultation"
        attended.save(update_fields=["status"])
        token.status, desk.current_token = "IN_PROGRESS", token
        token.save(update_fields=["status"])
        desk.save(update_fields=["current_token"])

        slot = attended.token_slot
        other_slot = TokenSlot.objects.filter(
            resource=slot.resource,
            start_datetime__gte=slot.start_datetime,
            start_datetime__lt=slot.start_datetime + timedelta(hours=4),
            allocated=0,
        ).earliest("start_datetime")
        user_booking = TokenBooking.objects.create(
            patient=attended.patient, token_slot=other_slot, status="booked"
        )
        # A primary visit also becomes eligible for a return booking on replay.
        primary = Encounter.objects.get(
            external_id=stable_id("emr.Encounter", "encounter-0")
        )
        self.assertFalse(bookings.filter(patient_id=primary.patient_id).exists())
        primary.status = "completed"
        primary.period["end"] = primary.period["start"]
        primary.save(update_fields=["status", "period"])

        fields = (
            "pk",
            "patient_id",
            "token_slot_id",
            "charge_item_id",
            "associated_encounter_id",
        )
        before = set(bookings.values_list(*fields))
        call_command("load_fixtures", stdout=StringIO())
        self.assertTrue(before.issubset(set(bookings.values_list(*fields))))
        added = bookings.get(patient_id=primary.patient_id)
        self.assertNotIn(added.token_slot_id, {row[2] for row in before})
        self.assertEqual(added.patient_id, added.charge_item.patient_id)
        for obj in (attended, token, desk, other_slot, slot, user_booking):
            obj.refresh_from_db()
        self.assertEqual(attended.status, "fulfilled")
        self.assertEqual(token.status, "FULFILLED")
        self.assertIsNone(desk.current_token_id)
        self.assertEqual(attended.charge_item.patient_id, attended.patient_id)
        self.assertEqual((slot.allocated, other_slot.allocated), (1, 1))
        self.assertEqual(user_booking.patient_id, attended.patient_id)

    def test_stock_replay_distinguishes_fixture_and_adopted_records(self):
        original = Product.objects.get(batch__lot_number="AMX-2026-001")
        adopted_price = original.charge_item_definition
        original.pk, original.external_id = None, uuid4()
        original.save()
        duplicate_pk = original.pk

        price = ChargeItemDefinition.objects.get(
            external_id=stable_id(
                "emr.ChargeItemDefinition", "stock-price-1-amoxicillin"
            )
        )
        fixture_price = price.price_components
        new_price = [{**fixture_price[0], "amount": 31}]
        for tariff in (adopted_price, price):
            tariff.price_components = new_price
            tariff.save(update_fields=["price_components"])

        item = InventoryItem.objects.get(
            external_id=stable_id("emr.InventoryItem", "pharmacy-item-1-amoxicillin-0")
        )
        adopted = (
            InventoryItem.objects.filter(product__batch__lot_number="AMX-2026-001")
            .exclude(product_id=duplicate_pk)
            .earliest("pk")
        )
        for row in (item, adopted):
            row.status = "inactive"
            row.save(update_fields=["status"])

        call_command("load_fixtures", stdout=StringIO())
        for obj in (item, adopted, price, adopted_price):
            obj.refresh_from_db()
        self.assertEqual((item.status, adopted.status), ("active", "inactive"))
        self.assertEqual(price.price_components, fixture_price)
        self.assertEqual(adopted_price.price_components, new_price)
        self.assertFalse(InventoryItem.objects.filter(product_id=duplicate_pk).exists())

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from model_bakery import baker

from care.emr.models.questionnaire import Questionnaire, QuestionnaireResponse
from care.emr.models.tag_config import TagConfig
from care.fixtures.base import CareFixtureBase
from care.fixtures.scripts.cohort import DefaultCohort
from care.fixtures.scripts.configuration import apply_timed_tag
from care.fixtures.scripts.questionnaires import seed_handover_revisions
from care.utils.tests.base import CareAPITestBase


class ConfigurationReplayTests(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_super_user()
        self.facility = self.create_facility(self.user)
        self.base = DefaultCohort(CareFixtureBase(self.client))
        self.base.at = timezone.now()
        self.base.facilities = [self.facility]
        self.base.staff = [self.user]
        self.encounter = self.create_encounter(
            self.create_patient(),
            self.facility,
            self.facility.default_internal_organization,
            period={"start": self.base.at.isoformat()},
        )

    def test_shift_tag_keeps_changes_made_after_encounter_was_read(self):
        local, shift = baker.make(TagConfig, resource="encounter", _quantity=2)
        expires = self.base.at + timedelta(days=1)
        type(self.encounter).objects.filter(pk=self.encounter.pk).update(
            tags=[local.pk], tags_data={str(local.pk): {"expiry": str(expires)}}
        )
        apply_timed_tag(self.encounter, shift, expires)
        self.encounter.refresh_from_db()
        self.assertCountEqual(self.encounter.tags, [local.pk, shift.pk])
        self.assertEqual(
            self.encounter.tags_data,
            {str(tag.pk): {"expiry": str(expires)} for tag in (local, shift)},
        )

    def test_operator_revision_and_its_responses_remain_readable(self):
        seed_handover_revisions(self.base, 0, self.facility, [self.encounter])
        latest = Questionnaire.objects.get(slug="shift-handover", latest_revision=None)
        self.client.force_authenticate(self.user)
        questions = latest.questions
        questions[0]["text"] = "Which result is the ward awaiting?"
        edited = self.client.put(
            reverse("questionnaire-detail", kwargs={"external_id": latest.external_id}),
            {
                "title": latest.title,
                "slug": latest.slug,
                "status": latest.status,
                "subject_type": latest.subject_type,
                "auth_context": latest.auth_context,
                "facility": str(self.facility.external_id),
                "questions": questions,
            },
            format="json",
        )
        self.assertEqual(edited.status_code, 200, edited.data)
        response = QuestionnaireResponse.objects.create(
            questionnaire=latest,
            revision=3,
            subject_id=self.encounter.external_id,
            patient=self.encounter.patient,
            encounter=self.encounter,
        )
        seed_handover_revisions(self.base, 0, self.facility, [self.encounter])
        response.refresh_from_db()
        self.assertEqual(response.resolved_questionnaire.questions, questions)
        stock = QuestionnaireResponse.objects.exclude(pk=response.pk).get()
        self.assertEqual(stock.revision, 2)
        self.assertEqual(
            stock.resolved_questionnaire.questions[0]["text"],
            "What needs attention at the next handover?",
        )

    def test_deleted_handover_is_restored_only_when_its_slug_is_available(self):
        seed_handover_revisions(self.base, 0, self.facility, [self.encounter])
        latest = Questionnaire.objects.get(slug="shift-handover", latest_revision=None)
        response = QuestionnaireResponse.objects.get(questionnaire=latest)
        original_questions = response.resolved_questionnaire.questions
        self.client.force_authenticate(self.user)
        detail = reverse(
            "questionnaire-detail", kwargs={"external_id": latest.external_id}
        )
        self.assertEqual(self.client.delete(detail).status_code, 204)

        seed_handover_revisions(self.base, 0, self.facility, [self.encounter])
        self.assertTrue(Questionnaire.objects.filter(pk=latest.pk).exists())
        self.assertEqual(self.client.delete(detail).status_code, 204)
        replacement = self.client.post(
            reverse("questionnaire-list"),
            {
                "title": "Local shift checklist",
                "slug": latest.slug,
                "status": latest.status,
                "subject_type": latest.subject_type,
                "auth_context": latest.auth_context,
                "facility": str(self.facility.external_id),
                "questions": [],
            },
            format="json",
        )
        self.assertEqual(replacement.status_code, 200, replacement.data)

        seed_handover_revisions(self.base, 0, self.facility, [self.encounter])
        active = Questionnaire.objects.get(slug=latest.slug, latest_revision=None)
        self.assertEqual(str(active.external_id), replacement.data["id"])
        self.assertEqual(active.title, "Local shift checklist")
        response.refresh_from_db()
        self.assertEqual(response.questionnaire_id, latest.pk)
        self.assertEqual(response.resolved_questionnaire.questions, original_questions)

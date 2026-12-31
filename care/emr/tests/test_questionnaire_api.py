import uuid

from django.conf import settings
from django.urls import reverse

from care.emr.models.observation import Observation
from care.emr.models.questionnaire import QuestionnaireResponse
from care.emr.resources.questionnaire.spec import QuestionType
from care.security.permissions.questionnaire import QuestionnairePermissions
from care.utils.tests.base import CareAPITestBase


def deterministic_uuid(string):
    """
    Generates a UUID based on the provided string.

    Args:
        string (str): The input string to generate a UUID from.

    Returns:
        str: A UUID generated from the input string.
    """
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, string))


def with_question_ids(payload):
    """Assign stable UUIDs to every nested question in these legacy fixtures."""

    def add_ids(questions):
        for question in questions or []:
            question.setdefault("id", deterministic_uuid(question["link_id"]))
            add_ids(question.get("questions", []))

    add_ids(payload.get("questions", []))
    return payload


class QuestionnaireTestBase(CareAPITestBase):
    """
    Foundation test class that provides common setup and helper methods for testing questionnaire functionality.

    This class handles the initial setup of test data including users, organizations, and patients,
    as well as providing utility methods for questionnaire submission and validation.
    """

    def setUp(self):
        super().setUp()
        self.user = self.create_super_user()
        self.organization = self.create_organization(org_type="govt")
        self.patient = self.create_patient()
        self.client.force_authenticate(user=self.user)

        self.base_url = reverse("questionnaire-list")
        self.questionnaire_data = self._create_questionnaire()
        self.questions = self.questionnaire_data.get("questions", [])

    def _submit_questionnaire(self, payload):
        """
        Submits a questionnaire response and returns the submission results.

        Args:
            payload (dict): The questionnaire submission data containing answers

        Returns:
            tuple: A pair of (status_code, response_data) from the submission
        """
        submit_url = reverse(
            "questionnaire-submit",
            kwargs={"external_id": self.questionnaire_data["id"]},
        )
        response = self.client.post(submit_url, payload, format="json")
        return response.status_code, response.json()

    def _get_question_by_type(self, question_type):
        """
        Retrieves a question from the questionnaire based on its type.

        Args:
            question_type (str): The type of question to find (e.g., 'boolean', 'text')

        Returns:
            dict: The first question matching the specified type
        """
        return next(q for q in self.questions if q["type"] == question_type)

    def _create_submission_payload(self, question_id, answer_value):
        """
        Creates a standardized submission payload for questionnaire testing.

        Args:
            question_id (str): The ID of the question being answered
            answer_value: The value to submit as the answer

        Returns:
            dict: A properly formatted submission payload
        """
        return {
            "resource_id": str(self.patient.external_id),
            "patient": str(self.patient.external_id),
            "results": [
                {"question_id": question_id, "values": [{"value": answer_value}]}
            ],
        }


class QuestionnaireValidationTests(QuestionnaireTestBase):
    """
    Comprehensive test suite for validating questionnaire submissions across all supported question types.

    Tests both valid and invalid submissions to ensure proper validation handling and error reporting.
    Covers all question types including boolean, numeric, text, date/time, and choice-based questions.
    """

    def _create_questionnaire(self):
        """
        Creates a test questionnaire containing all supported question types.

        Returns:
            dict: The created questionnaire data with various question types and validation rules
        """
        question_templates = {
            "base": {
                "code": {
                    "display": "Test Value",
                    "system": "http://test_system.care/test",
                    "code": "123",
                }
            },
            "choice": {
                "answer_option": [
                    {"value": "EXCELLENT", "display": "Excellent"},
                    {"value": "GOOD", "display": "Good"},
                    {"value": "FAIR", "display": "Fair"},
                    {"value": "POOR", "display": "Poor"},
                ]
            },
        }

        questions = [
            {"link_id": "1", "type": "boolean", "text": "Current symptom presence"},
            {"link_id": "2", "type": "decimal", "text": "Current body temperature"},
            {"link_id": "3", "type": "integer", "text": "Duration of symptoms (days)"},
            {"link_id": "4", "type": "string", "text": "Patient full name"},
            {"link_id": "5", "type": "text", "text": "Detailed symptom description"},
            {"link_id": "6", "type": "display", "text": "Completion acknowledgment"},
            {"link_id": "7", "type": "date", "text": "Initial symptom date"},
            {"link_id": "8", "type": "dateTime", "text": "Symptom onset timestamp"},
            {"link_id": "9", "type": "time", "text": "Latest medication time"},
            {"link_id": "10", "type": "url", "text": "Medical history URL"},
            {"link_id": "11", "type": "structured", "text": "Structured medical data"},
            {
                "link_id": "12",
                "type": "choice",
                "text": "Overall health assessment",
                **question_templates["choice"],
            },
        ]

        for question in questions:
            question.update(question_templates["base"])

        questionnaire_definition = {
            "title": "Comprehensive Health Assessment",
            "slug": "ques-multi-type",
            "description": "Complete health assessment questionnaire with various response types",
            "status": "active",
            "subject_type": "patient",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": questions,
        }

        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_definition), format="json"
        )
        self.assertEqual(
            response.status_code,
            200,
            f"Questionnaire creation failed: {response.json()}",
        )
        return response.json()

    def _get_valid_test_value(self, question_type):
        """
        Provides valid test values for each supported question type.

        Args:
            question_type (str): The type of question requiring a test value

        Returns:
            str: A valid value for the specified question type
        """
        valid_values = {
            "boolean": "true",
            "decimal": "37.5",
            "integer": "7",
            "string": "Jane Smith",
            "text": "Persistent cough with fever",
            "date": "2023-12-31",
            "dateTime": "2023-12-31T15:30:00+05:30",
            "time": "15:30:00",
            "choice": "EXCELLENT",
            "url": "http://example.com",
            "structured": "Structured Medical Data",
        }
        return valid_values.get(question_type)

    def _get_invalid_test_value(self, question_type):
        """
        Provides invalid test values for each supported question type.

        Args:
            question_type (str): The type of question requiring an invalid test value

        Returns:
            str: An invalid value for the specified question type
        """
        invalid_values = {
            "boolean": "invalid_boolean",
            "decimal": "not_a_number",
            "integer": "12.34",
            "date": "invalid-date",
            "dateTime": "01-16-2025T10:30:00",
            "time": "25:61:00",
            "choice": "INVALID_CHOICE",
            "url": "not_a_url",
            "text": "a" * settings.MAX_QUESTIONNAIRE_TEXT_RESPONSE_SIZE + "extra",
        }
        return invalid_values.get(question_type)

    def test_complete_valid_submission(self):
        """
        Verifies that a questionnaire submission with valid values for all question types is accepted.
        """
        results = []
        for question in self.questions:
            if question["type"] != "display":
                value = self._get_valid_test_value(question["type"])
                if value:
                    results.append(
                        {"question_id": question["id"], "values": [{"value": value}]}
                    )

        payload = {
            "resource_id": str(self.patient.external_id),
            "patient": str(self.patient.external_id),
            "results": results,
        }

        status_code, response_data = self._submit_questionnaire(payload)
        self.assertEqual(status_code, 200, f"Valid submission failed: {response_data}")
        cleaned_response = response_data["cleaned_response"]
        expected_boolean = True
        self.assertIs(cleaned_response["1"], expected_boolean)
        self.assertEqual(cleaned_response["2"], 37.5)
        self.assertEqual(cleaned_response["3"], 7)
        self.assertEqual(cleaned_response["4"], "Jane Smith")
        self.assertEqual(cleaned_response["12"], "EXCELLENT")

    def test_individual_invalid_submissions(self):
        """
        Tests validation handling for invalid submissions of each question type.
        Ensures appropriate error messages are returned for each type of invalid input.
        """
        test_types = [
            "boolean",
            "decimal",
            "integer",
            "date",
            "dateTime",
            "time",
            "choice",
            "url",
            "text",
        ]

        for question_type in test_types:
            question = self._get_question_by_type(question_type)
            invalid_value = self._get_invalid_test_value(question_type)

            payload = self._create_submission_payload(question["id"], invalid_value)
            status_code, response_data = self._submit_questionnaire(payload)

            with self.subTest(question_type=question_type):
                self.assertEqual(status_code, 400)
                self.assertIn("errors", response_data)
                error = response_data["errors"][0]
                self.assertEqual(error["type"], "type_error")
                self.assertEqual(error["question_id"], question["id"])
                if question_type == QuestionType.text.value:
                    self.assertIn(
                        f"Text too long. Max allowed size is {settings.MAX_QUESTIONNAIRE_TEXT_RESPONSE_SIZE}",
                        error["msg"],
                    )
                else:
                    self.assertIn(f"Invalid {question_type}", error["msg"])

    def test_invalid_numeric_answers_return_type_error(self):
        """
        An invalid quantity, or an invalid answer after the first one on a repeating
        question, must give the usual 400 type error, not a server error.
        """
        unit = {"system": "http://unitsofmeasure.org", "code": "kg", "display": "kg"}
        response = self.client.post(
            self.base_url,
            with_question_ids(
                {
                    "title": "Numeric answers",
                    "slug": "ques-numeric-answers",
                    "description": "Questionnaire with numeric answers",
                    "status": "active",
                    "subject_type": "patient",
                    "auth_context": "instance",
                    "organizations": [str(self.organization.external_id)],
                    "questions": [
                        {
                            "link_id": "1",
                            "type": "quantity",
                            "text": "Weight",
                            "answer_option": [{"value": "kg", "display": "kg"}],
                        },
                        {
                            "link_id": "2",
                            "type": "integer",
                            "text": "Pain scores",
                            "repeats": True,
                        },
                    ],
                }
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.json())
        self.questionnaire_data = response.json()
        weight, scores = self.questionnaire_data["questions"]

        for question, values in (
            (weight, [{"value": "abc", "unit": unit}]),
            (weight, [{"value": "NaN", "unit": unit}]),
            (scores, [{"value": "3"}, {"value": "abc"}]),
        ):
            with self.subTest(question_type=question["type"], values=values):
                payload = self._create_submission_payload(question["id"], None)
                payload["results"][0]["values"] = values
                status_code, response_data = self._submit_questionnaire(payload)
                self.assertEqual(status_code, 400, response_data)
                self.assertEqual(
                    response_data["errors"],
                    [
                        {
                            "type": "type_error",
                            "question_id": question["id"],
                            "msg": f"Invalid {question['type']}",
                        }
                    ],
                )
        self.assertFalse(
            QuestionnaireResponse.objects.filter(patient=self.patient).exists()
        )

    def test_submit_inactive_questionnaire(self):
        """
        Tests that submitting a response to an inactive questionnaire returns a 400 error.
        """
        questionnaire_definition = {
            "title": "Inactive Questionnaire",
            "slug": "inactive-ques",
            "description": "This questionnaire is inactive.",
            "status": "draft",
            "subject_type": "patient",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": [
                {
                    "link_id": "1",
                    "type": "boolean",
                    "text": "Is this active?",
                },
            ],
        }
        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_definition), format="json"
        )
        self.assertEqual(response.status_code, 200)

        submit_url = reverse(
            "questionnaire-submit", kwargs={"external_id": response.json()["id"]}
        )

        payload = {
            "resource_id": str(self.patient.external_id),
            "patient": str(self.patient.external_id),
            "results": [{"question_id": uuid.uuid4(), "values": [{"value": ""}]}],
        }
        response = self.client.post(submit_url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("errors", response.json())
        error = response.json()["errors"][0]
        self.assertEqual(error["msg"]["type"], "questionnaire_inactive")

    def test_false_choice_values_validations(self):
        questionnaire_definition = {
            "title": "Comprehensive Health Assessment",
            "slug": "ques-choices-type",
            "description": "Complete health assessment questionnaire with various response types",
            "status": "active",
            "subject_type": "patient",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": [
                {
                    "link_id": "1",
                    "type": "choice",
                    "text": "Overall health assessment",
                    "answer_option": [
                        {"value": " ", "display": "Excellent"},
                        {"value": "GOOD", "display": "Good"},
                        {"value": "FAIR", "display": "Fair"},
                        {"value": "POOR", "display": "Poor"},
                    ],
                },
            ],
        }
        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_definition), format="json"
        )
        data = response.json()
        status_code = response.status_code
        self.assertEqual(status_code, 400)
        self.assertIn("errors", data)
        error = data["errors"][0]
        self.assertEqual(error["type"], "value_error")
        self.assertIn(
            "All the answer option values must be provided for custom choices",
            error["msg"],
        )


class QuestionnaireEnableWhenSubmissionTests(QuestionnaireTestBase):
    def setUp(self):
        # Override setUp so that we don't create a default questionnaire.
        self.user = self.create_super_user()
        self.organization = self.create_organization(org_type="govt")
        self.patient = self.create_patient()
        self.client.force_authenticate(user=self.user)
        self.base_url = reverse("questionnaire-list")

    def _create_questionnaire(self, questions):
        """
        Creates a questionnaire with the given list of questions.
        A base code template is added to each question and a unique slug is generated.
        """
        question_templates = {
            "base": {
                "code": {
                    "display": "Test Value",
                    "system": "http://test_system.care/test",
                    "code": "123",
                }
            },
        }
        for question in questions:
            question.update(question_templates["base"])
        questionnaire_definition = {
            "title": "Test Questionnaire",
            "slug": f"test-ques-{uuid.uuid4()!s}"[:20],
            "description": "Questionnaire for testing enable_when operators",
            "status": "active",
            "subject_type": "patient",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": questions,
        }
        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_definition), format="json"
        )
        self.assertEqual(
            response.status_code,
            200,
            f"Questionnaire creation failed: {response.json()}",
        )
        return response.json()

    def _submit(self, responses):
        """
        Utility method to submit responses.
        Returns a tuple: (status_code, response_data)
        """
        payload = {
            "resource_id": str(self.patient.external_id),
            "patient": str(self.patient.external_id),
            "results": responses,
        }
        return self._submit_questionnaire(payload)

    # --- Equals operator ---
    def test_equals_operator_valid(self):
        # Q2 is enabled if Q1 equals "true"
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "true"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "10"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid equals operator submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be present")
        self.assertIn(
            self.questions[1]["id"], saved_qids, "Q2 should be present (condition met)"
        )

    def test_equals_operator_invalid(self):
        """Q2 must raise if Q1 does not equal "true"."""
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
            },
        ]
        # create questionnaire; this also sets self.questionnaire_data internally
        questionnaire = self._create_questionnaire(questions)
        # ensure the helper and slug are on self
        self.questionnaire_data = questionnaire
        # now grab the questions array
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "false"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "10"}]},
        ]
        status, data = self._submit(responses)

        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.questions[1]["id"]
                for e in errors
            ),
            f"Expected enable_when_failed on Q2, got {errors}",
        )

    # --- Not Equals operator ---
    def test_not_equals_operator_valid(self):
        # Q2 is enabled if Q1 not_equals "true"
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "not_equals", "answer": "true"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "false"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "20"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid not_equals operator submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be present")
        self.assertIn(
            self.questions[1]["id"],
            saved_qids,
            "Q2 should be present since condition met",
        )

    def test_not_equals_operator_invalid(self):
        """Q2 must raise if Q1 equals "true"."""
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "not_equals", "answer": "true"}
                ],
            },
        ]
        # Create and store questionnaire, slug, and questions
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Submit Q1=true (violates not_equals) and Q2=20
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "true"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "20"}]},
        ]
        status, data = self._submit(responses)

        # Expect a 400 with enable_when_failed for Q2
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.questions[1]["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2, got {errors}",
        )

    # --- Greater operator ---
    def test_greater_operator_valid(self):
        # Q2 enabled if Q1 (integer) is greater than 8
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "greater", "answer": "8"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "9"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid greater operator submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be present")
        self.assertIn(
            self.questions[1]["id"],
            saved_qids,
            "Q2 should be present since condition met",
        )

    def test_greater_operator_invalid(self):
        """Q2 must raise if Q1 is not greater than 8."""
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "greater", "answer": "8"}
                ],
            },
        ]
        # Create and store questionnaire
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Submit Q1=7 (not >8) and Q2=34.5
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "7"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status, data = self._submit(responses)

        # Expect a 400 with enable_when_failed for Q2
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.questions[1]["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2, got {errors}",
        )

    # --- Less operator ---
    def test_less_operator_valid(self):
        # Q2 enabled if Q1 is less than 10
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [{"question": "1", "operator": "less", "answer": "10"}],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "5"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid less operator submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be present")
        self.assertIn(
            self.questions[1]["id"],
            saved_qids,
            "Q2 should be present since condition met",
        )

    def test_less_operator_invalid(self):
        """Q2 must raise if Q1 is not less than 10."""
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [{"question": "1", "operator": "less", "answer": "10"}],
            },
        ]
        # create and store questionnaire_data & questions
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # submit Q1=15 (not <10) and Q2=34.5
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "15"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status, data = self._submit(responses)

        # expect a 400 with enable_when_failed for Q2
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.questions[1]["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2, got {errors}",
        )

    # --- Greater or Equals operator ---
    def test_greater_or_equals_operator_valid(self):
        # Q2 is enabled if Q1 is greater or equal to 10
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "greater_or_equals", "answer": "10"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "10"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid greater_or_equals operator submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be present")
        self.assertIn(
            self.questions[1]["id"],
            saved_qids,
            "Q2 should be present since condition met",
        )

    def test_greater_or_equals_operator_invalid(self):
        """Q2 must raise if Q1 is less than 10."""
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "greater_or_equals", "answer": "10"}
                ],
            },
        ]
        # Create the questionnaire and capture its slug
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Submit Q1 = 9 (which is < 10, so Q2 should be disabled) and Q2 = 34.5
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "9"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status, data = self._submit(responses)

        # Expect a 400 with an enable_when_failed error for Q2
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.questions[1]["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2, got {errors}",
        )

    # --- Less or Equals operator ---
    def test_less_or_equals_operator_valid(self):
        # Q2 is enabled if Q1 is less or equal to 10
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "less_or_equals", "answer": "10"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "10"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid less_or_equals operator submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be present")
        self.assertIn(
            self.questions[1]["id"],
            saved_qids,
            "Q2 should be present since condition met",
        )

    def test_less_or_equals_operator_invalid(self):
        """Q2 must raise if Q1 is greater than 10."""
        questions = [
            {"link_id": "1", "type": "integer", "text": "Q1"},
            {
                "link_id": "2",
                "type": "decimal",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "less_or_equals", "answer": "10"}
                ],
            },
        ]
        # create questionnaire and save its slug/questions
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Q1=15 (not <=10) and Q2=34.5
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "15"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "34.5"}]},
        ]
        status, data = self._submit(responses)

        # Expect a 400 with enable_when_failed for Q2
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.questions[1]["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2, got {errors}",
        )

    # --- Numeric operators with a non-numeric answer ---
    def test_numeric_operators_with_non_numeric_answer_return_type_error(self):
        """
        A non-numeric answer to a question used in a numeric enable_when
        condition must give the usual 400 type error, not a server error.
        """
        for operator in ("greater", "less", "greater_or_equals", "less_or_equals"):
            with self.subTest(operator=operator):
                questions = [
                    {"link_id": "1", "type": "integer", "text": "Q1"},
                    {
                        "link_id": "2",
                        "type": "decimal",
                        "text": "Q2",
                        "enable_when": [
                            {"question": "1", "operator": operator, "answer": "8"}
                        ],
                    },
                ]
                questionnaire = self._create_questionnaire(questions)
                self.questionnaire_data = questionnaire
                self.questions = questionnaire["questions"]

                responses = [
                    {
                        "question_id": self.questions[0]["id"],
                        "values": [{"value": "abc"}],
                    },
                ]
                status, data = self._submit(responses)

                self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
                self.assertIn(
                    {
                        "type": "type_error",
                        "question_id": self.questions[0]["id"],
                        "msg": "Invalid integer",
                    },
                    data.get("errors", []),
                )

    # --- Exists operator ---
    def test_exists_operator_valid(self):
        # Q2 is enabled if Q1 has a non-empty value (exists condition)
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "string",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "exists", "answer": "true"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "true"}]},
            {
                "question_id": self.questions[1]["id"],
                "values": [{"value": "A valid answer"}],
            },
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid exists operator submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be present")
        self.assertIn(
            self.questions[1]["id"],
            saved_qids,
            "Q2 should be present since condition met",
        )

    def test_exists_operator_invalid(self):
        """Q2 must raise if Q1 is missing (exists condition fails)."""
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "string",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "exists", "answer": "true"}
                ],
            },
        ]
        # create and store questionnaire_data & questions
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # submit only Q2 (Q1 omitted)
        responses = [
            {
                "question_id": self.questions[1]["id"],
                "values": [{"value": "A valid answer"}],
            },
        ]
        status, data = self._submit(responses)

        # expect a 400 with enable_when_failed for Q2
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.questions[1]["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2, got {errors}",
        )

    # --- Nested dependency chain tests ---
    def test_nested_dependency_chain_valid(self):
        """
        Test a valid nested dependency chain:
          - Q2 is enabled if Q3 equals "true"
          - Q1 is enabled if Q2 is greater than "5"
        Valid responses: Q3 = "true", Q2 = "10", Q1 = "34.5"
        """
        questions = [
            {"link_id": "3", "type": "boolean", "text": "Q3"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "3", "operator": "equals", "answer": "true"}
                ],
            },
            {
                "link_id": "1",
                "type": "decimal",
                "text": "Q1",
                "enable_when": [
                    {"question": "2", "operator": "greater", "answer": "5"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = []
        for q in questionnaire["questions"]:
            if q["link_id"] == "3":
                responses.append(
                    {"question_id": q["id"], "values": [{"value": "true"}]}
                )
            elif q["link_id"] == "2":
                responses.append({"question_id": q["id"], "values": [{"value": "10"}]})
            elif q["link_id"] == "1":
                responses.append(
                    {"question_id": q["id"], "values": [{"value": "34.5"}]}
                )
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid nested dependency chain should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        # Expect all responses to be present.
        expected_qids = {q["id"] for q in questionnaire["questions"]}
        self.assertSetEqual(
            saved_qids, expected_qids, "All valid responses should be present"
        )

    def test_nested_dependency_chain_invalid(self):
        """
        Test an invalid nested dependency chain:
          - Q2 is enabled if Q3 equals "true"
          - Q1 is enabled if Q2 is greater than "5"
        Here Q3 = false, so Q2 (and thus Q1) should both fail enable_when.
        """
        questions = [
            {"link_id": "3", "type": "boolean", "text": "Q3"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "3", "operator": "equals", "answer": "true"}
                ],
            },
            {
                "link_id": "1",
                "type": "decimal",
                "text": "Q1",
                "enable_when": [
                    {"question": "2", "operator": "greater", "answer": "5"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = []
        for q in self.questions:
            if q["link_id"] == "3":
                responses.append(
                    {"question_id": q["id"], "values": [{"value": "false"}]}
                )
            elif q["link_id"] == "2":
                responses.append({"question_id": q["id"], "values": [{"value": "10"}]})
            elif q["link_id"] == "1":
                responses.append(
                    {"question_id": q["id"], "values": [{"value": "34.5"}]}
                )

        status, data = self._submit(responses)
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")

        errors = data.get("errors", [])
        q2_id = next(q["id"] for q in self.questions if q["link_id"] == "2")
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed" and e["question_id"] == q2_id
                for e in errors
            ),
            f"Expected enable_when_failed for Q2, got {errors}",
        )

    # --- Enable Behavior tests ---
    def test_enable_behavior_all_valid(self):
        # With default "all" behavior, Q3 is enabled if both conditions are met.
        # Q3 enabled if Q1 equals "true" AND Q2 is greater than "8"
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {"link_id": "2", "type": "integer", "text": "Q2"},
            {
                "link_id": "3",
                "type": "decimal",
                "text": "Q3",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"},
                    {"question": "2", "operator": "greater", "answer": "8"},
                ],
            },  # Default enable_behavior is "all"
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Valid: Q1 true, Q2 = 9 (9 > 8)
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "true"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "9"}]},
            {"question_id": self.questions[2]["id"], "values": [{"value": "34.5"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid enable_behavior (all) submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        expected_qids = {q["id"] for q in questionnaire["questions"]}
        self.assertSetEqual(
            saved_qids, expected_qids, "All responses should be present"
        )

    def test_enable_behavior_all_invalid(self):
        """Q3 must raise if any one of its 'all' conditions fails."""
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {"link_id": "2", "type": "integer", "text": "Q2"},
            {
                "link_id": "3",
                "type": "decimal",
                "text": "Q3",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"},
                    {"question": "2", "operator": "greater", "answer": "8"},
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Q1 = true but Q2 = 7 (so second condition fails) → Q3 disabled
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "true"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "7"}]},
            {"question_id": self.questions[2]["id"], "values": [{"value": "34.5"}]},
        ]
        status, data = self._submit(responses)

        # Expect a 400 with enable_when_failed for Q3
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        q3_id = self.questions[2]["id"]
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed" and e["question_id"] == q3_id
                for e in errors
            ),
            f"Expected enable_when_failed for Q3, got {errors}",
        )

    def test_enable_behavior_any_valid(self):
        # With "any" behavior, Q3 is enabled if at least one condition is met.
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {"link_id": "2", "type": "integer", "text": "Q2"},
            {
                "link_id": "3",
                "type": "decimal",
                "text": "Q3",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"},
                    {"question": "2", "operator": "greater", "answer": "8"},
                ],
                "enable_behavior": "any",
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Valid: Q1 false but Q2 = 9 (one condition met) enables Q3.
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "false"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "9"}]},
            {"question_id": self.questions[2]["id"], "values": [{"value": "34.5"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid enable_behavior (any) submission should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        expected_qids = {q["id"] for q in questionnaire["questions"]}
        self.assertSetEqual(
            saved_qids, expected_qids, "All responses should be present"
        )

    def test_enable_behavior_any_invalid(self):
        """Q3 must raise if none of its 'any' conditions are met."""
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {"link_id": "2", "type": "integer", "text": "Q2"},
            {
                "link_id": "3",
                "type": "decimal",
                "text": "Q3",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"},
                    {"question": "2", "operator": "greater", "answer": "8"},
                ],
                "enable_behavior": "any",
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Q1=false AND Q2=7 → neither condition met, so Q3 disabled
        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "false"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "7"}]},
            {"question_id": self.questions[2]["id"], "values": [{"value": "34.5"}]},
        ]
        status, data = self._submit(responses)

        # Expect a 400 with an enable_when_failed error for Q3
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        q3_id = self.questions[2]["id"]
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed" and e["question_id"] == q3_id
                for e in errors
            ),
            f"Expected enable_when_failed for Q3, got {errors}",
        )

    def test_nested_group_enable_when_valid(self):
        """
        Valid case:
        - Q1 = true → enables Group G1
        - Q2 (in G1) = true → enables Q3
        - Q3 is submitted → all questions saved
        """
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "grp-1",
                "type": "group",
                "text": "Group G1",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
                "questions": [
                    {"link_id": "2", "type": "boolean", "text": "Q2"},
                    {
                        "link_id": "3",
                        "type": "decimal",
                        "text": "Q3",
                        "enable_when": [
                            {"question": "2", "operator": "equals", "answer": "true"}
                        ],
                    },
                ],
            },
        ]

        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = []

        for q in questionnaire["questions"]:
            if q["type"] == "group":
                self.questions.extend(q["questions"])
            else:
                self.questions.append(q)

        q1 = next(q for q in self.questions if q["link_id"] == "1")
        q2 = next(q for q in self.questions if q["link_id"] == "2")
        q3 = next(q for q in self.questions if q["link_id"] == "3")

        responses = [
            {"question_id": q1["id"], "values": [{"value": "true"}]},
            {"question_id": q2["id"], "values": [{"value": "true"}]},
            {"question_id": q3["id"], "values": [{"value": "42.0"}]},
        ]

        status_code, response_data = self._submit(responses)
        self.assertEqual(status_code, 200)

        saved_qids = {resp["question_id"] for resp in response_data["responses"]}
        self.assertSetEqual(saved_qids, {q1["id"], q2["id"], q3["id"]})

    def test_nested_group_enable_when_invalid(self):
        """
        Invalid case:
        - Q1 = false → disables Group G1
        - Q2 and Q3 are ignored even if submitted
        Now should raise a 400 with an enable_when_failed on the group itself.
        """
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "grp-1",
                "type": "group",
                "text": "Group G1",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
                "questions": [
                    {"link_id": "2", "type": "boolean", "text": "Q2"},
                    {
                        "link_id": "3",
                        "type": "decimal",
                        "text": "Q3",
                        "enable_when": [
                            {"question": "2", "operator": "equals", "answer": "true"}
                        ],
                    },
                ],
            },
        ]

        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        # flatten to find child IDs
        flat = []
        for q in questionnaire["questions"]:
            if q["type"] == "group":
                flat.extend(q["questions"])
            else:
                flat.append(q)
        q1 = next(q for q in flat if q["link_id"] == "1")
        q2 = next(q for q in flat if q["link_id"] == "2")
        q3 = next(q for q in flat if q["link_id"] == "3")

        responses = [
            {"question_id": q1["id"], "values": [{"value": "false"}]},  # disables group
            {"question_id": q2["id"], "values": [{"value": "true"}]},
            {"question_id": q3["id"], "values": [{"value": "42.0"}]},
        ]

        status, data = self._submit(responses)
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        group_q = next(q for q in questionnaire["questions"] if q["link_id"] == "grp-1")
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed" and e["question_id"] == group_q["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for group 'grp-1', got {errors}",
        )

    def test_nested_group_partial_enable_inner_question_invalid(self):
        """
        Case:
        - Q1 = true → enables Group G1
        - Q2 = false → disables Q3 inside the group
        Now should raise a 400 with enable_when_failed on Q3.
        """
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "grp-1",
                "type": "group",
                "text": "Group G1",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
                "questions": [
                    {"link_id": "2", "type": "boolean", "text": "Q2"},
                    {
                        "link_id": "3",
                        "type": "decimal",
                        "text": "Q3",
                        "enable_when": [
                            {"question": "2", "operator": "equals", "answer": "true"}
                        ],
                    },
                ],
            },
        ]

        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        # flatten to find child IDs
        flat = []
        for q in questionnaire["questions"]:
            if q["type"] == "group":
                flat.extend(q["questions"])
            else:
                flat.append(q)
        q1 = next(q for q in flat if q["link_id"] == "1")
        q2 = next(q for q in flat if q["link_id"] == "2")
        q3 = next(q for q in flat if q["link_id"] == "3")

        responses = [
            {"question_id": q1["id"], "values": [{"value": "true"}]},  # enable group
            {
                "question_id": q2["id"],
                "values": [{"value": "false"}],
            },  # Q2 answered false
            {
                "question_id": q3["id"],
                "values": [{"value": "42.0"}],
            },  # Q3 condition fails
        ]

        status, data = self._submit(responses)
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed" and e["question_id"] == q3["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q3, got {errors}",
        )

    def test_deep_nested_group_enable_when_valid(self):
        """
        Valid case:
        - Q1 = true → enables G1
        - Q2 = true → enables G2
        - Q3 = "yes" → enables Q4
        """
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "grp-1",
                "type": "group",
                "text": "Group G1",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
                "questions": [
                    {"link_id": "2", "type": "boolean", "text": "Q2"},
                    {
                        "link_id": "grp-2",
                        "type": "group",
                        "text": "Group G2",
                        "enable_when": [
                            {"question": "2", "operator": "equals", "answer": "true"}
                        ],
                        "questions": [
                            {"link_id": "3", "type": "string", "text": "Q3"},
                            {
                                "link_id": "4",
                                "type": "decimal",
                                "text": "Q4",
                                "enable_when": [
                                    {
                                        "question": "3",
                                        "operator": "equals",
                                        "answer": "yes",
                                    }
                                ],
                            },
                        ],
                    },
                ],
            },
        ]

        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        flat_questions = []

        for q in questionnaire["questions"]:
            if q["type"] == "group":
                for sub in q["questions"]:
                    if sub["type"] == "group":
                        flat_questions.extend(sub["questions"])
                    else:
                        flat_questions.append(sub)
            else:
                flat_questions.append(q)

        flat_questions += [
            q for q in questionnaire["questions"] if q["type"] != "group"
        ]

        q1 = next(q for q in flat_questions if q["link_id"] == "1")
        q2 = next(q for q in flat_questions if q["link_id"] == "2")
        q3 = next(q for q in flat_questions if q["link_id"] == "3")
        q4 = next(q for q in flat_questions if q["link_id"] == "4")

        responses = [
            {"question_id": q1["id"], "values": [{"value": "true"}]},
            {"question_id": q2["id"], "values": [{"value": "true"}]},
            {"question_id": q3["id"], "values": [{"value": "yes"}]},
            {"question_id": q4["id"], "values": [{"value": "42.0"}]},
        ]

        status_code, response_data = self._submit(responses)
        self.assertEqual(status_code, 200)

        saved_qids = {resp["question_id"] for resp in response_data["responses"]}
        self.assertSetEqual(saved_qids, {q1["id"], q2["id"], q3["id"], q4["id"]})

    def test_deep_nested_group_enable_when_invalid(self):
        """
        Invalid case:
        - Q1 = true → enables G1
        - Q2 = false → disables G2 and everything inside
        - Q3 and Q4 should be ignored even if submitted
        Now should raise a 400 with enable_when_failed on the nested group 'grp-2'.
        """
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "grp-1",
                "type": "group",
                "text": "Group G1",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
                "questions": [
                    {"link_id": "2", "type": "boolean", "text": "Q2"},
                    {
                        "link_id": "grp-2",
                        "type": "group",
                        "text": "Group G2",
                        "enable_when": [
                            {"question": "2", "operator": "equals", "answer": "true"}
                        ],
                        "questions": [
                            {"link_id": "3", "type": "string", "text": "Q3"},
                            {
                                "link_id": "4",
                                "type": "decimal",
                                "text": "Q4",
                                "enable_when": [
                                    {
                                        "question": "3",
                                        "operator": "equals",
                                        "answer": "yes",
                                    }
                                ],
                            },
                        ],
                    },
                ],
            },
        ]

        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire

        # locate the nested group objects
        grp1 = next(q for q in questionnaire["questions"] if q["link_id"] == "grp-1")
        grp2 = next(q for q in grp1["questions"] if q["link_id"] == "grp-2")

        # build responses: Q1=true (enables G1), Q2=false (disables G2), plus Q3/Q4
        flat = []
        for sub in grp1["questions"]:
            if sub["link_id"] == "grp-2":
                flat.extend(sub["questions"])
            else:
                flat.append(sub)
        q1 = next(q for q in questionnaire["questions"] if q["link_id"] == "1")
        q2 = next(q for q in flat if q["link_id"] == "2")
        q3 = next(q for q in flat if q["link_id"] == "3")
        q4 = next(q for q in flat if q["link_id"] == "4")

        responses = [
            {"question_id": q1["id"], "values": [{"value": "true"}]},
            {"question_id": q2["id"], "values": [{"value": "false"}]},
            {"question_id": q3["id"], "values": [{"value": "yes"}]},
            {"question_id": q4["id"], "values": [{"value": "42.0"}]},
        ]

        status, data = self._submit(responses)
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed" and e["question_id"] == grp2["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for 'grp-2', got {errors}",
        )

    def test_remove_nested_groups_recursively_when_parent_group_disabled(self):
        """
        Q1 = false → disables G1
        G1 contains nested group G2
        G2 contains Q2 and Q3
        Submitting answers for Q2 and Q3 should now raise a 400 on the parent group 'grp-1'.
        """
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "grp-1",
                "type": "group",
                "text": "Group G1",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
                "questions": [
                    {
                        "link_id": "grp-2",
                        "type": "group",
                        "text": "Group G2",
                        "questions": [
                            {"link_id": "2", "type": "boolean", "text": "Q2"},
                            {"link_id": "3", "type": "decimal", "text": "Q3"},
                        ],
                    }
                ],
            },
        ]

        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire

        # flatten to find Q1, Q2, Q3
        flat = []
        for q in questionnaire["questions"]:
            if q["type"] == "group":
                for sub in q["questions"]:
                    if sub["type"] == "group":
                        flat.extend(sub["questions"])
                    else:
                        flat.append(sub)
            else:
                flat.append(q)
        flat += [q for q in questionnaire["questions"] if q["type"] != "group"]

        q1 = next(q for q in flat if q["link_id"] == "1")
        q2 = next(q for q in flat if q["link_id"] == "2")
        q3 = next(q for q in flat if q["link_id"] == "3")
        grp1 = next(q for q in questionnaire["questions"] if q["link_id"] == "grp-1")

        responses = [
            {"question_id": q1["id"], "values": [{"value": "false"}]},  # disables G1
            {"question_id": q2["id"], "values": [{"value": "true"}]},
            {"question_id": q3["id"], "values": [{"value": "45.6"}]},
        ]

        status, data = self._submit(responses)
        self.assertEqual(status, 400, f"Expected 400 but got {status}: {data}")
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed" and e["question_id"] == grp1["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for 'grp-1', got {errors}",
        )

    def test_enable_when_boolean_answer_as_boolean(self):
        # Q2 is enabled if Q1 == true (actual boolean True, not string)
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "equals", "answer": "true"}
                ],
            },
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        responses = [
            {"question_id": self.questions[0]["id"], "values": [{"value": "true"}]},
            {"question_id": self.questions[1]["id"], "values": [{"value": "10"}]},
        ]
        status_code, response_data = self._submit(responses)
        self.assertEqual(
            status_code,
            200,
            f"Valid boolean condition with actual boolean True should succeed: {response_data}",
        )
        saved_qids = {
            resp["question_id"] for resp in response_data.get("responses", [])
        }
        self.assertIn(self.questions[0]["id"], saved_qids, "Q1 should be saved")
        self.assertIn(self.questions[1]["id"], saved_qids, "Q2 should be enabled")

    def test_exists_operator_false(self):
        """Q2 must be enabled when Q1 is unanswered and enable_when exists=false."""
        questions = [
            {"link_id": "1", "type": "boolean", "text": "Q1"},
            {
                "link_id": "2",
                "type": "integer",
                "text": "Q2",
                "enable_when": [
                    {"question": "1", "operator": "exists", "answer": "false"}
                ],
            },
        ]
        # Create questionnaire and stash slug/questions
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Only submit Q2 (Q1 omitted → all_values = [])
        responses = [
            {
                "question_id": self.questions[1]["id"],
                "values": [{"value": "42"}],
            },
        ]
        status, data = self._submit(responses)

        # Should succeed and include Q2 since exists=false and no Q1 answer
        self.assertEqual(status, 200, f"Expected 200 but got {status}: {data}")
        saved_qids = {r["question_id"] for r in data["responses"]}
        self.assertIn(
            self.questions[1]["id"],
            saved_qids,
            "Q2 should be present when Q1 is unanswered and exists=false",
        )


class RequiredFieldValidationTests(QuestionnaireTestBase):
    """
    Test suite focusing on validation of required fields in questionnaires.

    Ensures that questionnaires properly enforce required field constraints
    and provide appropriate error messages for missing required values.
    """

    def _create_questionnaire(self):
        """
        Creates a questionnaire with mandatory fields for testing required field validation.

        Returns:
            dict: Questionnaire definition with required fields
        """
        questionnaire_definition = {
            "title": "Required Fields Assessment",
            "slug": "mandatory-fields-test",
            "description": "Questionnaire testing required field validation",
            "status": "active",
            "subject_type": "patient",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": [
                {
                    "link_id": "1",
                    "type": "boolean",
                    "text": "Mandatory response field",
                    "required": True,
                    "code": {
                        "display": "Test Value",
                        "system": "http://test_system.care/test",
                        "code": "123",
                    },
                }
            ],
        }

        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_definition), format="json"
        )
        self.assertEqual(
            response.status_code,
            200,
            f"Questionnaire creation failed: {response.json()}",
        )
        return response.json()

    def test_missing_required_field_submission(self):
        """
        Verifies that submitting a questionnaire without required field values returns appropriate errors.
        """
        question = self.questions[0]
        payload = self._create_submission_payload(question["id"], None)
        payload["results"][0]["values"] = []

        status_code, response_data = self._submit_questionnaire(payload)

        self.assertEqual(status_code, 400)
        self.assertIn("errors", response_data)
        error = response_data["errors"][0]
        self.assertEqual(error["type"], "values_missing")
        self.assertEqual(error["question_id"], question["id"])
        self.assertIn("No value provided for question", error["msg"])


class RepeatableGroupsValidationTests(QuestionnaireTestBase):
    """
    Test suite for validating question groups in questionnaires.

    Ensures that questionnaires repeating groups are correctly validated.
    Observation components are also validated to ensure they are correctly created.
    """

    def setUp(self):
        self.user = self.create_super_user()
        self.organization = self.create_organization(org_type="govt")
        self.facility = self.create_facility(self.user)
        self.facility_organization = self.create_facility_organization(self.facility)
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.client.force_authenticate(user=self.user)

        self.base_url = reverse("questionnaire-list")
        self.default_code = {
            "display": "Test Value",
            "system": "http://test_system.care/test",
            "code": "123",
        }

    def _create_questionnaire(self, questions=None):
        """
        Creates a questionnaire with the given list of questions.
        A base code template is added to each question and a unique slug is generated.
        """
        questionnaire_definition = {
            "title": "Test Questionnaire",
            "slug": f"test-repeat-ques-{uuid.uuid4()!s}"[:20],
            "description": "Questionnaire for testing repeatable groups",
            "status": "active",
            "subject_type": "encounter",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": questions,
        }
        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_definition), format="json"
        )
        self.assertEqual(
            response.status_code,
            200,
            f"Questionnaire creation failed: {response.json()}",
        )
        return response.json()

    def _create_submission_payload(self, results):
        """
        Creates a standardized submission payload for questionnaire testing.

        Args:
            question_id (str): The ID of the question being answered
            answer_value: The value to submit as the answer

        Returns:
            dict: A properly formatted submission payload
        """
        return {
            "resource_id": str(self.encounter.external_id),
            "patient": str(self.patient.external_id),
            "encounter": str(self.encounter.external_id),
            "results": results,
        }

    def test_repeatable_group_responses(self):
        """
        Tests the validation of repeatable question groups in a questionnaire.
        """
        questions = [
            {
                "link_id": "1",
                "id": deterministic_uuid("1"),
                "type": "group",
                "text": "Repeatable Group",
                "code": self.default_code,
                "repeats": True,
                "is_component": True,
                "questions": [
                    {
                        "link_id": "1.1",
                        "id": deterministic_uuid("1.1"),
                        "type": "boolean",
                        "text": "Within normal range",
                        "code": {
                            "display": "Test Value Child",
                            "system": "http://test_system.care/test",
                            "code": "123-child",
                        },
                    },
                    {
                        "link_id": "1.2",
                        "id": deterministic_uuid("1.2"),
                        "type": "decimal",
                        "text": "Measurement",
                        "code": {
                            "display": "Test Value Child",
                            "system": "http://test_system.care/test",
                            "code": "124-child",
                        },
                    },
                ],
            }
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Test submission with valid data
        payload = self._create_submission_payload(
            [
                {
                    "question_id": deterministic_uuid("1"),
                    "sub_results": [
                        [
                            {
                                "question_id": deterministic_uuid("1.1"),
                                "values": [{"value": "true"}],
                            }
                        ],
                        [
                            {
                                "question_id": deterministic_uuid("1.1"),
                                "values": [{"value": "false"}],
                            },
                            {
                                "question_id": deterministic_uuid("1.2"),
                                "values": [{"value": "34.5"}],
                            },
                        ],
                    ],
                }
            ]
        )
        status_code, response = self._submit_questionnaire(payload)
        self.assertEqual(
            status_code, 200, f"Questionnaire submission failed: {response}"
        )
        self.assertEqual(
            response["cleaned_response"],
            {"1": [{"1.1": True}, {"1.1": False, "1.2": 34.5}]},
        )
        observations = Observation.objects.filter(
            questionnaire_response__external_id=response["id"],
        )
        self.assertEqual(observations.count(), 2, "Two observations should be created")
        for observation in observations:
            self.assertEqual(observation.main_code, self.default_code)
            self.assertGreater(
                len(observation.component),
                0,
                "Each observation should have at least one component",
            )

    def test_repeatable_group_responses_validation(self):
        """
        Tests the validation of repeatable question groups in a questionnaire.
        """
        questions = [
            {
                "link_id": "1",
                "id": deterministic_uuid("1"),
                "type": "group",
                "text": "Repeatable Group",
                "code": self.default_code,
                "repeats": True,
                "is_component": True,
                "questions": [
                    {
                        "link_id": "1.1",
                        "id": deterministic_uuid("1.1"),
                        "type": "boolean",
                        "text": "Within normal range",
                        "required": True,
                        "code": {
                            "display": "Test Value Child",
                            "system": "http://test_system.care/test",
                            "code": "123-child",
                        },
                    },
                    {
                        "link_id": "1.2",
                        "id": deterministic_uuid("1.2"),
                        "type": "decimal",
                        "text": "Measurement",
                        "code": {
                            "display": "Test Value Child",
                            "system": "http://test_system.care/test",
                            "code": "124-child",
                        },
                    },
                ],
            }
        ]
        questionnaire = self._create_questionnaire(questions)
        self.questionnaire_data = questionnaire
        self.questions = questionnaire["questions"]

        # Test submission with valid data
        payload = self._create_submission_payload(
            [
                {
                    "question_id": deterministic_uuid("1"),
                    "sub_results": [
                        [
                            {
                                "question_id": deterministic_uuid("1.1"),
                                "values": [{"value": "true"}],
                            }
                        ],
                        [
                            {
                                "question_id": deterministic_uuid("1.2"),
                                "values": [{"value": "34.5"}],
                            },
                        ],
                    ],
                }
            ]
        )
        submit_url = reverse(
            "questionnaire-submit",
            kwargs={"external_id": self.questionnaire_data["id"]},
        )
        response = self.client.post(submit_url, payload, format="json")
        self.assertEqual(
            response.status_code,
            400,
            f"Questionnaire submission should fail: {response.json()}",
        )
        self.assertContains(response, "Question not answered", status_code=400)


class RequiredGroupValidationTests(QuestionnaireTestBase):
    """
    Test suite for validating required question groups in questionnaires.

    Tests the validation of grouped questions where the entire group
    is marked as required, ensuring proper handling of group-level
    requirements and appropriate error messages.
    """

    def _create_questionnaire(self):
        """
        Creates a questionnaire with required question groups for testing group validation.

        Returns:
            dict: Questionnaire definition with required question groups
        """
        questionnaire_definition = {
            "title": "Required Groups Assessment",
            "slug": "mandatory-groups-test",
            "description": "Questionnaire testing required group validation",
            "status": "active",
            "subject_type": "patient",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": [
                {
                    "styling_metadata": {"layout": "vertical"},
                    "link_id": "grp-1",
                    "type": "group",
                    "text": "Vital Signs Group",
                    "code": {
                        "display": "Test Value",
                        "system": "http://test_system.care/test",
                        "code": "123",
                    },
                    "required": True,
                    "questions": [
                        {
                            "link_id": "1",
                            "type": "boolean",
                            "text": "Within normal range",
                            "code": {
                                "display": "Test Value",
                                "system": "http://test_system.care/test",
                                "code": "123",
                            },
                        }
                    ],
                }
            ],
        }

        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_definition), format="json"
        )
        self.assertEqual(
            response.status_code,
            200,
            f"Questionnaire creation failed: {response.json()}",
        )

        return response.json()

    def test_missing_required_group_submission(self):
        """
        Verifies that submitting a questionnaire without required group values returns appropriate errors.
        """
        question = self.questions[0]["questions"][0]
        payload = self._create_submission_payload(question["id"], None)
        payload["results"][0]["values"] = []

        status_code, response_data = self._submit_questionnaire(payload)

        self.assertEqual(status_code, 400)
        self.assertIn("errors", response_data)
        error = response_data["errors"][0]
        self.assertEqual(error["type"], "values_missing")
        self.assertEqual(error["question_id"], question["id"])
        self.assertIn("No value provided for question", error["msg"])


class QuestionnairePermissionTests(QuestionnaireTestBase):
    """
    Test suite for verifying questionnaire access control and permissions.

    Tests various permission scenarios including read, write, and delete operations
    to ensure proper access control enforcement for different user roles.
    """

    def setUp(self):
        super().setUp()
        self.user = self.create_user()
        self.organization = self.create_organization(org_type="govt")
        self.patient = self.create_patient()
        self.client.force_authenticate(user=self.user)
        self.super_user = self.create_super_user()

    def _create_questionnaire(self):
        """
        Creates a basic questionnaire for testing permission controls.

        Returns:
            dict: Basic questionnaire definition for permission testing
        """
        return {
            "title": "Permission Test Assessment",
            "slug": "permission-test",
            "description": "Questionnaire for testing access controls",
            "status": "active",
            "subject_type": "patient",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": [
                {
                    "link_id": "1",
                    "type": "boolean",
                    "text": "Test question",
                    "required": True,
                    "code": {
                        "display": "Test Value",
                        "system": "http://test_system.care/test",
                        "code": "123",
                    },
                }
            ],
        }

    def create_questionnaire_instance(self, **kwargs):
        self.client.force_authenticate(self.super_user)
        response = self.client.post(
            self.base_url,
            with_question_ids(self._create_questionnaire() | kwargs),
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        if kwargs.get("auth_context", "instance") == "instance":
            linked = self.client.post(
                reverse(
                    "questionnaire-set-organizations",
                    kwargs={"external_id": response.data["id"]},
                ),
                {"organizations": [str(self.organization.external_id)]},
                format="json",
            )
            self.assertEqual(linked.status_code, 200, linked.data)
        self.client.force_authenticate(self.user)
        return response.json()

    def test_questionnaire_list_hides_inaccessible_questionnaires(self):
        self.create_questionnaire_instance()
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 0)

    def test_questionnaire_list_access_granted(self):
        """
        Verifies that users with read permissions can successfully list questionnaires.
        Tests proper access grant for users with explicit read permissions.
        """
        permissions = [QuestionnairePermissions.can_read_questionnaire.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        questionnaire = self.create_questionnaire_instance()
        response = self.client.get(self.base_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [item["id"] for item in response.data["results"]], [questionnaire["id"]]
        )

    def test_questionnaire_creation_access_denied(self):
        """
        Verifies that users without proper permissions cannot create new questionnaires.
        Tests the write permission enforcement for questionnaire creation.
        """
        response = self.client.post(
            self.base_url,
            with_question_ids(self._create_questionnaire()),
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_instance_questionnaire_creation_requires_a_superuser(self):
        """Organization write permission does not grant instance creation rights."""
        permissions = [QuestionnairePermissions.can_write_questionnaire.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        questionnaire_data = self._create_questionnaire()
        questionnaire_data["title"] = ""
        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_data), format="json"
        )
        self.assertEqual(response.status_code, 400)

        questionnaire_data["title"] = self.fake.text(max_nb_chars=255)
        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_data), format="json"
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.client.force_authenticate(self.super_user)
        response = self.client.post(
            self.base_url, with_question_ids(questionnaire_data), format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_questionnaire_retrieval_access_denied(self):
        """
        Verifies that users without proper permissions cannot retrieve individual questionnaires.
        Tests access control for detailed questionnaire viewing.
        """
        facility = self.create_facility(user=self.super_user)
        self.create_facility_organization(facility=facility, org_type="root")
        questionnaire = self.create_questionnaire_instance(
            auth_context="facility",
            facility=str(facility.external_id),
            subject_type="encounter",
        )
        detail_url = reverse(
            "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
        )
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 403)

    def test_questionnaire_retrieval_access_granted(self):
        """
        Verifies that users with read permissions can successfully retrieve questionnaires.
        Tests proper access grant for viewing detailed questionnaire information.
        """
        permissions = [QuestionnairePermissions.can_read_questionnaire.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        questionnaire = self.create_questionnaire_instance()
        detail_url = reverse(
            "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
        )
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 200)

    def test_questionnaire_deletion_access_denied(self):
        """
        Verifies that regular users cannot delete questionnaires even with write permissions.
        Tests that deletion is restricted to super users only.
        """
        # Grant both read and write permissions but verify deletion still fails
        permissions = [
            QuestionnairePermissions.can_write_questionnaire.name,
            QuestionnairePermissions.can_read_questionnaire.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        questionnaire = self.create_questionnaire_instance()
        detail_url = reverse(
            "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
        )
        response = self.client.delete(detail_url)
        self.assertEqual(response.status_code, 403)

    def test_questionnaire_deletion_super_user_allowed(self):
        """
        Verifies that super users can successfully delete questionnaires.
        Tests the highest level of access control for questionnaire management.
        """
        questionnaire = self.create_questionnaire_instance()
        detail_url = reverse(
            "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
        )
        self.client.force_authenticate(user=self.super_user)

        response = self.client.delete(detail_url)
        self.assertEqual(response.status_code, 204)

    def test_questionnaire_update_access_denied(self):
        """
        Verifies that regular users cannot update questionnaires even with basic permissions.
        Tests update restriction enforcement for questionnaire modification.
        """
        permissions = [
            QuestionnairePermissions.can_write_questionnaire.name,
            QuestionnairePermissions.can_read_questionnaire.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        questionnaire = self.create_questionnaire_instance()
        detail_url = reverse(
            "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
        )

        updated_data = self._create_questionnaire()
        updated_data["questions"] = [
            {"link_id": "1", "type": "boolean", "text": "Modified question text"}
        ]

        response = self.client.put(
            detail_url, with_question_ids(updated_data), format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_questionnaire_update_super_user_allowed(self):
        """
        Verifies that super users can successfully update questionnaires.
        Tests proper update functionality for authorized users and validates
        the applied changes.
        """
        questionnaire = self.create_questionnaire_instance()
        detail_url = reverse(
            "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
        )
        self.client.force_authenticate(user=self.super_user)

        updated_data = self._create_questionnaire()
        updated_data["description"] = ""
        updated_data["questions"] = [
            {
                "link_id": "1",
                "type": "boolean",
                "text": "Modified question text",
                "code": {
                    "display": "Test Value",
                    "system": "http://test_system.care/test",
                    "code": "123",
                },
            }
        ]

        response = self.client.put(
            detail_url, with_question_ids(updated_data), format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["questions"][0]["text"], "Modified question text"
        )
        self.assertEqual(response.json()["description"], "")

    # def test_active_questionnaire_modification_prevented(self):
    #     """
    #     Verifies that active questionnaires with submitted responses cannot be modified.
    #     Tests the business rule that prevents modification of questionnaires that are
    #     already in use to maintain data integrity.
    #     """
    #     # Create and submit a response to make the questionnaire active
    #     questionnaire = self.create_questionnaire_instance()
    #     self.questionnaire_data = questionnaire
    #     detail_url = reverse(
    #         "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
    #     )
    #     self.client.force_authenticate(user=self.super_user)
    #
    #     # Submit a response to activate the questionnaire
    #     question = questionnaire["questions"][0]
    #     submission_payload = self._create_submission_payload(question["id"], None)
    #     self._submit_questionnaire(submission_payload)
    #
    #     # Attempt to modify the active questionnaire
    #     updated_data = self._create_questionnaire()
    #     updated_data["questions"] = [
    #         {"link_id": "1", "type": "boolean", "text": "Modified question text"}
    #     ]
    #
    #     response = self.client.put(detail_url, with_question_ids(updated_data), format="json")
    #     response_data = response.json()
    #
    #     self.assertEqual(response.status_code, 400)
    #     self.assertIn("errors", response_data)
    #     error = response_data["errors"][0]
    #     self.assertEqual(error["type"], "validation_error")
    #     self.assertIn("Cannot edit an active questionnaire", error["msg"])

    def test_questionnaire_organization_list_access_denied(self):
        """
        Verifies that users without proper permissions cannot view the organizations
        associated with a questionnaire.

        """
        questionnaire = self.create_questionnaire_instance()
        organization_list_url = reverse(
            "questionnaire-get-organizations",
            kwargs={"external_id": questionnaire["id"]},
        )
        response = self.client.get(organization_list_url)
        self.assertEqual(response.status_code, 403)

    def test_questionnaire_organization_list_requires_a_superuser(self):
        """Instance organization links are visible to instance administrators."""
        permissions = [QuestionnairePermissions.can_read_questionnaire.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        questionnaire = self.create_questionnaire_instance()
        organization_list_url = reverse(
            "questionnaire-get-organizations",
            kwargs={"external_id": questionnaire["id"]},
        )
        response = self.client.get(organization_list_url)
        self.assertEqual(response.status_code, 403, response.data)
        self.client.force_authenticate(self.super_user)
        response = self.client.get(organization_list_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            [item["id"] for item in response.data["results"]],
            [str(self.organization.external_id)],
        )

    def test_set_organizations_without_authentication(self):
        """Tests that setting organizations without authentication returns 403 forbidden."""
        questionnaire = self.create_questionnaire_instance()
        url = reverse(
            "questionnaire-set-organizations",
            kwargs={"external_id": questionnaire["id"]},
        )

        self.client.force_authenticate(None)
        payload = {"organizations": [self.create_organization().external_id]}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 403)

    def test_set_organizations_with_read_only_access(self):
        """Tests that setting organizations with read-only permissions returns 403 forbidden."""
        questionnaire = self.create_questionnaire_instance()
        url = reverse(
            "questionnaire-set-organizations",
            kwargs={"external_id": questionnaire["id"]},
        )

        permissions = [QuestionnairePermissions.can_read_questionnaire.name]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        payload = {"organizations": [self.create_organization().external_id]}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 403)

    def test_set_organizations_with_invalid_organization_id(self):
        """Tests that setting organizations with non-existent organization ID returns 404 not found."""
        questionnaire = self.create_questionnaire_instance()
        url = reverse(
            "questionnaire-set-organizations",
            kwargs={"external_id": questionnaire["id"]},
        )

        permissions = [
            QuestionnairePermissions.can_read_questionnaire.name,
            QuestionnairePermissions.can_write_questionnaire.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        payload = {"organizations": [uuid.uuid4()]}
        self.client.force_authenticate(self.super_user)
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 404)

    def test_set_organizations_without_organization_access(self):
        """Tests that setting organizations without access to target organization returns 403 forbidden."""
        questionnaire = self.create_questionnaire_instance()
        url = reverse(
            "questionnaire-set-organizations",
            kwargs={"external_id": questionnaire["id"]},
        )

        permissions = [
            QuestionnairePermissions.can_read_questionnaire.name,
            QuestionnairePermissions.can_write_questionnaire.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        payload = {"organizations": [self.create_organization().external_id]}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 403)

    def test_set_organizations_with_valid_access(self):
        """Tests that setting organizations succeeds with proper permissions and organization access."""
        questionnaire = self.create_questionnaire_instance()
        url = reverse(
            "questionnaire-set-organizations",
            kwargs={"external_id": questionnaire["id"]},
        )

        permissions = [
            QuestionnairePermissions.can_read_questionnaire.name,
            QuestionnairePermissions.can_write_questionnaire.name,
        ]
        role = self.create_role_with_permissions(permissions)
        self.attach_role_organization_user(self.organization, self.user, role)

        payload = {"organizations": [self.organization.external_id]}
        self.client.force_authenticate(self.super_user)
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 200)


class QuestionnaireRepeatableEnableWhenAllBehaviorTests(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_super_user()
        self.organization = self.create_organization()
        self.facility = self.create_facility(self.user)
        self.facility_organization = self.create_facility_organization(self.facility)
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.client.force_authenticate(user=self.user)

        self.base_url = reverse("questionnaire-list")
        self.questionnaire = self._create_questionnaire()
        self.questions = self.questionnaire["questions"]
        self.q_choice = next(q for q in self.questions if q["link_id"] == "1")
        self.q_text = next(q for q in self.questions if q["link_id"] == "2")

    def _create_questionnaire(self):
        data = {
            "title": "Appointment New",
            "slug": "appointment",
            "status": "active",
            "subject_type": "encounter",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": [
                {
                    "id": "3d09bcc5-5007-4166-8e5a-3d9d782be896",
                    "text": "Normal Question",
                    "type": "choice",
                    "link_id": "1",
                    "repeats": True,
                    "answer_option": [{"value": "1"}, {"value": "2"}, {"value": "3"}],
                },
                {
                    "id": "409cabeb-e334-438b-a2a5-d9c378e93528",
                    "text": "New Question",
                    "type": "text",
                    "link_id": "2",
                    "enable_when": [
                        {"answer": "1", "operator": "equals", "question": "1"},
                        {"answer": "2", "operator": "equals", "question": "1"},
                    ],
                    # default enable_behavior = "all"
                },
            ],
        }
        resp = self.client.post(self.base_url, with_question_ids(data), format="json")
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    def _submit(self, results):
        payload = {
            "resource_id": str(self.encounter.external_id),
            "patient": str(self.patient.external_id),
            "encounter": str(self.encounter.external_id),
            "results": results,
        }
        url = reverse(
            "questionnaire-submit", kwargs={"external_id": self.questionnaire["id"]}
        )
        resp = self.client.post(url, payload, format="json")
        return resp.status_code, resp.json()

    def test_text_enabled_when_all_conditions_met(self):
        """Q2 should save when both '1' and '2' are selected."""
        results = [
            {
                "question_id": self.q_choice["id"],
                "values": [{"value": "1"}, {"value": "2"}],
            },
            {"question_id": self.q_text["id"], "values": [{"value": "valid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 200)
        saved = {r["question_id"] for r in data["responses"]}
        self.assertIn(self.q_text["id"], saved)

    def test_text_disabled_if_only_one_condition_met(self):
        """Q2 must raise if only '1' is selected."""
        results = [
            {"question_id": self.q_choice["id"], "values": [{"value": "1"}]},
            {"question_id": self.q_text["id"], "values": [{"value": "invalid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 400)
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.q_text["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for question {self.q_text['id']}, got {errors}",
        )

    def test_text_disabled_if_other_value_selected(self):
        """Q2 must raise if Q1 = '3'."""
        results = [
            {"question_id": self.q_choice["id"], "values": [{"value": "3"}]},
            {"question_id": self.q_text["id"], "values": [{"value": "invalid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 400)
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.q_text["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for question {self.q_text['id']}, got {errors}",
        )

    def test_text_disabled_if_parent_question_missing(self):
        """Q2 must raise if Q1 is omitted."""
        results = [
            {"question_id": self.q_text["id"], "values": [{"value": "invalid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 400)
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.q_text["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for question {self.q_text['id']}, got {errors}",
        )

    def test_text_disabled_if_mixed_values_and_one_match(self):
        """Q2 must raise if Q1 has '2' and '3' (only one of two required)."""
        results = [
            {
                "question_id": self.q_choice["id"],
                "values": [{"value": "2"}, {"value": "3"}],
            },
            {"question_id": self.q_text["id"], "values": [{"value": "invalid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 400)
        errors = data.get("errors", [])
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.q_text["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for question {self.q_text['id']}, got {errors}",
        )


class QuestionnaireRepeatableEnableWhenAnyBehaviorTests(CareAPITestBase):
    def setUp(self):
        super().setUp()
        self.user = self.create_super_user()
        self.organization = self.create_organization()
        self.facility = self.create_facility(self.user)
        self.facility_organization = self.create_facility_organization(self.facility)
        self.patient = self.create_patient()
        self.encounter = self.create_encounter(
            patient=self.patient,
            facility=self.facility,
            organization=self.facility_organization,
        )
        self.client.force_authenticate(user=self.user)

        self.base_url = reverse("questionnaire-list")
        self.questionnaire = self._create_questionnaire()
        self.questions = self.questionnaire["questions"]
        self.q_choice = next(q for q in self.questions if q["link_id"] == "1")
        self.q_text = next(q for q in self.questions if q["link_id"] == "2")

    def _create_questionnaire(self):
        data = {
            "title": "Appointment New - Any",
            "slug": "appointment-any",
            "status": "active",
            "subject_type": "encounter",
            "auth_context": "instance",
            "organizations": [str(self.organization.external_id)],
            "questions": [
                {
                    "id": "3d09bcc5-5007-4166-8e5a-3d9d782be896",
                    "text": "Normal Question",
                    "type": "choice",
                    "link_id": "1",
                    "repeats": True,
                    "answer_option": [{"value": "1"}, {"value": "2"}, {"value": "3"}],
                },
                {
                    "id": "409cabeb-e334-438b-a2a5-d9c378e93528",
                    "text": "New Question",
                    "type": "text",
                    "link_id": "2",
                    "enable_behavior": "any",
                    "enable_when": [
                        {"answer": "1", "operator": "equals", "question": "1"},
                        {"answer": "2", "operator": "equals", "question": "1"},
                    ],
                },
            ],
        }
        resp = self.client.post(self.base_url, with_question_ids(data), format="json")
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    def _submit(self, results):
        payload = {
            "resource_id": str(self.encounter.external_id),
            "patient": str(self.patient.external_id),
            "encounter": str(self.encounter.external_id),
            "results": results,
        }
        url = reverse(
            "questionnaire-submit", kwargs={"external_id": self.questionnaire["id"]}
        )
        resp = self.client.post(url, payload, format="json")
        return resp.status_code, resp.json()

    def test_text_enabled_when_both_conditions_met(self):
        """Q2 should save when both '1' and '2' are selected."""
        results = [
            {
                "question_id": self.q_choice["id"],
                "values": [{"value": "1"}, {"value": "2"}],
            },
            {"question_id": self.q_text["id"], "values": [{"value": "valid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 200)
        saved = {r["question_id"] for r in data["responses"]}
        self.assertIn(self.q_text["id"], saved)

    def test_text_enabled_if_only_one_condition_met(self):
        """Q2 should save if only '1' is selected."""
        results = [
            {"question_id": self.q_choice["id"], "values": [{"value": "1"}]},
            {"question_id": self.q_text["id"], "values": [{"value": "valid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 200)
        saved = {r["question_id"] for r in data["responses"]}
        self.assertIn(self.q_text["id"], saved)

    def test_text_enabled_if_other_value_plus_one_match(self):
        """Q2 should save if '2' and '3' are selected."""
        results = [
            {
                "question_id": self.q_choice["id"],
                "values": [{"value": "2"}, {"value": "3"}],
            },
            {"question_id": self.q_text["id"], "values": [{"value": "valid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 200)
        saved = {r["question_id"] for r in data["responses"]}
        self.assertIn(self.q_text["id"], saved)

    def test_text_disabled_if_no_condition_met(self):
        """Q2 must raise if only '3' is selected."""
        results = [
            {"question_id": self.q_choice["id"], "values": [{"value": "3"}]},
            {"question_id": self.q_text["id"], "values": [{"value": "invalid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 400)
        errors = data.get("errors", [])
        # Assert failure on question_id, not message text
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.q_text["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2 ({self.q_text['id']}), got {errors}",
        )

    def test_text_disabled_if_parent_question_missing(self):
        """Q2 must raise if Q1 is omitted."""
        results = [
            {"question_id": self.q_text["id"], "values": [{"value": "invalid"}]},
        ]
        status, data = self._submit(results)
        self.assertEqual(status, 400)
        errors = data.get("errors", [])
        # Assert failure on question_id, not message text
        self.assertTrue(
            any(
                e["type"] == "enable_when_failed"
                and e["question_id"] == self.q_text["id"]
                for e in errors
            ),
            f"Expected enable_when_failed for Q2 ({self.q_text['id']}), got {errors}",
        )


class QuestionnaireSlugUniquenessTests(CareAPITestBase):
    """
    Duplicate slugs must be rejected with a 400 validation error (scoped by
    auth context) instead of failing with an IntegrityError on save.
    """

    def setUp(self):
        super().setUp()
        self.user = self.create_super_user()
        self.facility = self.create_facility(user=self.user)
        self.other_facility = self.create_facility(user=self.user)
        self.client.force_authenticate(user=self.user)
        self.base_url = reverse("questionnaire-list")

    def _payload(self, slug, facility=None):
        return {
            "title": slug,
            "slug": slug,
            "description": "",
            "status": "active",
            "subject_type": "encounter",
            "version": "1.0",
            "questions": [],
            "actions": [],
            "auth_context": "facility",
            "facility": str((facility or self.facility).external_id),
        }

    def _create(self, slug, facility=None):
        return self.client.post(
            self.base_url, self._payload(slug, facility), format="json"
        )

    def _detail_url(self, questionnaire):
        return reverse(
            "questionnaire-detail", kwargs={"external_id": questionnaire["id"]}
        )

    def assert_duplicate_slug_error(self, response):
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(
            response.json()["errors"][0]["msg"],
            "Questionnaire with this slug already exists.",
        )

    def test_duplicate_slug_in_same_facility_returns_400(self):
        self.assertEqual(self._create("same-slug").status_code, 200)

        response = self._create("same-slug")

        self.assert_duplicate_slug_error(response)

    def test_same_slug_in_different_facility_is_allowed(self):
        self.assertEqual(self._create("same-slug").status_code, 200)

        response = self._create("same-slug", facility=self.other_facility)

        self.assertEqual(response.status_code, 200, response.content)

    def test_update_to_existing_slug_returns_400(self):
        self._create("first-slug")
        second = self._create("second-slug").json()

        response = self.client.put(
            self._detail_url(second), self._payload("first-slug"), format="json"
        )

        self.assert_duplicate_slug_error(response)

    def test_update_keeping_own_slug_is_allowed(self):
        questionnaire = self._create("own-slug").json()

        response = self.client.put(
            self._detail_url(questionnaire), self._payload("own-slug"), format="json"
        )

        self.assertEqual(response.status_code, 200, response.content)


class QuestionnaireFacilityIsNullFilterTests(CareAPITestBase):
    """
    The facility_isnull filter lists questionnaires with or without a facility
    instead of failing the request.
    """

    def setUp(self):
        super().setUp()
        self.user = self.create_super_user()
        organization = self.create_organization(org_type="govt")
        facility = self.create_facility(user=self.user)
        self.client.force_authenticate(user=self.user)
        self.base_url = reverse("questionnaire-list")
        self.instance_questionnaire_id = self._create(
            "instance-questionnaire",
            auth_context="instance",
            organizations=[str(organization.external_id)],
        )
        self.facility_questionnaire_id = self._create(
            "facility-questionnaire",
            auth_context="facility",
            facility=str(facility.external_id),
        )

    def _create(self, slug, **extra):
        response = self.client.post(
            self.base_url,
            {
                "title": slug,
                "slug": slug,
                "description": "",
                "status": "active",
                "subject_type": "encounter",
                "version": "1.0",
                "questions": [],
                "actions": [],
                **extra,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["id"]

    def _listed_ids(self, facility_isnull):
        response = self.client.get(self.base_url, {"facility_isnull": facility_isnull})
        self.assertEqual(response.status_code, 200, response.content)
        return {item["id"] for item in response.json()["results"]}

    def test_facility_isnull_true_lists_questionnaires_without_a_facility(self):
        listed = self._listed_ids("true")
        self.assertIn(self.instance_questionnaire_id, listed)
        self.assertNotIn(self.facility_questionnaire_id, listed)

    def test_facility_isnull_false_lists_facility_questionnaires(self):
        listed = self._listed_ids("false")
        self.assertIn(self.facility_questionnaire_id, listed)
        self.assertNotIn(self.instance_questionnaire_id, listed)

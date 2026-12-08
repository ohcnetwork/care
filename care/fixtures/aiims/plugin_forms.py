"""Forms built from care_fe's plugin question groups (IO balance, pressure sore,
vision prescription, dental chart).

The seed creates them on a fresh load. On an instance that already has the AIIMS
demo, add them on their own; forms that already exist are skipped:

    python manage.py load_fixtures --path care/fixtures/aiims/plugin_forms.py

The plugins render these groups only when they are enabled in care_fe.
``plugin_groups.json`` is a snapshot of each plugin's ``registeredQuestionGroups``
(care_fe ``apps/*/src/manifest.tsx``); the snapshot's ``_source`` names the
care_fe commit. Re-export it when a plugin's schema changes, or the form shows
"needs schema update".
"""

import json
from pathlib import Path
from typing import NamedTuple
from uuid import NAMESPACE_URL, uuid5

from care.emr.models.organization import Organization
from care.emr.models.questionnaire import Questionnaire
from care.fixtures.context import care_fixture_context

LOCAL = "https://demo.care/aiims"  # same namespace as seed.py, for stable ids
GROUPS = json.loads((Path(__file__).parent / "plugin_groups.json").read_text())[
    "groups"
]

IO = "care_io_balance_fe.io_balance"
PRESSURE_SORE = "care_pressure_sore_fe.pressure_sore_chart"
VISION_DETAILS = "care_vision_prescription_fe.prescription_details"
VISION_LENS = "care_vision_prescription_fe.vision_prescription"
TOOTH_CHART = "care_dental_fe.tooth_chart"


class PluginForm(NamedTuple):
    slug: str
    title: str
    description: str
    groups: tuple  # plugin group types, one question each


PLUGIN_FORMS = (
    PluginForm(
        "aiims-io-chart",
        "Intake-Output Chart",
        "Fluid intake and output by source, for the ward and ICU fluid balance.",
        (IO,),
    ),
    PluginForm(
        "aiims-pressure-sore-chart",
        "Pressure Sore Chart",
        "Pressure injuries by body region with size, exudate and tissue type.",
        (PRESSURE_SORE,),
    ),
    PluginForm(
        "aiims-spectacle-prescription",
        "Spectacle Prescription",
        "Refraction prescription from the Ophthalmology OPD, one row per lens.",
        (VISION_DETAILS, VISION_LENS),
    ),
    PluginForm(
        "aiims-dental-chart",
        "Dental Chart",
        "Tooth-wise findings from the Centre for Dental Education & Research.",
        (TOOTH_CHART,),
    ),
)


def group_question(slug, group_type, link):
    """A plugin group as care_fe's studio saves it: children copy the plugin
    schema with link ids prefixed ``{group link_id}__``."""
    group = GROUPS[group_type]

    def child(q):
        q = dict(q)
        local = q["link_id"]
        q["link_id"] = f"{link}__{local}"
        q["id"] = str(uuid5(NAMESPACE_URL, f"{LOCAL}/forms/{slug}/{q['link_id']}"))
        q["questions"] = [child(c) for c in q.get("questions", [])]
        return q

    return {
        "id": str(uuid5(NAMESPACE_URL, f"{LOCAL}/forms/{slug}/{link}")),
        "link_id": link,
        "text": group["label"],
        "type": "group",
        "structured_type": group_type,
        "repeats": group["repeats"],
        "required": False,
        "questions": [child(q) for q in group["schema"]],
    }


def create(api, organizations):
    """Create the plugin forms that don't exist yet; return how many."""
    made = 0
    for form in PLUGIN_FORMS:
        if Questionnaire.objects.filter(slug=form.slug).exists():
            continue
        record = api.create_questionnaire(
            organizations,
            {
                "slug": form.slug,
                "title": form.title,
                "description": form.description,
                "status": "active",
                "subject_type": "encounter",
                "version": "1.0",
                "questions": [
                    group_question(form.slug, group_type, str(i))
                    for i, group_type in enumerate(form.groups, 1)
                ],
                "tags": [],
            },
        )
        # Create ignores `organizations`; staff only see forms linked to their
        # role organizations.
        api.post(
            f"/api/v1/questionnaire/{record.id}/set_organizations/",
            {"organizations": organizations},
        )
        made += 1
    return made


def load(api):
    from care.fixtures.aiims.seed import ROLE_NAMES  # seed imports this module

    organizations = [
        str(org.external_id)
        for org in Organization.objects.filter(org_type="role", name__in=ROLE_NAMES)
    ]
    made = create(api, organizations)
    print(f"{made} plugin forms created")  # noqa: T201


if __name__ == "__main__":
    with care_fixture_context() as base:
        load(base)

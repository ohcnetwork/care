"""Configure expiring tags, service team access, appointment actions and report templates."""

from datetime import timedelta

from care.emr.models.scheduling.booking import TokenBooking
from care.emr.models.tag_config import TagDeleteRequest
from care.emr.tagging.base import SingleFacilityTagManager
from care.fixtures.scripts.reports import load_report_templates
from care.security.models import RoleModel
from care.security.roles.role import STAFF_ROLE


def apply_timed_tag(resource, tag, expires):
    # Use the normal resource fields and deletion schedule, anchored to the event
    # date. A rerun preserves tags applied outside the fixture.
    manager = SingleFacilityTagManager()
    resource = manager.lock_resource(resource)
    ids = list(manager.get_resource_tag(resource))
    if tag.pk not in ids:
        ids.append(tag.pk)
    manager.set_instance_tag(resource, ids)
    manager.set_expiry_data(resource, tag, str(expires))
    resource.save(update_fields=["tags", "tags_data"])
    TagDeleteRequest.create_delete_request(tag.resource, resource.pk, tag, expires)


def seed_tags(base, site, facility, encounters):
    bookings = TokenBooking.objects.filter(
        token_slot__resource__facility=facility,
        token_slot__start_datetime__date=base.at.date(),
    ).order_by("token_slot__start_datetime", "external_id")[:8]
    for kind, label, instances in [
        ("encounter", "Handover this shift", encounters[:8]),
        ("token_booking", "Confirm follow-up", bookings),
    ]:
        tag = base.put(
            "emr.TagConfig",
            f"tag-expiry-{site}-{kind}",
            facility=facility,
            display=label,
            category="admin",
            status="active",
            resource=kind,
            description="Temporary coordination reminder for the current shift.",
            expiry_metadata={
                "autoset_expiry": True,
                "expiry_offset": {"hours": 24},
                "modification_allowed": True,
            },
        )
        for index, obj in enumerate(instances):
            apply_timed_tag(obj, tag, base.at + timedelta(hours=24 + index))


def load_configuration(base):
    role = RoleModel.objects.get(name=STAFF_ROLE.name)
    for site, facility in enumerate(base.facilities):
        encounters = [enc for enc in base.encounters if enc.facility_id == facility.pk]
        base.put(
            "emr.FacilityOrganizationUser",
            f"service-directory-{site}",
            organization=base.teams[site][2],
            user=base.staff[-1],
            role=role,
        )
        seed_tags(base, site, facility, encounters)
        load_report_templates(base, site, facility)
    # Only the family clinic shows this reminder. Bookings at other facilities,
    # including new ones, are unaffected.
    base.put(
        "emr.Action",
        "appointment-check-in-reminder",
        name="Confirm contact preference",
        description="Remind reception to verify the patient's preferred follow-up channel.",
        action_context="APPOINTMENT",
        performable=True,
        facility=base.facilities[2],
        actions=[
            {
                "condition": "True",
                "instructions": [
                    {
                        "slug": "show_message",
                        "context": "self",
                        "params": {
                            "message": "Confirm the preferred follow-up channel at check-in."
                        },
                    }
                ],
            }
        ],
    )

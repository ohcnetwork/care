"""Check the demo using the authenticated CARE HTTP API and local signed downloads."""

import argparse
import json
import os
import sys
from getpass import getpass
from http import HTTPStatus
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from care.fixtures.demo_3_1 import stable_id


def uid(model, key):
    return str(stable_id(model, key))


def local_request(url, *, headers=None, body=None, pdf=False):
    target = urlsplit(url)
    if target.scheme not in {"http", "https"} or target.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise ValueError("Use a local HTTP or HTTPS server and object store.")
    client = HTTPSConnection if target.scheme == "https" else HTTPConnection
    connection = client(target.hostname, target.port, timeout=30)
    path = target.path + ("?" + target.query if target.query else "")
    try:
        connection.request(
            "POST" if body is not None else "GET",
            path,
            body=body,
            headers=headers or {},
        )
        response = connection.getresponse()
        if response.status != HTTPStatus.OK:
            message = f"HTTP {response.status} {response.reason}"
            raise ValueError(message)
        if pdf:
            if response.read(5) != b"%PDF-":
                raise ValueError("Expected PDF bytes")
            return None
        return json.load(response)
    finally:
        connection.close()


def verify_result(value, expected):
    if expected is list:
        if not isinstance(value, list) or not value:
            raise ValueError("Expected a nonempty list")
    elif value != expected:
        message = f"Expected {expected!r}, received {value!r}"
        raise ValueError(message)


def api_checks():
    patient, encounter = (
        uid("emr.Patient", "patient-0"),
        uid("emr.Encounter", "encounter-0"),
    )
    fac, ref = uid("facility.Facility", "facility-0"), uid("emr.Referral", "referral-0")
    visit, site = f"patient/{patient}/", f"facility/{fac}/"
    return [
        ("Hero chart", visit, "name", "Maya Nair"),
        ("Hero encounter", f"encounter/{encounter}/", "status", "in_progress"),
        ("Primary hospital", site, "name", "Cedar Grove Community Hospital"),
        ("Referral", f"referral/{ref}/", "status", "in_progress"),
        ("Referral form history", f"referral/{ref}/", "questionnaire_responses", list),
        ("Attached clinical records", f"referral/{ref}/resources/", "results", list),
        ("Referral conversation", f"referral/{ref}/notes/", "results", list),
        ("Procedure history", visit + "procedure/", "results", list),
        (
            "Clinical issue and mitigation",
            visit + "detected_issue/" + uid("emr.DetectedIssue", "issue-0") + "/",
            "mitigation",
            list,
        ),
        ("Conditions with body site", visit + "diagnosis/", "results", list),
        ("Longitudinal observations", visit + "observation/", "results", list),
        ("Diagnostic reports", visit + "diagnostic_report/", "results", list),
        ("Immunization history", visit + "immunization/record/", "results", list),
        (
            "Immunization forecasts",
            visit + "immunization/recommendation/",
            "results",
            list,
        ),
        (
            "Questionnaire submissions",
            visit + "questionnaire_response/",
            "results",
            list,
        ),
        ("Medication orders", visit + "medication/request/", "results", list),
        ("Visit prescriptions", visit + "medication/prescription/", "results", list),
        (
            "Ward administration",
            "patient/"
            + uid("emr.Patient", "patient-9")
            + "/medication/administration/",
            "results",
            list,
        ),
        ("Accounts", site + "account/", "results", list),
        ("Invoices", site + "invoice/", "results", list),
        ("Payment reconciliations", site + "payment_reconciliation/", "results", list),
        (
            "Diagnostic location orders",
            site
            + "service_request/?location="
            + uid("emr.FacilityLocation", "location-0-2"),
            "results",
            list,
        ),
        (
            "Orders for Maya",
            site
            + f"service_request/?encounter={encounter}&show_all=true&patient={patient}",
            "results",
            list,
        ),
        ("Products", site + "product/", "results", list),
        ("Product knowledge", f"product_knowledge/?facility={fac}", "results", list),
        ("Published workspaces", f"workspace/?facility={fac}", "results", list),
        (
            "Immunization policies",
            f"immunization/policy/?facility={fac}",
            "results",
            list,
        ),
    ]


def document_checks():
    return [
        (
            "Download referral PDF",
            "files/" + uid("emr.FileUpload", "referral-pdf-0") + "/",
        ),
        (
            "Download generated report",
            "template_reports/"
            + uid("emr.ReportUpload", "stored-visit-handover-0-False")
            + "/",
        ),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:9000")
    parser.add_argument(
        "--without-files",
        action="store_true",
        help="Skip optional local PDF downloads.",
    )
    options = parser.parse_args()
    api = options.base.rstrip("/") + "/api/v1/"
    password = os.environ.get("CARE_DEMO_PASSWORD") or getpass(
        "Demo presenter password: "
    )
    errors = (OSError, HTTPException, KeyError, ValueError)
    try:
        login = local_request(
            api + "auth/login/",
            headers={"Content-Type": "application/json"},
            body=json.dumps(
                {"username": "care31_presenter", "password": password}
            ).encode(),
        )
        headers = {"Authorization": "Bearer " + login["access"]}
    except errors as exc:
        sys.stderr.write(f"Could not sign in to the local demo: {exc}\n")
        return 1

    checks = api_checks()
    if not options.without_files:
        checks.extend(
            (name, path, "read_signed_url", bytes) for name, path in document_checks()
        )
    failed = 0
    for name, path, field, expected in checks:
        try:
            value = local_request(api + path, headers=headers)[field]
            if expected is bytes:
                local_request(value, pdf=True)
            else:
                verify_result(value, expected)
        except errors as exc:
            sys.stderr.write(f"FAIL  {name}: {exc}\n")
            failed += 1
        else:
            sys.stdout.write(f"PASS  {name}\n")
    sys.stdout.write(
        f"{len(checks) - failed}/{len(checks)} authenticated checks passed.\n"
    )
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())

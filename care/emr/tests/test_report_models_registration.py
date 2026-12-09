import os
import subprocess
import sys

from django.test import SimpleTestCase


class ReportModelsRegistrationTest(SimpleTestCase):
    def test_template_is_registered_once_apps_are_loaded(self):
        code = (
            "import django; django.setup(); "
            "from django.apps import apps; "
            "apps.get_model('emr', 'Template'); "
            "apps.get_model('emr', 'ReportUpload')"
        )
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "ADDITIONAL_PLUGS": "[]"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)

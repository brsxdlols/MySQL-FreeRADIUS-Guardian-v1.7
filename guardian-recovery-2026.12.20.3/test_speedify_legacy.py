import json
import unittest
from pathlib import Path
from legacy_migration import REVIEWED_WRAPPERS

class SpeedifyLegacyTests(unittest.TestCase):
    def test_reviewed_source(self):
        data = json.loads(
            Path(__file__).with_name(
                "supported-source-hashes.json"
            ).read_text()
        )
        self.assertIn(
            "248ec31a51cd8a48f1e04d5a90fce091d3927d071b70dc92869f4e855b44efde",
            data["/usr/local/sbin/mkauth_mysql_radius_guardian.sh"]
        )

    def test_reviewed_cron_wrappers(self):
        for digest in (
            "343b485bcb0aefdfacfe14249a4084828792492fac2a561887c6d77b6b86cc9e",
            "4c0f5f1dc77eaa20b9d8eff0c011eefc36cd800ddc706120a6f3d0f6e050fd23",
        ):
            self.assertIn(digest, REVIEWED_WRAPPERS)

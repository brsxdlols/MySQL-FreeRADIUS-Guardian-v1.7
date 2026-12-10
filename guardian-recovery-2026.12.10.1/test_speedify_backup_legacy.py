import json
import hashlib
import unittest
from pathlib import Path
from legacy_migration import migrate_cron

COMMAND = (
    r'''echo "$(date '+\%F \%T') Backup Guardian imediato v1.3"'''
    " >> /var/log/mkauth_backup_guardian_cron.log;"
    " timeout 120 /usr/local/sbin/mkauth_backup_guardian.sh"
    " >> /var/log/mkauth_backup_guardian_cron.log 2>&1"
)

DELAYED = "sleep 30; " + COMMAND.replace(
    "imediato", "após 30 segundos"
)

class SpeedifyBackupLegacyTests(unittest.TestCase):

    def test_reviewed_source(self):
        data = json.loads(
            Path(__file__).with_name(
                "supported-source-hashes.json"
            ).read_text()
        )
        self.assertIn(
            "05be37e53f54c9b8667314a9d881b562191666cc6357fdf4e9750275faff3fa1",
            data["/usr/local/sbin/mkauth_backup_guardian.sh"]
        )

    def test_exact_cron_migration(self):
        original = (
            "* * * * * root " + COMMAND + "\n"
            "* * * * * root " + DELAYED + "\n"
        )
        migrated, count = migrate_cron(original)
        self.assertEqual(count, 2)
        self.assertEqual(
            migrated,
            "".join(
                "# GUARDIAN MIGRATED: " + line
                for line in original.splitlines(True)
            )
        )

    def test_modified_command_refused(self):
        modified = COMMAND + "; /bin/true"
        with self.assertRaises(RuntimeError):
            migrate_cron("* * * * * root " + modified + "\n")

    def test_unrelated_cron_preserved(self):
        original = "15 2 * * * root /opt/mk-auth/scripts/backup.php\n"
        self.assertEqual(migrate_cron(original), (original, 0))

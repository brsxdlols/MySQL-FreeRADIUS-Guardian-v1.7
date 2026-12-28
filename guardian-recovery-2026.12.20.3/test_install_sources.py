import hashlib
from pathlib import Path
import tempfile
import unittest
from install import review_sources
from install import backup_plan
from unittest.mock import patch

class BackupRoutingTests(unittest.TestCase):
    def test_native_backup_never_discovered_or_replaced(self):
        schedule='15 2 * * * root /opt/mk-auth/scripts/backup.php\n'
        with tempfile.TemporaryDirectory() as folder:
            result=backup_plan(Path(folder)/'absent',schedule)
        self.assertIsNone(result['supervised']);self.assertEqual(result['schedule'],schedule);self.assertEqual(result['status'],'preserved_not_managed')
    def test_existing_supervisor_and_paused_cron_are_preserved(self):
        schedule='# paused /usr/local/sbin/mkauth-backup-supervised\n'
        result=backup_plan(Path('/unused'),schedule)
        self.assertEqual(result['schedule'],schedule);self.assertIsNone(result['blueprint'])

class SourceReviewTests(unittest.TestCase):
    def test_first_install_accepts_all_guardians_absent(self):
        with tempfile.TemporaryDirectory() as folder:
            paths=[str(Path(folder)/str(i)) for i in range(3)]
            self.assertEqual(review_sources(paths,{p:[] for p in paths},'not-a-known-hash'),'first_install')
            self.assertFalse(any(Path(p).exists() for p in paths))
    def test_reviewed_partial_coordinator_shim_can_be_repaired(self):
        with tempfile.TemporaryDirectory() as folder:
            paths=[str(Path(folder)/str(i)) for i in range(3)];data=b'reviewed shim';Path(paths[0]).write_bytes(data)
            review_sources(paths,{p:[] for p in paths},hashlib.sha256(data).hexdigest())
            self.assertFalse(Path(paths[1]).exists())
    def test_partial_installation_is_rejected_without_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            paths=[str(Path(folder)/str(i)) for i in range(3)];Path(paths[0]).write_bytes(b'partial')
            with self.assertRaises(RuntimeError):review_sources(paths,{p:[] for p in paths},'unknown')
            self.assertEqual(Path(paths[0]).read_bytes(),b'partial')
    def test_unknown_existing_script_is_rejected_without_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            paths=[str(Path(folder)/str(i)) for i in range(3)]
            for p in paths:Path(p).write_bytes(b'custom-guardian')
            with self.assertRaises(RuntimeError):review_sources(paths,{p:[] for p in paths},'unknown')
            self.assertTrue(all(Path(p).read_bytes()==b'custom-guardian' for p in paths))
    def test_reviewed_existing_scripts_allow_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            paths=[str(Path(folder)/str(i)) for i in range(3)];data=b'reviewed-guardian'
            for p in paths:Path(p).write_bytes(data)
            review_sources(paths,{p:[hashlib.sha256(data).hexdigest()] for p in paths},'other-shim')

if __name__=='__main__':unittest.main()

class RecoveryDuringInstallTests(unittest.TestCase):
    def test_live_recovery_defers_install_without_changing_state(self):
        from install import ensure_no_active_recovery
        import json
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'state';data=json.dumps({'recovery':{'phase':'wait_database_stop'}});path.write_text(data)
            with self.assertRaises(BlockingIOError):ensure_no_active_recovery(path)
            self.assertEqual(path.read_text(),data)
    def test_done_state_does_not_prevent_idempotent_update(self):
        from install import ensure_no_active_recovery
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'state';path.write_text('{"recovery":{"phase":"done"}}');ensure_no_active_recovery(path)
    def test_infoseg_exact_reviewed_source_and_wrappers_are_present(self):
        import json
        from legacy_migration import REVIEWED_WRAPPERS
        hashes=json.loads(Path(__file__).with_name('supported-source-hashes.json').read_text())
        self.assertIn('eedd3cacc3935c54a51c390d24e2b50deb5f9f0521866201a6f767b44b0b9e53',hashes['/var/check_backup_freeradius.sh'])
        for command in ['timeout 120 /var/check_backup_freeradius.sh >> /var/log/check_backup_freeradius_cron.log 2>&1','sleep 30; timeout 120 /var/check_backup_freeradius.sh >> /var/log/check_backup_freeradius_cron.log 2>&1']:
            self.assertIn(hashlib.sha256(command.encode()).hexdigest(),REVIEWED_WRAPPERS)

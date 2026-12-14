import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from legacy_migration import migrate_cron
from legacy_quiesce import Quiesce

class LegacyQuiesceTests(unittest.TestCase):
    def scenario(self,root,active=lambda:False,timeout=1):
        cron=root/'cron';original=b'*/10 * * * * root /var/check_backup_freeradius.sh\n17 * * * * root /opt/unrelated-job\n'
        cron.write_bytes(original);cron.chmod(0o644)
        migrated,count=migrate_cron(original.decode())
        return cron,original,Quiesce({str(cron):(migrated.encode(),0o644)},count,root/'backup',active,timeout)
    def test_cron_stays_paused_through_drain_and_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            cron,original,q=self.scenario(Path(folder));q.pause();q.drain()
            self.assertIn(b'# GUARDIAN QUIESCED:',cron.read_bytes())
            self.assertIn(b'17 * * * * root /opt/unrelated-job',cron.read_bytes())
            self.assertEqual((q.backup/'0').read_bytes(),original)
            cron.write_bytes(q.planned[str(cron)][0]);q.committed=True;q.finish()
            self.assertIn(b'# GUARDIAN MIGRATED:',cron.read_bytes())
    def test_drain_timeout_restores_original_without_killing_processes(self):
        with tempfile.TemporaryDirectory() as folder:
            cron,original,q=self.scenario(Path(folder),active=lambda:True,timeout=0);q.pause()
            with self.assertRaises(BlockingIOError):q.drain()
            q.finish();self.assertEqual(cron.read_bytes(),original)
    def test_exception_or_failed_install_restores_original(self):
        with tempfile.TemporaryDirectory() as folder:
            cron,original,q=self.scenario(Path(folder));q.pause();q.drain();q.finish()
            self.assertEqual(cron.read_bytes(),original)
    def test_other_actor_change_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            cron,original,q=self.scenario(Path(folder));q.pause();cron.write_bytes(b'changed by administrator\n')
            with self.assertRaises(RuntimeError):q.verify()
            with self.assertRaises(RuntimeError):q.finish()
            self.assertEqual(cron.read_bytes(),b'changed by administrator\n')
    def test_no_reviewed_legacy_schedule_is_noop(self):
        with tempfile.TemporaryDirectory() as folder:
            q=Quiesce({},0,Path(folder)/'unused',lambda:False);q.pause();q.drain();q.finish()
            self.assertFalse(q.backup.exists())

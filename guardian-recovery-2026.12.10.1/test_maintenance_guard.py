import os,sys,fcntl,subprocess,tempfile,unittest
from pathlib import Path
from maintenance_guard import action_handle,maintenance_running

class SharedActionLockTests(unittest.TestCase):
    def test_two_guardians_cannot_act_together_and_never_delete_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'shared.lock'
            with action_handle(path) as a,action_handle(path) as b:
                fcntl.flock(a,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError):fcntl.flock(b,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertTrue(path.is_file())
    def test_daemon_child_does_not_keep_action_lock_after_parent_closes(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'shared.lock'
            with action_handle(path) as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertFalse(os.get_inheritable(lock.fileno()))
                child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)'],close_fds=True)
            try:
                with action_handle(path) as other:fcntl.flock(other,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertIsNone(child.poll())
            finally:child.terminate();child.wait(timeout=5)
    def test_symlink_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'target';target.write_text('');link=Path(folder)/'link';link.symlink_to(target)
            with self.assertRaises(OSError):action_handle(link)

class ExternalMaintenanceRecognitionTests(unittest.TestCase):
    def test_native_backup_or_upgrade_arguments_are_detected_without_execution(self):
        for script in ['/opt/mk-auth/scripts/backup.php','/opt/mk-auth/update/upgradebd.php']:
            with tempfile.TemporaryDirectory() as folder:
                root=Path(folder);proc=root/'123';proc.mkdir();(proc/'cmdline').write_bytes(b'php\0'+script.encode()+b'\0')
                self.assertTrue(maintenance_running(root))
    def test_logrotate_and_dump_executables_are_detected(self):
        for executable in ['/usr/sbin/logrotate','/usr/bin/mysqldump']:
            with tempfile.TemporaryDirectory() as folder:
                root=Path(folder);proc=root/'123';proc.mkdir();(proc/'cmdline').write_bytes(b'tool\0');(proc/'exe').symlink_to(executable)
                self.assertTrue(maintenance_running(root))
    def test_mentions_in_unrelated_arguments_are_not_treated_as_native_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);proc=root/'123';proc.mkdir();(proc/'cmdline').write_bytes(b'grep\0text mentioning /opt/mk-auth/scripts/backup.php\0');(proc/'exe').symlink_to('/usr/bin/grep')
            self.assertFalse(maintenance_running(root))

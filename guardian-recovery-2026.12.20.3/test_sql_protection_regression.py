import fcntl,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import guardian_safety as safety

class SqlProtectionRegressionTests(unittest.TestCase):
    def test_both_historical_comments_and_legitimate_alters_are_preserved(self):
        data=(b"-- DESATIVADO PATCH V1.6 20260831-221754: already protected - ALTER TABLE radacct COLLATE='latin1_swedish_ci';\n"
              b"-- GUARDIAN SAFETY 2026.10.20: redundant collation; ALTER TABLE radacct COLLATE='latin1_swedish_ci';\n"
              b'ALTER TABLE radacct ADD UNIQUE bf_acctuniqueid_unique(acctuniqueid);\n')
        self.assertEqual(safety.protect_content(data,{'radacct':'latin1_swedish_ci'}),(data,[]))
    def test_different_collation_is_never_patched(self):
        data=b"ALTER TABLE radacct COLLATE='latin1_swedish_ci';\n"
        self.assertEqual(safety.protect_content(data,{'radacct':'utf8_general_ci'}),(data,[]))
    def test_protector_runs_inside_existing_global_lease_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);target=root/'up_database.sql';target.write_bytes(b"ALTER TABLE radacct COLLATE='latin1_swedish_ci';\n");target.chmod(0o640)
            lockpath=root/'global.lock';backup=root/'backup'
            def mapped(value):
                return {'/opt/mk-auth/mysql/up_database.sql':target,
                        '/var/run/mkauth-guardian-global-recovery.lock':lockpath,
                        '/root/mkauth-guardian-safety-backups':backup}.get(str(value),Path(value))
            before=target.stat()
            with lockpath.open('a') as lease,patch.object(safety,'Path',side_effect=mapped),patch.object(safety,'mysql_read',return_value='radacct\tlatin1_swedish_ci\n'):
                fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=safety.protector(True,lock_handle=lease)
                self.assertEqual(result['status'],'protected')
                self.assertEqual(safety.protector(True,lock_handle=lease)['status'],'unchanged')
            after=target.stat();self.assertEqual((before.st_uid,before.st_gid,before.st_mode&511),(after.st_uid,after.st_gid,after.st_mode&511))
            self.assertEqual(len(list(backup.iterdir())),1)

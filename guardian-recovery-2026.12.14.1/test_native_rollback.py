import hashlib,json,os,tempfile,unittest
from pathlib import Path
from native_rollback import review,restore

class NativeRollbackTests(unittest.TestCase):
    def fixture(self,root):
        backup=root/'mkauth-native-coordination-fixture';backup.mkdir();target=root/'init';target.write_bytes(b'new');(backup/'1').write_bytes(b'old')
        records=[{'path':'/etc/init.d/mysql','exists':True,'mode':0o750,'uid':os.getuid(),'gid':os.getgid(),'installed_sha256':hashlib.sha256(b'new').hexdigest(),'original_sha256':hashlib.sha256(b'old').hexdigest()}]
        (backup/'manifest.json').write_text(json.dumps(records));return backup,target,records
    def test_dry_review_never_changes_and_explicit_restore_recovers_original(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);backup,target,_=self.fixture(root)
            plan=review(backup,parent=root,destinations={'/etc/init.d/mysql':target})
            self.assertEqual(target.read_bytes(),b'new');restore(plan);self.assertEqual(target.read_bytes(),b'old')
            self.assertEqual(target.stat().st_mode&511,0o750)
    def test_changed_target_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);backup,target,_=self.fixture(root);target.write_bytes(b'administrator change')
            with self.assertRaises(RuntimeError):review(backup,parent=root,destinations={'/etc/init.d/mysql':target})
    def test_unknown_path_or_corrupt_original_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);backup,target,records=self.fixture(root);(backup/'1').write_bytes(b'corrupt')
            with self.assertRaises(RuntimeError):review(backup,parent=root,destinations={'/etc/init.d/mysql':target})
            records[0]['path']='/etc/passwd';(backup/'manifest.json').write_text(json.dumps(records))
            with self.assertRaises(RuntimeError):review(backup,parent=root,destinations={})

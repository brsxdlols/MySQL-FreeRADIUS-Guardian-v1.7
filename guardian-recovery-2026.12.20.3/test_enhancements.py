import unittest,tempfile,json,contextlib,io
from pathlib import Path
from unittest.mock import patch,Mock
import enhancements as e
import install_frontend as f
class NativeTransactionTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.lib=self.root/'lib';self.lib.mkdir()
  self.init=self.root/'init';self.cron=self.root/'cron';self.native=self.root/'mysql.php';self.native.write_bytes(b'fixture')
  self.a=b"#!/bin/bash\ncase x in\n  'start')\n  sanity_checks;\n;;\nesac\n"
  self.b=b'## SISTEMA MK-AUTH\n\n# CONTROLE DO BD\n*/15 *\t* * *\troot\t/opt/mk-auth/scripts/mysql.php\n'
  self.init.write_bytes(self.a);self.cron.write_bytes(self.b)
  aa,bb=e.native_contents(self.a,self.b)
  self.patches=[patch.object(e,'LIB',self.lib),patch.object(e,'INIT',self.init),patch.object(e,'CRON',self.cron),patch.object(e,'NATIVE',self.native),patch.object(e,'INIT_OLD',e.digest(self.a)),patch.object(e,'INIT_NEW',e.digest(aa)),patch.object(e,'CRON_OLD',e.digest(self.b))]
  for p in self.patches:p.start()
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def backup(self):
  p=self.root/'backup';p.mkdir();return p
 def test_native_application_and_idempotence(self):
  plan=e.review_native();self.assertTrue(plan['changed']);e.apply_native(plan,self.backup());self.assertFalse(e.review_native()['changed'])
 def test_reviewed_november_helper_is_upgraded_with_backup_and_no_restart(self):
  aa,bb=e.native_contents(self.a,self.b);self.init.write_bytes(aa);self.cron.write_bytes(bb)
  helper=self.lib/'mariadb_coordination.py';legacy=(Path(__file__).parent/'legacy_coordination_fixture.py').read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
  self.assertEqual(e.digest(legacy),'29fa17dc2aaaf481e1a8eeac080d4dfbefd9b300431a08cda58d05b0e555e47c');helper.write_bytes(legacy);helper.chmod(0o600)
  plan=e.review_native();self.assertTrue(plan['changed']);self.assertEqual(list(plan['files']),[str(helper)])
  backup=self.backup()
  with patch.object(e.subprocess,'run') as run:e.apply_native(plan,backup);run.assert_not_called()
  self.assertEqual(helper.read_bytes(),(e.HERE/'mariadb_coordination.py').read_bytes());self.assertFalse(e.review_native()['changed'])
 def test_modified_november_helper_is_still_refused(self):
  aa,bb=e.native_contents(self.a,self.b);self.init.write_bytes(aa);self.cron.write_bytes(bb)
  helper=self.lib/'mariadb_coordination.py';helper.write_bytes((Path(__file__).parent/'legacy_coordination_fixture.py').read_bytes()+b'# changed\n');helper.chmod(0o600)
  with self.assertRaisesRegex(RuntimeError,'sha256='):e.review_native()
 def test_explicit_speedify_pause_and_spacing_are_preserved(self):
  self.cron.write_bytes(b'# heading\n# SPEEDIFY MAINTENANCE: */15 *  * * * root /opt/mk-auth/scripts/mysql.php\n')
  plan=e.review_native();cron=plan['files'][str(self.cron)][0]
  self.assertIn(b'# SPEEDIFY MAINTENANCE: */15 *  * * * root /usr/bin/python3 ',cron)
  self.assertFalse(any(line.strip() and not line.lstrip().startswith(b'#') for line in cron.splitlines()))
 def test_native_route_rejects_extra_jobs_duplicate_or_shell(self):
  for data in [self.b+b'0 1 * * * root /bin/true\n',self.b+self.b,self.b.replace(b'mysql.php',b'mysql.php; /bin/true')]:
   with self.assertRaises(RuntimeError):e.native_cron_route(data)
 def test_coordinated_formatting_variant_is_idempotent(self):
  aa,bb=e.native_contents(self.a,self.b);self.init.write_bytes(aa)
  self.cron.write_bytes(bb.replace(b'*/15 *\t* * *\troot\t',b'*/15 *  * * *   root    '))
  (self.lib/'mariadb_coordination.py').write_bytes((e.HERE/'mariadb_coordination.py').read_bytes())
  self.assertFalse(e.review_native()['changed'])
 def test_coordinated_init_with_native_cron_is_repaired_without_restarting(self):
  aa,bb=e.native_contents(self.a,self.b);self.init.write_bytes(aa)
  helper=self.lib/'mariadb_coordination.py';helper.write_bytes((e.HERE/'mariadb_coordination.py').read_bytes());helper.chmod(0o600)
  plan=e.review_native();self.assertEqual(set(plan['files']),{str(self.cron)})
  with patch.object(e.subprocess,'run') as run:e.apply_native(plan,self.backup());run.assert_not_called()
  self.assertEqual(self.init.read_bytes(),aa);self.assertEqual(self.cron.read_bytes(),bb);self.assertFalse(e.review_native()['changed'])
 def test_partial_route_still_refuses_unknown_helper(self):
  aa,bb=e.native_contents(self.a,self.b);self.init.write_bytes(aa)
  helper=self.lib/'mariadb_coordination.py';helper.write_bytes(b'unknown');helper.chmod(0o600)
  with self.assertRaisesRegex(RuntimeError,'helper differs'):e.review_native()
  self.assertEqual(self.cron.read_bytes(),self.b)
 def test_partial_route_revalidates_init_before_writing(self):
  aa,bb=e.native_contents(self.a,self.b);self.init.write_bytes(aa)
  helper=self.lib/'mariadb_coordination.py';helper.write_bytes((e.HERE/'mariadb_coordination.py').read_bytes());helper.chmod(0o600)
  plan=e.review_native();self.init.write_bytes(aa+b'# administrator change')
  with self.assertRaises(RuntimeError):e.apply_native(plan,self.backup())
  self.assertEqual(self.cron.read_bytes(),self.b)
 def test_native_rollback_does_not_overwrite_external_change(self):
  plan=e.review_native();real=e.replace;helper=self.lib/'mariadb_coordination.py'
  def write(path,data,mode):
   if path==str(self.init):
    helper.write_bytes(b'administrator change');raise OSError('synthetic failure')
   return real(path,data,mode)
  with patch.object(e,'replace',side_effect=write):
   with self.assertRaisesRegex(RuntimeError,'rollback requires review'):e.apply_native(plan,self.backup())
  self.assertEqual(helper.read_bytes(),b'administrator change');self.assertEqual(self.cron.read_bytes(),self.b)
 def test_unreviewed_init_refused(self):
  self.init.write_bytes(self.a+b'# modified');self.assertRaises(RuntimeError,e.review_native)
 def test_unreviewed_cron_refused(self):
  self.cron.write_bytes(self.b+b'other job');self.assertRaises(RuntimeError,e.review_native)
 def test_symlink_refused(self):
  self.init.unlink();self.init.symlink_to(self.native);self.assertRaises(RuntimeError,e.review_native)
 def test_changed_source_before_apply_refused(self):
  plan=e.review_native();self.init.write_bytes(b'changed');self.assertRaises(RuntimeError,e.apply_native,plan,self.backup());self.assertFalse((self.lib/'mariadb_coordination.py').exists())
 def test_partial_apply_rolls_back(self):
  plan=e.review_native();real=e.replace;failed=[False]
  def replace(path,data,mode):
   if path==str(self.cron) and not failed[0]:failed[0]=True;raise OSError('synthetic write failure')
   return real(path,data,mode)
  with patch.object(e,'replace',side_effect=replace):self.assertRaises(OSError,e.apply_native,plan,self.backup())
  self.assertEqual(self.init.read_bytes(),self.a);self.assertEqual(self.cron.read_bytes(),self.b);self.assertFalse((self.lib/'mariadb_coordination.py').exists())
 def test_existing_different_helper_refused(self):
  (self.lib/'mariadb_coordination.py').write_bytes(b'unknown');self.assertRaises(RuntimeError,e.review_native)
 def test_live_global_lock_prevents_changes(self):
  lockpath=str(self.root/'lock')
  with open(lockpath,'a') as lock:
   e.fcntl.flock(lock,e.fcntl.LOCK_EX|e.fcntl.LOCK_NB)
   with patch.object(e,'GLOBAL_LOCK',lockpath):self.assertRaises(BlockingIOError,e.apply,{'native':{'changed':True},'module':None})
  self.assertEqual(self.init.read_bytes(),self.a)
class EnhancementPolicyTests(unittest.TestCase):
 def test_already_patched_module_does_not_restart(self):
  with patch.object(e,'review_module',return_value={'changed':False}),patch.object(e.subprocess,'run') as run:
   self.assertFalse(e.apply({'native':None,'module':{'changed':True}}));run.assert_not_called()
 def test_unknown_module_refused(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'module';p.write_bytes(b'unknown')
   with patch.object(e,'MODULE',p):self.assertRaises(RuntimeError,e.review_module)
 def test_frontend_unknown_enhancement_refused_before_core(self):
  with patch.object(f,'mysql_read',return_value='PROVIDER'),patch.object(e,'review',side_effect=RuntimeError('Unreviewed binary')),patch.object(f.subprocess,'run') as run,contextlib.redirect_stdout(io.StringIO()):
   result=f.main(['--coordinate-native-mariadb','--upgrade-reviewed-sqlippool','--dry-run'])
  self.assertEqual(result,2);run.assert_not_called()
 def test_native_running_recovery_prevents_apply(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);state=root/'state';state.write_text(json.dumps({'recovery':{'phase':'wait_database_stop'}}))
   with patch.object(e,'GLOBAL_LOCK',str(root/'lock')),patch.object(e,'STATE',state),patch.object(e,'apply_native') as apply:
    self.assertRaises(RuntimeError,e.apply,{'native':{'changed':True},'module':None});apply.assert_not_called()

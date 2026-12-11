import contextlib,io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import install_journal as j
import install_frontend as f

class JournalTests(unittest.TestCase):
 def identity(self):return j.request_identity('PROVIDER','dev',['coordinate_native_mariadb'],'package')
 def finish(self,session):
  session.begin('core');session.finish('core',backup='/root/mkauth-example/rollback');session.begin('verification');session.finish('verification');session.commit()
 def test_complete_installation_and_history_are_preserved(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)
   with j.InstallationJournal(root,self.identity()) as session:self.finish(session)
   previous=j.read_record(root/'current.json');self.assertEqual(previous['status'],'complete')
   with j.InstallationJournal(root,self.identity()) as session:self.finish(session)
   self.assertEqual(j.read_record(root/'history'/(previous['id']+'.json')),previous)
   self.assertEqual((root/'current.json').stat().st_mode&511,0o600)
 def test_failure_after_core_remains_incomplete_and_hides_exception_text(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)
   with self.assertRaises(RuntimeError):
    with j.InstallationJournal(root,self.identity()) as session:
     session.begin('core');session.finish('core');session.begin('enhancements');raise RuntimeError('SECRET-MUST-NOT-BE-STORED')
   record=j.read_record(root/'current.json');self.assertEqual(record['status'],'incomplete');self.assertEqual(record['phases']['core']['status'],'complete');self.assertEqual(record['phases']['enhancements']['status'],'failed')
   self.assertNotIn('SECRET-MUST-NOT-BE-STORED',(root/'current.json').read_text())
   before=(root/'current.json').read_bytes()
   with self.assertRaises(RuntimeError):
    with j.InstallationJournal(root,self.identity()):pass
   self.assertEqual((root/'current.json').read_bytes(),before)
   with j.InstallationJournal(root,self.identity(),resume=True) as session:self.finish(session)
   self.assertEqual(j.read_record(root/'history'/(record['id']+'.json')),record)
 def test_resume_refuses_different_options_or_provider(self):
  with tempfile.TemporaryDirectory() as folder:
   with j.InstallationJournal(folder,self.identity()) as session:session.begin('core');session.fail('core',code=3)
   identity=dict(self.identity(),options=['other'])
   with self.assertRaises(RuntimeError):
    with j.InstallationJournal(folder,identity,resume=True):pass
 def test_interrupted_running_phase_is_not_blindly_retried(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)
   with j.InstallationJournal(root,self.identity()) as session:session.begin('core');session.fail('core')
   path=root/'current.json';record=j.read_record(path);record['phases']['core']['status']='running';path.write_text(json.dumps(record))
   with self.assertRaisesRegex(RuntimeError,'resultado confirmado'):
    with j.InstallationJournal(root,self.identity(),resume=True):pass
 def test_real_interrupted_child_keeps_durable_running_state_and_releases_lock(self):
  import subprocess,sys
  with tempfile.TemporaryDirectory() as folder:
   script="import os,sys,json;from install_journal import InstallationJournal;s=InstallationJournal(sys.argv[1],json.loads(sys.argv[2]));s.__enter__();s.begin('core');os._exit(7)"
   child=subprocess.run([sys.executable,'-c',script,folder,json.dumps(self.identity())],close_fds=True,timeout=5)
   self.assertEqual(child.returncode,7);record=j.read_record(Path(folder)/'current.json');self.assertEqual(record['phases']['core']['status'],'running')
   with self.assertRaisesRegex(RuntimeError,'resultado confirmado'):
    with j.InstallationJournal(folder,self.identity(),resume=True):pass
 def test_symlink_record_or_lock_are_refused_without_touching_target(self):
  for name in ('current.json','frontend.lock'):
   with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);target=root/'target';target.write_text('untouched');(root/name).symlink_to(target)
    with self.assertRaises((OSError,RuntimeError)):
     with j.InstallationJournal(root,self.identity()):pass
    self.assertEqual(target.read_text(),'untouched')
 def test_concurrent_frontends_are_refused_and_lock_is_not_deleted(self):
  with tempfile.TemporaryDirectory() as folder:
   with j.InstallationJournal(folder,self.identity()) as session:
    self.assertFalse(os.get_inheritable(session.lock.fileno()))
    with self.assertRaises(BlockingIOError):
     with j.InstallationJournal(folder,self.identity()):pass
    self.finish(session)
   self.assertTrue((Path(folder)/'frontend.lock').exists())
 def test_partial_cannot_be_committed(self):
  with tempfile.TemporaryDirectory() as folder:
   with j.InstallationJournal(folder,self.identity()) as session:
    session.begin('core');session.finish('core')
    with self.assertRaises(RuntimeError):session.commit()
 def test_status_works_without_mysql_or_subprocess(self):
  with tempfile.TemporaryDirectory() as folder,patch.object(f,'JOURNAL_ROOT',Path(folder)),patch.object(f,'mysql_read') as mysql,patch.object(f.subprocess,'run') as run,contextlib.redirect_stdout(io.StringIO()):
   self.assertEqual(f.main(['--show-install-state']),0);mysql.assert_not_called();run.assert_not_called()
 def test_world_writable_record_is_refused(self):
  with tempfile.TemporaryDirectory() as folder:
   with j.InstallationJournal(folder,self.identity()) as session:self.finish(session)
   path=Path(folder)/'current.json';path.chmod(0o666)
   with self.assertRaises(RuntimeError):j.read_record(path)

class FrontendJournalIntegrationTests(unittest.TestCase):
 def invoke(self,root,args=(),enhancement_failure=False,healthy=True):
  import subprocess
  result=subprocess.CompletedProcess([],0,json.dumps({'changed_paths':['/synthetic'],'mode':'apply'})+'\n'+json.dumps({'status':'installed','backup':'/root/mkauth-test/rollback'}),'')
  output=io.StringIO()
  with patch.object(f,'JOURNAL_ROOT',root),patch.object(f,'mysql_read',return_value='PROVIDER'),patch.object(f,'prepared_config',return_value=contextlib.nullcontext((None,'LABEL'))),patch.object(f.subprocess,'run',return_value=result) as run,patch.object(f,'check_health',return_value={'database':healthy,'radius':True,'cron':True}),patch.object(f,'deliver',return_value=True) as notify,patch('enhancements.review',return_value={'native':{'changed':True},'module':None}),patch('enhancements.apply',side_effect=RuntimeError('synthetic stage failure') if enhancement_failure else None,return_value=False),contextlib.redirect_stdout(output):
   code=f.main(['--non-interactive']+list(args))
  return code,output.getvalue(),run,notify
 def test_failed_complement_cannot_claim_success_and_explicit_resume_revalidates(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)
   code,text,_,notify=self.invoke(root,['--coordinate-native-mariadb'],enhancement_failure=True)
   self.assertEqual(code,2);self.assertNotIn('INSTALACAO CONCLUIDA',text);notify.assert_not_called()
   record=j.read_record(root/'current.json');self.assertEqual(record['phases']['core']['status'],'complete');self.assertEqual(record['phases']['enhancements']['status'],'failed');self.assertEqual(record['phases']['core']['rollback_backup'],'/root/mkauth-test/rollback')
   code,_,run,_=self.invoke(root,['--coordinate-native-mariadb']);self.assertEqual(code,2);run.assert_not_called()
   code,text,run,notify=self.invoke(root,['--coordinate-native-mariadb','--resume-install']);self.assertEqual(code,0);run.assert_called_once();notify.assert_called_once();self.assertEqual(j.read_record(root/'current.json')['status'],'complete')
 def test_failed_final_health_is_incomplete_even_when_files_were_applied(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);code,text,_,notify=self.invoke(root,healthy=False)
   self.assertEqual(code,2);self.assertNotIn('INSTALACAO CONCLUIDA',text);notify.assert_not_called();self.assertEqual(j.read_record(root/'current.json')['phases']['verification']['status'],'failed')
 def test_dry_run_never_creates_journal_or_install_lock(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);code,_,_,notify=self.invoke(root,['--dry-run'])
   self.assertEqual(code,0);self.assertEqual(list(root.iterdir()),[]);notify.assert_not_called()
 def test_pending_service_start_requires_manual_review_on_resume(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);identity=j.request_identity('PROVIDER','dev',[],'same')
   with j.InstallationJournal(root,identity) as session:session.begin('cgnat');session.fail('cgnat','StartPending')
   with self.assertRaisesRegex(RuntimeError,'resultado confirmado'):
    with j.InstallationJournal(root,identity,resume=True):pass

import unittest,tempfile,hashlib,subprocess,sys
from pathlib import Path
from unittest.mock import patch
import backup_timeout_install as b
import native_backup_timeout as n
class BackupTimeoutRoutingTests(unittest.TestCase):
 def digital_schedule(self,target):
  return '## SISTEMA MK-AUTH\n\n# FERRAMENTA DE BACKUP DO SISTEMA\n11 02\t* * *\troot\t'+target+'\n'+''.join(str(minute)+' 06\t* * *\troot\t/opt/mk-auth/scripts/backup_'+name+'.php\n' for minute,name in [(11,'usb'),(13,'ftp'),(15,'mail'),(17,'mega'),(19,'onedrive'),(21,'telegram')])
 def test_native_wrapper_and_telegram_transfer_are_idempotent_without_changing_cron(self):
  schedule=self.digital_schedule(b.WRAPPER)
  self.assertIsNone(b.custom_route(schedule));self.assertEqual(b.review(schedule,b.WRAPPER_BYTES),schedule)
 def test_automatic_planner_accepts_digital_layout_without_touching_transfer_jobs(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);cron=root/'cron';wrapper=root/'wrapper';schedule=self.digital_schedule(b.WRAPPER)
   cron.write_text(schedule);cron.chmod(0o644);wrapper.write_bytes(b.WRAPPER_BYTES);wrapper.chmod(0o700);(root/'native_backup_timeout.py').write_bytes(b'# synthetic module\n')
   def mapped(value):return cron if str(value)=='/etc/cron.d/backup' else wrapper if str(value)==b.WRAPPER else Path(value)
   with patch.object(b,'Path',side_effect=mapped):changes,status=b.automatic_plan(root)
   self.assertEqual(status,'native_timeout_600');self.assertEqual(changes[str(cron)][0],schedule.encode());self.assertEqual(cron.read_text(),schedule)
   self.assertFalse(any('backup_telegram.php' in path for path in changes))
 def test_native_generator_and_telegram_transfer_change_only_generator_token(self):
  schedule=self.digital_schedule(b.NATIVE)
  self.assertIsNone(b.custom_route(schedule));self.assertEqual(b.review(schedule),schedule.replace(b.NATIVE,b.WRAPPER))
 def test_custom_backup_with_telegram_transfer_is_preserved_as_custom(self):
  self.assertEqual(b.custom_route(self.digital_schedule('/opt/custom/run.sh')),'/opt/custom/run.sh')
 def test_telegram_transfer_with_extra_shell_command_is_not_accepted(self):
  schedule=self.digital_schedule(b.WRAPPER).replace('backup_telegram.php','backup_telegram.php; /opt/other/run.sh')
  self.assertRaises(RuntimeError,b.custom_route,schedule)
 def test_two_generators_are_still_refused_with_telegram_transfer(self):
  schedule=self.digital_schedule(b.WRAPPER)+'12 02 * * * root '+b.NATIVE+'\n'
  self.assertRaises(RuntimeError,b.review,schedule,b.WRAPPER_BYTES)
 def test_custom_route_is_detected_without_replacing_addon_integration(self):
  text='11 02 * * * root /opt/provider-backup/executar.sh\n11 06 * * * root /opt/mk-auth/scripts/backup_usb.php\n'
  self.assertEqual(b.custom_route(text),'/opt/provider-backup/executar.sh')
 def test_custom_planner_preserves_all_bytes_and_does_not_create_native_wrapper(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);cron=root/'cron';script=root/'script';script.write_bytes(b'custom script not executed');script.chmod(0o700)
   text='11 02 * * * root /opt/provider-backup/executar.sh\n';cron.write_text(text);cron.chmod(0o644)
   def mapped(value):return cron if str(value)=='/etc/cron.d/backup' else script if str(value)=='/opt/provider-backup/executar.sh' else Path(value)
   with patch.object(b,'Path',side_effect=mapped),patch.object(b,'plan') as native:
    changes,status=b.automatic_plan(root)
   native.assert_not_called();self.assertEqual(changes,{});self.assertEqual(status,'custom_preserved_no_timeout');self.assertEqual(cron.read_text(),text)
 def test_mixed_custom_native_routes_are_not_silently_accepted(self):
  self.assertRaises(RuntimeError,b.custom_route,'11 02 * * * root /opt/custom/run.sh\n12 02 * * * root '+b.NATIVE+'\n')
 def test_custom_shell_commands_are_not_accepted_as_simple_routes(self):
  self.assertIsNone(b.custom_route('11 02 * * * root /opt/custom/run.sh; other\n'))
 def test_custom_planner_refuses_writable_target(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);cron=root/'cron';script=root/'script';cron.write_text('11 02 * * * root /opt/custom/run.sh\n');cron.chmod(0o644);script.write_text('unchanged');script.chmod(0o777)
   def mapped(value):return cron if str(value)=='/etc/cron.d/backup' else script
   with patch.object(b,'Path',side_effect=mapped):self.assertRaises(RuntimeError,b.automatic_plan,root)
 def test_native_schedule_preserved_only_executable_wrapped(self):
  old='15 08 * * * root '+b.NATIVE+'\n';new=b.review(old)
  self.assertEqual(new,'15 08 * * * root '+b.WRAPPER+'\n')
 def test_paused_schedule_stays_paused(self):
  old='# DESATIVADO - 11 09 * * * root '+b.LEGACY+'\n';data=b'#!/bin/sh\nexec /usr/bin/python3 /usr/local/lib/mkauth-guardian-recovery/safe_backup_supervisor.py\n'
  self.assertEqual(b.review(old,data),'# DESATIVADO - 11 09 * * * root '+b.WRAPPER+'\n')
 def test_active_native_ignores_historical_paused_wrapper(self):
  history='# DESATIVADO - 11 09 * * * root '+b.LEGACY+'\n'
  active='11 08 * * * root '+b.NATIVE+'\n'
  self.assertEqual(b.review(history+active),history+'11 08 * * * root '+b.WRAPPER+'\n')
 def test_active_wrapper_does_not_rewrite_historical_native(self):
  history='# 11 09 * * * root '+b.NATIVE+'\n';active='11 08 * * * root '+b.WRAPPER+'\n'
  self.assertEqual(b.review(history+active,b.WRAPPER_BYTES),history+active)
 def test_multiple_paused_routes_without_active_require_review(self):
  text='# 11 09 * * * root '+b.NATIVE+'\n# 11 08 * * * root '+b.LEGACY+'\n'
  self.assertRaises(RuntimeError,b.review,text)
 def test_two_active_routes_even_with_history_still_refused(self):
  text='# old '+b.LEGACY+'\n11 08 * * * root '+b.NATIVE+'\n11 09 * * * root '+b.WRAPPER+'\n'
  self.assertRaises(RuntimeError,b.review,text,b.WRAPPER_BYTES)
 def test_planner_does_not_read_archived_wrapper(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);cron=root/'cron';cron.write_text('# old '+b.LEGACY+'\n11 08 * * * root '+b.NATIVE+'\n');(root/'native_backup_timeout.py').write_bytes(b'# synthetic module\n')
   def mapped(value):
    self.assertNotEqual(str(value),b.LEGACY,'Historical wrapper must not be inspected')
    return cron if str(value)=='/etc/cron.d/backup' else Path(value)
   with patch.object(b,'Path',side_effect=mapped):result=b.plan(root)
   self.assertIn('11 08 * * * root '+b.WRAPPER,result[str(cron)][0].decode())
 def test_existing_guard_idempotent(self):
  old='15 08 * * * root '+b.WRAPPER+'\n';self.assertEqual(b.review(old,b.WRAPPER_BYTES),old)
 def test_unknown_wrapper_refused(self):self.assertRaises(RuntimeError,b.review,'15 08 * * * root '+b.LEGACY+'\n',b'unknown')
 def test_combined_command_refused(self):self.assertRaises(RuntimeError,b.review,'15 08 * * * root '+b.NATIVE+'; touch /tmp/no\n')
 def test_multiple_routes_refused(self):self.assertRaises(RuntimeError,b.review,'15 08 * * * root '+b.NATIVE+'\n15 09 * * * root '+b.NATIVE+'\n')
 def test_default_is_exactly_10_minutes(self):self.assertEqual(n.DEFAULTS['max_seconds'],600)
 def test_policy_cannot_extend_past_10_minutes(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'policy';p.write_text('{"mode":"native_only","max_seconds":601}');p.chmod(0o600)
   with patch.object(n,'POLICY',p):self.assertRaises(RuntimeError,n.load_policy)
 def test_backup_ignoring_term_is_killed_within_own_group(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);policy=dict(n.DEFAULTS,max_seconds=1,log_bytes=1024,max_file_bytes=1024**2)
   result=n.watch([sys.executable,'-c','import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(30)'],p/'log',[p],policy,space_check=lambda *a:None)
   self.assertTrue(result['backup_group_sigkill']);self.assertEqual(result['aborted'],'deadline');self.assertEqual(result['returncode'],-9)
if __name__=='__main__':unittest.main()

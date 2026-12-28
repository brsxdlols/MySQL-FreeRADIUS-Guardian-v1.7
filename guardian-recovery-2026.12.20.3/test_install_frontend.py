import contextlib
import io
import json
import subprocess
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import install_frontend as frontend

class AutomaticInstallTests(unittest.TestCase):
    def invoke(self,args=(),code=0,changed=True,delivery=True,backup_supervision=None):
        records=[{'mode':'apply','changed_paths':['/synthetic/config'] if changed else [],'allow_sigkill_exact_mariadb':False}]
        if backup_supervision is not None:records[0]['backup_supervision']=backup_supervision
        if changed:records.append({'status':'installed','backup':'/synthetic/rollback'})
        completed=subprocess.CompletedProcess([],code,'\n'.join(json.dumps(r) for r in records),'')
        output=io.StringIO()
        with tempfile.TemporaryDirectory() as journal_folder,patch.object(frontend,'JOURNAL_ROOT',Path(journal_folder)),patch.object(frontend.sys.stdin,'isatty',return_value=False),patch('builtins.input',side_effect=AssertionError('Tests must never read terminal')),patch.object(frontend,'mysql_read',return_value='DB PROVIDER\n'),patch.object(frontend,'prepared_config',return_value=contextlib.nullcontext((None,'LOCAL VM'))),patch.object(frontend.subprocess,'run',return_value=completed) as runner,patch.object(frontend,'check_health',return_value={'database':True,'radius':True,'cron':True}),patch.object(frontend,'deliver',return_value=delivery) as notifier,contextlib.redirect_stdout(output):
            result=frontend.main(list(args))
        return result,output.getvalue(),runner,notifier
    def test_no_argument_installs_using_database_identity_preserving_local_label(self):
        code,text,run,notify=self.invoke()
        self.assertEqual(code,0);self.assertIn('MK-AUTH/VM: LOCAL VM',text)
        command=run.call_args[0][0];self.assertEqual(command[command.index('--expected-provider')+1],'DB PROVIDER')
        self.assertIn('--apply',command);self.assertIn('--enable-normal-recovery',command);self.assertNotIn('--allow-sigkill-exact-mariadb',command)
        notify.assert_called_once()
    def test_wrong_explicit_provider_never_applies_or_notifies(self):
        code,text,run,notify=self.invoke(['--expected-provider','WRONG'])
        self.assertEqual(code,2);run.assert_not_called();notify.assert_not_called()
    def test_failed_install_never_sends_success(self):
        code,text,run,notify=self.invoke(code=3)
        self.assertEqual(code,3);notify.assert_not_called();self.assertNotIn('Telegram: OK',text)
    def test_dry_run_never_applies_or_sends_telegram(self):
        code,text,run,notify=self.invoke(['--dry-run'])
        self.assertEqual(code,0);self.assertNotIn('--apply',run.call_args[0][0]);notify.assert_not_called()
    def test_telegram_failure_does_not_claim_delivery(self):
        code,text,run,notify=self.invoke(delivery=False)
        self.assertEqual(code,0);self.assertIn('Telegram: FALHOU',text);self.assertNotIn('Telegram: OK',text)
    def test_telegram_disabled_is_distinct_from_delivery(self):
        code,text,run,notify=self.invoke(delivery=None)
        self.assertEqual(code,0);self.assertIn('Telegram: desabilitado',text)
    def test_idempotent_run_reports_validated_instead_of_reinstalled(self):
        code,text,run,notify=self.invoke(changed=False)
        self.assertEqual(code,0);self.assertIn('JA ATUALIZADO',text);self.assertNotIn('Backup para rollback:',text)
    def test_pending_backup_is_explicit_and_does_not_claim_backup_protected(self):
        code,text,run,notify=self.invoke(backup_supervision=False)
        self.assertEqual(code,0);self.assertIn('cron nativo preservado',text);self.assertIn('PENDENTE',text)
        self.assertIs(notify.call_args[0][0]['backup_supervision'],False)

    def test_explicit_radius_ddl_and_both_services_flags_are_forwarded(self):
        flags=['--allow-sigkill-exact-radius','--cancel-redundant-radius-ddl','--restart-database-on-persistent-queue']
        code,text,run,notify=self.invoke(flags)
        self.assertEqual(code,0)
        for flag in flags:self.assertIn(flag,run.call_args[0][0])
    def test_new_permissions_are_not_silently_enabled(self):
        code,text,run,notify=self.invoke()
        for flag in ['--allow-sigkill-exact-radius','--cancel-redundant-radius-ddl','--restart-database-on-persistent-queue']:self.assertNotIn(flag,run.call_args[0][0])

if __name__=='__main__':unittest.main()

class MigrationRetryTests(unittest.TestCase):
    def run_with(self,results,dry=False,second=45):
        with patch.object(frontend.subprocess,'run',side_effect=results) as execute,patch.object(frontend.time,'localtime',return_value=type('Clock',(),{'tm_sec':second})()),patch.object(frontend.time,'sleep') as wait,contextlib.redirect_stdout(io.StringIO()):
            result=frontend.run_install(['synthetic'],dry_run=dry)
        return result,execute,wait
    def completed(self,code,text):return subprocess.CompletedProcess([],code,text,'')
    def test_busy_boundary_retries_after_released_subprocess(self):
        result,execute,wait=self.run_with([self.completed(3,'BUSY: cron boundary'),self.completed(0,'installed')])
        self.assertEqual(result.returncode,0);self.assertEqual(execute.call_count,2);wait.assert_called_once_with(27)
    def test_unknown_source_is_not_retried(self):
        result,execute,wait=self.run_with([self.completed(2,'Unreviewed source')]);self.assertEqual(execute.call_count,1);wait.assert_not_called()
    def test_dry_run_does_not_wait(self):
        result,execute,wait=self.run_with([self.completed(3,'BUSY: active recovery')],dry=True);self.assertEqual(execute.call_count,1);wait.assert_not_called()
    def test_busy_without_explicit_busy_message_is_not_retried(self):
        result,execute,wait=self.run_with([self.completed(3,'unrelated error')]);self.assertEqual(execute.call_count,1);wait.assert_not_called()
    def test_attempts_and_total_wait_are_bounded(self):
        result,execute,wait=self.run_with([self.completed(3,'BUSY: active recovery')]*3)
        self.assertEqual(result.returncode,3);self.assertEqual(execute.call_count,3);self.assertLessEqual(sum(x[0][0] for x in wait.call_args_list),90)

class QuiesceFrontendTests(unittest.TestCase):
    invoke=AutomaticInstallTests.invoke
    def test_explicit_quiesce_flag_is_forwarded_without_changing_default(self):
        code,text,runner,notifier=self.invoke(['--quiesce-reviewed-legacy'])
        self.assertEqual(code,0);self.assertIn('--quiesce-reviewed-legacy',runner.call_args[0][0])

class CgnatFrontendTests(unittest.TestCase):
    invoke=AutomaticInstallTests.invoke
    def test_explicit_cgnat_option_applies_only_after_core_success(self):
        with patch('cgnat_patch.review',return_value={'calls':1,'changed':True}),patch('cgnat_patch.apply',return_value=True) as apply:
            code,text,runner,notify=self.invoke(['--disable-run-cgnat'])
        self.assertEqual(code,0);apply.assert_called_once()
        self.assertTrue(notify.call_args[0][0]['radius_restarted'])
    def test_cgnat_dry_run_never_applies_patch_or_restarts(self):
        with patch('cgnat_patch.review',return_value={'calls':1,'changed':True}),patch('cgnat_patch.apply') as apply:
            code,text,runner,notify=self.invoke(['--disable-run-cgnat','--dry-run'])
        self.assertEqual(code,0);apply.assert_not_called();notify.assert_not_called()
    def test_failed_core_does_not_apply_cgnat(self):
        with patch('cgnat_patch.review',return_value={'calls':1,'changed':True}),patch('cgnat_patch.apply') as apply:
            code,text,runner,notify=self.invoke(['--disable-run-cgnat'],code=2)
        self.assertEqual(code,2);apply.assert_not_called()
    def test_unknown_cgnat_form_is_refused_before_core(self):
        with patch('cgnat_patch.review',side_effect=RuntimeError('Unsupported expression')):
            code,text,runner,notify=self.invoke(['--disable-run-cgnat'])
        self.assertEqual(code,2);runner.assert_not_called();notify.assert_not_called()

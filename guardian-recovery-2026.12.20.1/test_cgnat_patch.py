import contextlib,io,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import cgnat_patch as c

class CgnatContentTests(unittest.TestCase):
    def test_single_call_is_disabled_without_touching_accounting(self):
        before=b'accounting {\n sqlippool\n sql\n run_cgnat # obsolete\n attr_filter.accounting_response\n}\n'
        after,n=c.transform(before);self.assertEqual(n,1)
        self.assertIn(b'\n sql\n',after);self.assertIn(b'\n sqlippool\n',after)
        self.assertIn(b'\n attr_filter.accounting_response\n',after)
        self.assertEqual(c.transform(after),(after,0))
    def test_exclusive_known_accounting_if_is_commented(self):
        before=b'accounting {\n sql\n if ("%{tolower:%{Acct-Status-Type}}" == "start") {\n  run_cgnat\n }\n attr_filter.accounting_response\n}\n'
        after,n=c.transform(before);self.assertEqual(n,1)
        self.assertIn(b'# GUARDIAN:',after)
        self.assertFalse(any(c.code(line).strip().startswith('if') for line in after.decode().splitlines()))
        self.assertIn(b'\n sql\n',after);self.assertIn(b'\n attr_filter.accounting_response\n',after)
    def test_if_containing_other_actions_remains_active(self):
        before=b'if (&Acct-Status-Type == Start) {\n sql\n run_cgnat\n}\n'
        after,n=c.transform(before);self.assertTrue(after.startswith(b'if '));self.assertIn(b'\n sql\n',after)
        self.assertEqual(n,1)
    def test_comments_literals_and_other_module_names_are_unchanged(self):
        for data in [b'# run_cgnat\n',b'sql # run_cgnat\n',b'update request {\n Tmp-String-0 := "run_cgnat # label"\n}\n',b'run_cgnat_other\n']:
            self.assertEqual(c.transform(data),(data,0))
    def test_complex_expressions_are_refused_instead_of_removing_other_actions(self):
        for data in [b'if (run_cgnat) {\n sql\n}\n',b'update request {\n Tmp-String-0 := "%{run_cgnat:test}"\n}\n',b'if (1) { run_cgnat }\n']:
            with self.assertRaises(RuntimeError):c.transform(data)
    def test_unbalanced_candidate_is_refused(self):
        with self.assertRaises(RuntimeError):c.transform(b'accounting {\n run_cgnat\n')

class CgnatTransactionTests(unittest.TestCase):
    def fixture(self,root):
        base=root/'radius';(base/'sites-available').mkdir(parents=True);(base/'sites-enabled').mkdir()
        site=base/'sites-available'/'default';site.write_bytes(b'accounting {\n sql\n run_cgnat\n}\n');site.chmod(0o640)
        (base/'sites-enabled'/'default').symlink_to(site)
        (base/'mods-available').mkdir();definition=base/'mods-available'/'exec';definition.write_bytes(b'exec run_cgnat {\n program = "untouched"\n}\n')
        return base,site,definition
    def test_enabled_symlink_is_deduplicated_and_module_definition_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            base,site,definition=self.fixture(Path(folder));plan=c.review(base)
            self.assertEqual(plan['calls'],1);self.assertEqual(len(plan['files']),1)
            before=definition.read_bytes();validate=Mock();activate=Mock();rollback=Mock()
            c.transaction(plan,Path(folder)/'backup',validate,activate,rollback)
            activate.assert_called_once();rollback.assert_not_called();self.assertEqual(definition.read_bytes(),before)
            self.assertEqual(site.stat().st_mode&511,0o640);self.assertFalse(c.review(base)['changed'])
    def test_validation_failure_restores_original_without_restarting(self):
        with tempfile.TemporaryDirectory() as folder:
            base,site,_=self.fixture(Path(folder));before=site.read_bytes();activate=Mock();rollback=Mock()
            with self.assertRaises(RuntimeError):c.transaction(c.review(base),Path(folder)/'backup',Mock(side_effect=RuntimeError('invalid configuration')),activate,rollback)
            self.assertEqual(site.read_bytes(),before);activate.assert_not_called();rollback.assert_not_called()
            self.assertEqual((Path(folder)/'backup'/'0').read_bytes(),before)
    def test_failed_activation_restores_files_before_rollback_activation(self):
        with tempfile.TemporaryDirectory() as folder:
            base,site,_=self.fixture(Path(folder));before=site.read_bytes()
            def restored():self.assertEqual(site.read_bytes(),before)
            rollback=Mock(side_effect=restored)
            with self.assertRaises(RuntimeError):c.transaction(c.review(base),Path(folder)/'backup',Mock(),Mock(side_effect=RuntimeError('start failed')),rollback)
            rollback.assert_called_once();self.assertEqual(site.read_bytes(),before)
    def test_changed_site_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            base,site,_=self.fixture(Path(folder));plan=c.review(base);site.write_bytes(b'administrator change\n')
            with self.assertRaises(RuntimeError):c.transaction(plan,Path(folder)/'backup',Mock(),Mock(),Mock())
            self.assertEqual(site.read_bytes(),b'administrator change\n')
    def test_outside_site_symlink_and_writable_site_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);base,site,_=self.fixture(root);outside=root/'outside';outside.write_bytes(b'run_cgnat\n')
            link=base/'sites-enabled'/'outside';link.symlink_to(outside)
            with self.assertRaises(RuntimeError):c.review(base)
            link.unlink();site.chmod(0o666)
            with self.assertRaises(RuntimeError):c.review(base)
    def test_no_call_in_legacy_owned_site_is_noop(self):
        with tempfile.TemporaryDirectory() as folder:
            base,site,_=self.fixture(Path(folder));site.write_bytes(b'accounting {\n sql\n # run_cgnat\n}\n');site.chmod(0o666)
            self.assertFalse(c.review(base)['changed'])
    def test_active_call_in_writable_directory_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            base,site,_=self.fixture(Path(folder));site.parent.chmod(0o777)
            with self.assertRaisesRegex(RuntimeError,'Unsafe run_cgnat directory'):c.review(base)
    def test_oversized_site_without_call_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            base,site,_=self.fixture(Path(folder));site.write_bytes(b'#'*1048577)
            with self.assertRaisesRegex(RuntimeError,'size limit'):c.review(base)
    def test_already_disabled_does_not_lock_or_restart(self):
        with patch.object(c,'action_handle') as lease,patch.object(c,'RadiusActivator') as radius,contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(c.apply({'changed':False,'files':{},'calls':0}))
        lease.assert_not_called();radius.assert_not_called()

class FakeRadius:
    def __init__(self):self.radius={'pid':123,'start':'old'};self.events=[]
    def database_ready(self):return True
    def identity(self,kind):return self.radius
    def same_process(self,record):return self.radius==record
    def stop_radius(self,record,incident):self.events.append('TERM');self.radius=None
    def start(self,kind):self.events.append('start_'+kind);self.radius={'pid':124,'start':'new'}
    def radius_ready(self):return bool(self.radius)
    def command_running(self,record):return False
    def reap(self):pass

class CgnatActivationTests(unittest.TestCase):
    def activator(self):
        with patch.object(c,'radius_service',return_value='freeradius'),patch('guardian_controller.Production',return_value=FakeRadius()):return c.RadiusActivator()
    def test_only_radius_term_and_single_start_are_used(self):
        actor=self.activator();actor.activate();self.assertEqual(actor.backend.events,['TERM','start_radius'])
    def test_term_timeout_does_not_kill_or_start_duplicate(self):
        actor=self.activator()
        with patch.object(actor.backend,'stop_radius'),patch.object(c.time,'monotonic',side_effect=[0,91]):
            with self.assertRaises(RuntimeError):actor.activate()
        actor.rollback();self.assertEqual(actor.backend.events,[])
    def test_pending_start_never_triggers_overlapping_rollback_start(self):
        actor=self.activator();actor.touched=True;actor.pending=True
        with self.assertRaises(c.StartPending):actor.rollback()
        self.assertEqual(actor.backend.events,[])

class RadiusServicePreflightTests(unittest.TestCase):
    def test_missing_service_is_refused_before_activation(self):
        with patch.object(c,'Path') as path:
            path.return_value.__truediv__.return_value.is_file.return_value=False
            with self.assertRaises(RuntimeError):c.radius_service()
    def test_named_radiusd_service_is_used_by_production_start(self):
        from guardian_controller import Production
        backend=Production();backend.radius_service='radiusd'
        with patch('guardian_controller.subprocess.check_output',return_value=b''),patch.object(backend,'spawn',return_value=None) as spawn:
            backend.start('radius')
        spawn.assert_called_once_with(['service','radiusd','start'])


class CgnatOwnershipTests(unittest.TestCase):
    def metadata(self,uid=1234,gid=1234,mode=0o640,size=8543):
        from types import SimpleNamespace
        return SimpleNamespace(st_uid=uid,st_gid=gid,st_mode=0o100000|mode,st_size=size)
    def accounts(self):
        from types import SimpleNamespace
        return patch.object(c.pwd,'getpwnam',return_value=SimpleNamespace(pw_uid=1234,pw_gid=1234)),patch.object(c.grp,'getgrnam',return_value=SimpleNamespace(gr_gid=1234))
    def test_known_freerad_owner_600_and_640_are_accepted(self):
        user,group=self.accounts()
        with user,group:
            for mode in (0o600,0o640):c.check_site_metadata(self.metadata(mode=mode),'/test/default')
    def test_unknown_owner_wrong_group_and_unsafe_modes_are_refused(self):
        user,group=self.accounts()
        with user,group:
            for info in [self.metadata(uid=1235),self.metadata(gid=1235),self.metadata(mode=0o660),self.metadata(mode=0o644),self.metadata(mode=0o777),self.metadata(size=1048577)]:
                with self.assertRaisesRegex(RuntimeError,'/test/default'):c.check_site_metadata(info,'/test/default')
    def test_missing_account_is_refused(self):
        with patch.object(c.pwd,'getpwnam',side_effect=KeyError('freerad')):
            with self.assertRaises(RuntimeError):c.check_site_metadata(self.metadata(),'/test/default')
    def test_real_freerad_metadata_is_preserved_by_transaction(self):
        import os
        user,group=self.accounts()
        with tempfile.TemporaryDirectory() as folder,user,group:
            root=Path(folder);base=root/'radius';(base/'sites-available').mkdir(parents=True)
            site=base/'sites-available'/'default';site.write_bytes(b'accounting {\n sql\n run_cgnat\n}\n');site.chmod(0o640);os.chown(str(site),1234,1234)
            c.transaction(c.review(base),root/'backup',Mock(),Mock(),Mock())
            self.assertEqual((site.stat().st_uid,site.stat().st_gid,site.stat().st_mode&511),(1234,1234,0o640))
            self.assertFalse(c.review(base)['changed'])

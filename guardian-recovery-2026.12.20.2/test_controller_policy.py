import unittest,tempfile,json,sys,os
from pathlib import Path
from unittest.mock import patch
import guardian_controller as c
class Backend:
    def __init__(self):self.radius={'pid':21,'start':'x'};self.db=True;self.db_present=True;self.events=[]
    def database_ready(self):return self.db
    def radius_ready(self):return bool(self.radius)
    def identity(self,k):return self.radius if k=='radius' else ({'pid':10,'start':'db'} if self.db_present else None)
    def same_process(self,r):return r==self.radius and r is not None
    def command_running(self,r):return False
    def reap(self):pass
    def start(self,k):self.events.append('start_'+k);self.radius={'pid':22,'start':'new'}
    def signal_radius(self,r,k,i):self.events.append('radius_'+k);self.radius=None
class ControllerTests(unittest.TestCase):
    def test_sql_lock_defers_radius_recovery_even_when_select_one_responds(self):
        _,s,b=self.invoke({'history':[],'bad_queue':3},{},queue=10,locks='1')
        self.assertNotIn('recovery',s);self.assertEqual(b.events,[])
    def test_persistent_queue_after_recovery_does_not_start_a_restart_loop(self):
        _,s,b=self.invoke({'history':[],'bad_queue':3,'radius_queue_probe':{'completed_at':1,'quiet_samples':0}},{},queue=10)
        self.assertNotIn('recovery',s);self.assertIn('radius_retry_block',s);self.assertEqual(b.events,[])
    def test_completed_recovery_arms_queue_probe_and_next_bad_queue_does_not_restart(self):
        b=Backend();b.radius=None
        record={'phase':'manual','error_code':'radius_exit_timeout','old_radius':{'pid':20,'start':'old'},'database':False,'events':[],'started':1,'reason':'persistent_queue_or_lock'}
        _,s,b=self.invoke({'history':[],'recovery':record},{},b,queue=0)
        self.assertIn('radius_queue_probe',s);self.assertEqual(b.events,['start_radius'])
        s['bad_queue']=3;s.pop('last_sample',None)
        _,s,b=self.invoke(s,{},b,queue=20)
        self.assertIn('radius_retry_block',s);self.assertEqual(b.events,['start_radius']);self.assertEqual(s['recovery']['phase'],'done')
    def test_explicit_local_authorization_sets_radius_only_escalation(self):
        _,s,_=self.invoke({'history':[],'bad_queue':3},{'automatic_radius_sigkill':True,'allow_sigkill_exact_radius':True})
        self.assertTrue(s['recovery']['allow_radius_sigkill']);self.assertFalse(s['recovery']['allow_sigkill']);self.assertFalse(s['recovery']['database'])
    def test_authorized_stuck_radius_resumes_and_starts_once_without_database_actions(self):
        b=Backend();record={'phase':'manual','error_code':'radius_exit_timeout','old_radius':dict(b.radius),'database':False,'events':[],'started':1,'reason':'persistent_queue_or_lock'}
        _,s,b=self.invoke({'history':[],'recovery':record},{'automatic_radius_sigkill':True,'allow_sigkill_exact_radius':True},b,queue=0)
        self.assertEqual(s['recovery']['phase'],'done');self.assertEqual(b.events,['radius_KILL','start_radius']);self.assertFalse(s['recovery']['allow_sigkill'])
    def test_revocation_blocks_a_pending_exact_kill(self):
        b=Backend();record={'phase':'radius_KILL','old_radius':dict(b.radius),'database':False,'events':[],'started':1,'reason':'persistent_queue_or_lock','allow_radius_sigkill':True}
        _,s,b=self.invoke({'history':[],'recovery':record},{'automatic_radius_sigkill':False,'allow_sigkill_exact_radius':True},b,queue=0)
        self.assertEqual(s['recovery']['phase'],'manual');self.assertEqual(b.events,[])
    def invoke(self,state,config,backend=None,queue=10,locks='0',full=0,maintenance=False,shared_busy=False,operation=False):
        b=backend or Backend()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);cfg=root/'config.json';cfg.write_text(json.dumps(dict({'enabled':True},**config)));(root/'state.json').write_text(json.dumps(state))
            def sampled(saved):
                saved['queue_full_errors']=full;return queue
            original_flock=c.fcntl.flock
            def flock(handle,flags):
                if shared_busy and (root/'action.lock').exists() and os.fstat(handle.fileno()).st_ino==(root/'action.lock').stat().st_ino:raise BlockingIOError('maintenance fixture')
                return original_flock(handle,flags)
            def query(sql):return ('1' if maintenance else '0') if sql==c.MAINTENANCE_QUERY else locks
            with patch.object(c,'maintenance_running',return_value=operation),patch.object(c.fcntl,'flock',side_effect=flock),patch.object(c,'GLOBAL_LOCK',str(root/'global.lock')),patch.object(c,'ACTION_LOCK',str(root/'action.lock')),patch.object(c,'ROOT',root),patch.object(c,'CONFIG',cfg),patch.object(c,'Production',return_value=b),patch.object(c,'protector',return_value={}),patch.object(c,'queue_sample',side_effect=sampled),patch.object(c,'capture_queue',return_value='/private/synthetic'),patch.object(c,'mysql_read',side_effect=query),patch.object(c,'notify'),patch.object(c,'log'),patch.object(c.time,'sleep'),patch.object(sys,'argv',['guardian_controller.py']):
                result=c.main()
            saved=json.loads((root/'state.json').read_text())
        return result,saved,b
    def test_old_queue_flag_never_selects_healthy_database(self):
        _,s,_=self.invoke({'bad_queue':3,'history':[]},{'restart_database_on_persistent_queue':True})
        self.assertFalse(s['recovery']['database'])
    def test_legacy_policy_does_not_silently_select_database(self):
        _,s,_=self.invoke({'bad_queue':3,'history':[]},{})
        self.assertFalse(s['recovery']['database'])
    def test_one_sample_does_not_restart_services(self):
        _,s,b=self.invoke({'history':[]},{'restart_database_on_persistent_queue':True})
        self.assertNotIn('recovery',s);self.assertEqual(b.events,[])
    def test_one_full_queue_sample_does_not_recover(self):
        _,state,b=self.invoke({'history':[]},{'restart_database_on_persistent_queue':True},queue=0,full=1)
        self.assertEqual(state['bad_queue_full'],1);self.assertNotIn('recovery',state);self.assertEqual(b.events,[])
    def test_two_full_samples_recover_radius_without_stopping_healthy_database(self):
        _,state,b=self.invoke({'history':[],'bad_queue_full':1},{'restart_database_on_persistent_queue':True},queue=0,full=1)
        self.assertFalse(state['recovery']['database']);self.assertEqual(state['recovery']['reason'],'queue_capacity_exhausted')
        self.assertEqual(state['recovery']['initial_health']['queue_full_errors'],1)
    def test_full_queue_without_database_permission_selects_only_radius(self):
        _,state,b=self.invoke({'history':[],'bad_queue_full':1},{},queue=0,full=1)
        self.assertFalse(state['recovery']['database'])
    def test_fresh_clear_sample_resets_full_counter(self):
        _,state,b=self.invoke({'history':[],'bad_queue_full':1},{'restart_database_on_persistent_queue':True},queue=0,full=0)
        self.assertEqual(state['bad_queue_full'],0);self.assertNotIn('recovery',state)
    def test_full_queue_still_obeys_cooldown(self):
        import time
        _,state,b=self.invoke({'history':[],'bad_queue_full':1,'last_recovery':time.time()},{'restart_database_on_persistent_queue':True},queue=0,full=1)
        self.assertNotIn('recovery',state);self.assertEqual(b.events,[])
    def test_disabled_monitor_never_recovers_full_queue(self):
        _,state,b=self.invoke({'history':[],'bad_queue_full':1},{'enabled':False,'restart_database_on_persistent_queue':True},queue=0,full=1)
        self.assertNotIn('recovery',state);self.assertEqual(b.events,[])
    def test_missing_database_without_full_queue_database_permission_waits_for_db_confirmation(self):
        b=Backend();b.db=False
        _,state,b=self.invoke({'history':[],'bad_queue_full':1,'bad_database':1},{},b,queue=0,full=1)
        self.assertNotIn('recovery',state)
    def test_full_queue_and_confirmed_missing_db_recover_database(self):
        b=Backend();b.db=False;b.db_present=False
        _,state,b=self.invoke({'history':[],'bad_queue_full':1,'bad_database':2},{},b,queue=0,full=1)
        self.assertTrue(state['recovery']['database'])
    def test_late_exit_resumes_and_starts_once(self):
        b=Backend();b.radius=None
        record={'phase':'manual','error':'Radius did not exit after TERM; no SIGKILL permitted','old_radius':{'pid':20,'start':'old'},'database':False,'events':[],'started':1,'reason':'persistent_queue_or_lock'}
        _,s,b=self.invoke({'history':[],'recovery':record},{},b)
        self.assertEqual(s['recovery']['phase'],'done');self.assertEqual(b.events,['start_radius'])
    def test_unrelated_manual_failure_refreshes_health_without_restart(self):
        b=Backend();b.radius=None;b.db=False
        record={'phase':'manual','error':'Database failed to become available','events':[],'started':1,'reason':'database_unavailable'}
        _,s,b=self.invoke({'history':[],'recovery':record},{},b,queue=0)
        self.assertFalse(s['last_health']['database']);self.assertFalse(s['last_health']['radius']);self.assertEqual(b.events,[])
if __name__=='__main__':unittest.main()


class RealProductionDescriptorTests(unittest.TestCase):
    def test_production_kill_rechecks_current_local_authorization(self):
        for permitted in (False,True):
            with tempfile.TemporaryDirectory() as folder:
                cfg=Path(folder)/'config.json';cfg.write_text(json.dumps({'enabled':True,'allow_sigkill_exact_radius':True,'automatic_radius_sigkill':permitted}))
                with patch.object(c,'CONFIG',cfg),patch.object(c.Production,'radius_action_safe',return_value=True),patch.object(c,'send_exact_radius',return_value={}) as signal,patch.object(c,'log'),patch.object(c,'notify'):
                    if permitted:c.Production().signal_radius({'pid':21,'start':'x'},'KILL',{'started':1})
                    else:
                        with self.assertRaises(RuntimeError):c.Production().signal_radius({'pid':21,'start':'x'},'KILL',{'started':1})
                    self.assertEqual(signal.call_count,1 if permitted else 0)
    def test_real_command_running_descriptor_is_callable(self):
        backend=c.Production()
        self.assertTrue(callable(backend.command_running))
        self.assertFalse(backend.command_running(None))
        self.assertFalse(backend.command_running({'pid':2147483647,'start':'missing'}))
    def test_wait_database_stop_advances_with_real_command_checker(self):
        from recovery_core import begin,step
        backend=c.Production()
        state=begin('synthetic',True,now=1)
        state.update(phase='wait_database_stop',phase_at=1,old_database=None,command={'pid':2147483647,'start':'missing'})
        with patch.object(backend,'identity',return_value=None):step(state,backend,now=2)
        self.assertEqual(state['phase'],'start_database')

class QueueSamplingTests(unittest.TestCase):
    def test_old_full_queue_log_is_skipped_but_new_warning_is_counted(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'radius.log';line=b'Error: Something is blocking the server.  There are 65536 packets in the queue, waiting to be processed.  Ignoring the new request.\n';path.write_bytes(line)
            state={}
            with patch.object(c,'Path',return_value=path):
                self.assertEqual(c.queue_sample(state),0);self.assertEqual(state['queue_full_errors'],0)
                with path.open('ab') as stream:stream.write(line)
                self.assertEqual(c.queue_sample(state),0);self.assertEqual(state['queue_full_errors'],1)
                self.assertEqual(c.queue_sample(state),0);self.assertEqual(state['queue_full_errors'],0)

class InfosegRotationRegressionTests(unittest.TestCase):
    warning=b'Error: Something is blocking the server. There are 65536 packets in the queue, waiting to be processed. Ignoring the new request.\n'
    def test_copytruncate_same_inode_then_new_errors_are_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'radius.log';path.write_bytes(b'old log '*100);state={};inode=path.stat().st_ino
            with patch.object(c,'Path',return_value=path):
                c.queue_sample(state)
                with path.open('wb') as stream:stream.write(self.warning)
                self.assertEqual(path.stat().st_ino,inode)
                c.queue_sample(state);self.assertEqual(state['queue_full_errors'],1)
                self.assertEqual(state['radius_offset'],path.stat().st_size)
    def test_same_inode_truncated_and_regrown_beyond_old_offset(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'radius.log';path.write_bytes(b'old log '*100);state={}
            with patch.object(c,'Path',return_value=path):
                c.queue_sample(state)
                with path.open('wb') as stream:stream.write(self.warning+b'new log '*200)
                c.queue_sample(state);self.assertEqual(state['queue_full_errors'],1)
    def test_large_log_window_is_bounded_and_does_not_replay_old_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'radius.log';path.write_bytes(self.warning+b'normal\n'*400000)
            state={'radius_offset':0,'radius_inode':path.stat().st_ino}
            with patch.object(c,'Path',return_value=path):
                c.queue_sample(state);self.assertEqual(state['queue_full_errors'],0)
                self.assertEqual(state['radius_offset'],path.stat().st_size)
    def test_three_transient_bad_samples_capture_evidence_without_recovery(self):
        runner=ControllerTests()
        for n in [0,1,2]:
            _,saved,backend=runner.invoke({'history':[],'bad_queue':n},{'restart_database_on_persistent_queue':True},queue=85-n*16)
            self.assertNotIn('recovery',saved);self.assertEqual(backend.events,[])
            self.assertEqual(saved['last_queue_evidence_path'],'/private/synthetic')

class MaintenancePolicyIntegrationTests(unittest.TestCase):
    def test_metadata_lock_or_heavy_alter_preserves_both_services(self):
        _,state,b=ControllerTests().invoke({'history':[],'bad_queue':3},{'restart_database_on_persistent_queue':True},locks='3',maintenance=True)
        self.assertNotIn('recovery',state);self.assertEqual(b.events,[])
    def test_busy_action_lock_keeps_health_sampling_without_service_actions(self):
        _,state,b=ControllerTests().invoke({'history':[],'bad_queue':10},{'restart_database_on_persistent_queue':True},shared_busy=True)
        self.assertTrue(state['last_health']['maintenance']);self.assertEqual(state['bad_queue'],0)
        self.assertEqual(b.events,[]);self.assertNotIn('recovery',state)
    def test_live_unresponsive_database_is_never_shut_down_or_radius_stopped(self):
        b=Backend();b.db=False
        _,state,b=ControllerTests().invoke({'history':[],'bad_queue':10,'bad_database':10},{'restart_database_on_persistent_queue':True},backend=b)
        self.assertNotIn('recovery',state);self.assertEqual(b.events,[])
    def test_configured_180_second_cooldown_is_honored(self):
        import time
        _,state,_=ControllerTests().invoke({'history':[],'bad_queue':3,'last_recovery':time.time()-200},{'cooldown_seconds':180})
        self.assertIn('recovery',state);self.assertFalse(state['recovery']['database'])
    def test_legacy_sigkill_flags_cannot_enable_automatic_kill(self):
        _,state,_=ControllerTests().invoke({'history':[],'bad_queue':3},{'allow_sigkill_exact_radius':True,'allow_sigkill_exact_mariadb':True})
        self.assertFalse(state['recovery']['allow_sigkill']);self.assertFalse(state['recovery']['allow_radius_sigkill'])

class ProductionStartSafetyTests(unittest.TestCase):
    def test_radius_signal_is_deferred_when_database_does_not_respond(self):
        with patch.object(c.Production,'database_ready',return_value=False),patch.object(c,'send_exact_radius') as signal:
            with self.assertRaises(c.RadiusActionDeferred):c.Production().stop_radius({'pid':21,'start':'x'},{'started':1})
        signal.assert_not_called()
    def test_radius_signal_is_deferred_for_sql_lock_even_with_responsive_database(self):
        with patch.object(c.Production,'database_ready',return_value=True),patch.object(c,'maintenance_running',return_value=False),patch.object(c,'mysql_read',return_value='1'),patch.object(c,'send_exact_radius') as signal:
            with self.assertRaises(c.RadiusActionDeferred):c.Production().stop_radius({'pid':21,'start':'x'},{'started':1})
        signal.assert_not_called()
    def test_healthy_database_start_is_refused(self):
        backend=c.Production()
        with patch.object(backend,'database_ready',return_value=True),patch.object(backend,'spawn') as spawn:
            with self.assertRaises(RuntimeError):backend.start('database')
            spawn.assert_not_called()
    def test_existing_database_process_without_response_is_not_started_again(self):
        backend=c.Production()
        with patch.object(backend,'database_ready',return_value=False),patch.object(backend,'identity',return_value={'pid':10,'start':'x'}),patch.object(backend,'spawn') as spawn:
            with self.assertRaises(RuntimeError):backend.start('database')
            spawn.assert_not_called()
    def test_occupied_database_socket_prevents_duplicate_start(self):
        backend=c.Production()
        with patch.object(backend,'database_ready',return_value=False),patch.object(backend,'identity',return_value=None),patch.object(c.subprocess,'check_output',return_value=b'tcp LISTEN 0 128 127.0.0.1:3306 0.0.0.0:*\n'),patch.object(backend,'spawn') as spawn:
            with self.assertRaises(RuntimeError):backend.start('database')
            spawn.assert_not_called()

class ExternalMaintenanceTests(unittest.TestCase):
    def test_rotation_or_dump_defers_new_radius_recovery(self):
        _,state,b=ControllerTests().invoke({'history':[],'bad_queue':3},{},operation=True)
        self.assertNotIn('recovery',state);self.assertEqual(b.events,[])

class RefusedActionTests(unittest.TestCase):
    def test_start_exception_stops_recovery_and_requires_review(self):
        b=Backend();b.db=False;b.db_present=False
        record={'phase':'start_database','phase_at':1,'started':1,'reason':'database_unavailable','database':True,'events':[]}
        with patch.object(b,'start',side_effect=RuntimeError('Occupied service socket')) as start:
            _,saved,_=ControllerTests().invoke({'history':[],'recovery':record},{},backend=b,queue=0)
        self.assertEqual(saved['recovery']['phase'],'manual');self.assertEqual(start.call_count,1)
        self.assertEqual(saved['recovery']['error_code'],'action_refused')

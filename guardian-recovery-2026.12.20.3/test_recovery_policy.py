import unittest
from recovery_policy import decide,radius_escalation_allowed,radius_queue_retry_blocked

class RadiusQueueLoopTests(unittest.TestCase):
    def test_failed_queue_recovery_is_blocked_until_four_quiet_samples(self):
        s={'bad_queue':4,'radius_queue_probe':{'completed_at':1,'quiet_samples':0},'radius_retry_block':{'at':1}}
        self.assertTrue(radius_queue_retry_blocked(s,True,True,20,0,False))
        for i in range(3):
            self.assertFalse(radius_queue_retry_blocked(s,True,True,0,0,False));self.assertIn('radius_queue_probe',s)
        self.assertFalse(radius_queue_retry_blocked(s,True,True,0,0,False));self.assertNotIn('radius_queue_probe',s);self.assertNotIn('radius_retry_block',s)
    def test_database_problem_or_new_queue_interrupts_quiet_confirmation(self):
        for db,queue,blocked in [(False,0,False),(True,1,False),(True,0,True)]:
            s={'bad_queue':4,'radius_queue_probe':{'quiet_samples':3}}
            radius_queue_retry_blocked(s,db,True,queue,0,blocked)
            self.assertEqual(s['radius_queue_probe']['quiet_samples'],0)
    def test_missing_radius_is_not_blocked_by_queue_probe(self):
        self.assertFalse(radius_queue_retry_blocked({'bad_queue':4,'radius_queue_probe':{'quiet_samples':0}},True,False,20,0,False))

class RadiusAuthorizationTests(unittest.TestCase):
    def test_only_explicit_enabled_booleans_authorize_radius_escalation(self):
        good={'enabled':True,'automatic_radius_sigkill':True,'allow_sigkill_exact_radius':True}
        self.assertTrue(radius_escalation_allowed(good))
        for key in good:
            for value in (False,None,'true',1):
                changed=dict(good);changed[key]=value
                self.assertFalse(radius_escalation_allowed(changed))
        self.assertFalse(radius_escalation_allowed({'enabled':True,'allow_sigkill_exact_radius':True}))

class DatabaseSafetyPolicyTests(unittest.TestCase):
    def test_healthy_database_with_exhausted_queue_is_never_restarted(self):
        result=decide(True,True,True,bad_queue=100,bad_queue_full=100)
        self.assertFalse(result['database']);self.assertTrue(result['radius'])
    def test_live_unresponsive_database_is_alerted_without_service_actions(self):
        result=decide(False,True,False,bad_database=100,bad_queue=100,requested='database')
        self.assertFalse(result['database']);self.assertFalse(result['radius'])
        self.assertTrue(result['unresponsive_live_database'])
    def test_absent_database_requires_confirmation(self):
        self.assertFalse(decide(False,False,False,bad_database=2)['database'])
        self.assertTrue(decide(False,False,False,bad_database=3)['database'])
    def test_healthy_database_during_backup_or_legitimate_alter_is_not_restarted(self):
        for requested in [None,'database']:
            self.assertFalse(decide(True,True,True,bad_database=20,bad_queue=20,requested=requested)['database'])
    def test_transient_rotation_queue_recovers_spontaneously(self):
        for consecutive in [1,2,3,0]:
            result=decide(True,True,True,bad_queue=consecutive)
            self.assertFalse(result['database']);self.assertFalse(result['radius'])
    def test_down_radius_with_healthy_database_is_independent(self):
        self.assertTrue(decide(True,True,False,bad_radius=3)['radius'])

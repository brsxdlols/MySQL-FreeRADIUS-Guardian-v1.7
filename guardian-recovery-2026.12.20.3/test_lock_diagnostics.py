import fcntl,os,subprocess,sys,tempfile,unittest
from pathlib import Path
import lock_diagnostics as d

class LockDiagnosticsTests(unittest.TestCase):
 def test_kernel_rows_include_waiters_without_calling_them_owners(self):
  rows=d.lock_rows('1: FLOCK ADVISORY WRITE 321 00:1a:56 0 EOF\n1: -> FLOCK ADVISORY WRITE 322 00:1a:56 0 EOF\n')
  self.assertFalse(rows[0]['waiting']);self.assertTrue(rows[1]['waiting']);self.assertEqual(rows[0]['inode'],56)
 def test_absent_and_symlink_are_explicit(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);link=root/'link';link.symlink_to(root/'missing')
   result=d.diagnose([root/'missing',link])
   self.assertEqual([r['status'] for r in result['locks']],['absent','not_regular'])
 def test_real_lock_holder_and_open_descriptor_are_distinguished(self):
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'lock'
   with path.open('a') as held,path.open('a') as opener:
    fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
    result=d.diagnose([path]);record=result['locks'][0]
    self.assertEqual(record['lock_state'],'held');self.assertTrue(any(r['pid']==os.getpid() for r in record['kernel_locks']))
    self.assertTrue(any(r['pid']==os.getpid() and r['fd']==held.fileno() for r in record['open_descriptors']))
    self.assertTrue(any(r['pid']==os.getpid() and r['fd']==opener.fileno() for r in record['open_descriptors']))
   self.assertEqual(d.diagnose([path])['locks'][0]['lock_state'],'not_observed_held');self.assertTrue(path.exists())
 def test_real_child_does_not_inherit_lock_under_safe_launch(self):
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'lock'
   with path.open('a') as held:
    fcntl.flock(held,fcntl.LOCK_EX);os.set_inheritable(held.fileno(),False)
    code='import os,sys; p="/proc/self/fd/"+sys.argv[1]; print(os.path.exists(p))'
    child=subprocess.run([sys.executable,'-c',code,str(held.fileno())],close_fds=True,stdout=subprocess.PIPE,universal_newlines=True,check=True)
    self.assertEqual(child.stdout.strip(),'False')
 def test_deliberate_pass_fds_is_detected_without_killing_child(self):
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'lock'
   with path.open('a') as held:
    fcntl.flock(held,fcntl.LOCK_EX)
    child=subprocess.Popen([sys.executable,'-c','import sys; print("ready",flush=True);sys.stdin.readline()'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,universal_newlines=True,pass_fds=(held.fileno(),),close_fds=True)
    try:
     self.assertEqual(child.stdout.readline().strip(),'ready')
     result=d.diagnose([path]);self.assertTrue(any(r['pid']==child.pid for r in result['locks'][0]['open_descriptors']))
    finally:
     child.communicate('\n',timeout=5)
 def test_read_limit_is_refused(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'large';p.write_text('12345')
   with self.assertRaises(ValueError):d.limited(p,4)
 def test_incomplete_scan_never_claims_complete(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'lock';p.touch();result=d.diagnose([p],max_processes=0)
   self.assertFalse(result['complete']);self.assertIn('process_scan_limited',result['issues'])

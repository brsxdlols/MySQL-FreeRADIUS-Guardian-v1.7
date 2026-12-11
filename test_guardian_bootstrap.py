import contextlib,io,json,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch,Mock
import guardian_bootstrap as g

class BootstrapTests(unittest.TestCase):
 def manifest(self,payload=b'#!/bin/bash\nexit 0\n'):
  return {'schema':1,'channel':'candidate','status':'candidate','version':'2026.12.10.1','commit':'a'*40,'file':'instalador-guardian-recovery-2026.12.10.1.sh','sha256':hashlib.sha256(payload).hexdigest()}
 def test_default_is_approved_and_options_are_forwarded(self):
  self.assertEqual(g.arguments(['--dry-run']),('approved',['--dry-run']))
  self.assertEqual(g.arguments(['--channel','candidate','--dry-run']),('candidate',['--dry-run']))
 def test_duplicate_or_unknown_channels_are_refused(self):
  for args in [['--channel','unknown'],['--channel'],['--channel=candidate','--channel=approved']]:
   with self.assertRaises(g.DistributionError):g.arguments(args)
 def test_manifest_rejects_cross_channel_and_unapproved_payload(self):
  data=json.dumps(self.manifest()).encode()
  with self.assertRaises(g.DistributionError):g.validate_manifest(data,'approved')
  bad=self.manifest();bad['status']='approved'
  with self.assertRaises(g.DistributionError):g.validate_manifest(json.dumps(bad).encode(),'candidate')
 def test_manifest_rejects_path_traversal_extra_url_and_bad_hash(self):
  for field,value in [('file','../../bad.sh'),('commit','main'),('sha256','z'*64),('url','https://other.invalid/code')]:
   data=self.manifest();data[field]=value
   with self.assertRaises(g.DistributionError):g.validate_manifest(json.dumps(data).encode(),'candidate')
 def test_unavailable_approved_never_downloads_or_executes_installer(self):
  with tempfile.TemporaryDirectory() as folder:
   def download(url,target,limit):target.write_text(json.dumps({'schema':1,'channel':'approved','status':'unavailable'}))
   with patch.object(g,'DOWNLOAD_ROOT',Path(folder)),patch.object(g,'download',side_effect=download) as fetch,patch.object(g.subprocess,'call') as call,contextlib.redirect_stderr(io.StringIO()):
    self.assertEqual(g.main([]),2);self.assertEqual(fetch.call_count,1);call.assert_not_called()
 def execute(self,bad=False):
  payload=b'#!/bin/bash\nexit 0\n';metadata=self.manifest(payload)
  with tempfile.TemporaryDirectory() as folder:
   def download(url,target,limit):target.write_bytes(json.dumps(metadata).encode() if url.endswith('.json') else payload+(b'changed' if bad else b''))
   with patch.object(g,'DOWNLOAD_ROOT',Path(folder)),patch.object(g,'download',side_effect=download) as fetch,patch.object(g.subprocess,'run',return_value=Mock(returncode=0)) as check,patch.object(g.subprocess,'call',return_value=17) as call,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
    code=g.main(['--channel','candidate','--dry-run'])
   return code,fetch,check,call
 def test_matching_payload_uses_immutable_url_and_forwards_exit_code(self):
  code,fetch,check,call=self.execute();self.assertEqual(code,17)
  self.assertIn('/'+'a'*40+'/',fetch.call_args_list[1][0][0]);self.assertEqual(call.call_args[0][0][-1],'--dry-run');self.assertTrue(call.call_args[1]['close_fds'])
 def test_bad_checksum_never_syntax_checks_or_executes(self):
  code,fetch,check,call=self.execute(bad=True);self.assertEqual(code,2);check.assert_not_called();call.assert_not_called()
 def test_malformed_manifest_and_size_limit_refuse(self):
  for data in [b'bad',b'[]',b'x'*8193]:
   with self.assertRaises((g.DistributionError,ValueError)):g.validate_manifest(data,'candidate')
 def test_download_failure_never_executes(self):
  with tempfile.TemporaryDirectory() as folder,patch.object(g,'DOWNLOAD_ROOT',Path(folder)),patch.object(g,'download',side_effect=g.DistributionError('network failure')),patch.object(g.subprocess,'call') as call,contextlib.redirect_stderr(io.StringIO()):
   self.assertEqual(g.main(['--channel','candidate']),2);call.assert_not_called()
 def test_bad_syntax_never_executes(self):
  payload=b'#!/bin/bash\nexit 0\n';metadata=self.manifest(payload)
  with tempfile.TemporaryDirectory() as folder:
   def download(url,target,limit):target.write_bytes(json.dumps(metadata).encode() if url.endswith('.json') else payload)
   with patch.object(g,'DOWNLOAD_ROOT',Path(folder)),patch.object(g,'download',side_effect=download),patch.object(g.subprocess,'run',return_value=Mock(returncode=2)),patch.object(g.subprocess,'call') as call,contextlib.redirect_stderr(io.StringIO()):
    self.assertEqual(g.main(['--channel','candidate']),2);call.assert_not_called()

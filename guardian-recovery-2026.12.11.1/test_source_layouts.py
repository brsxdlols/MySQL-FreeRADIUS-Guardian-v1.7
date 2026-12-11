import os,tempfile,unittest,hashlib
from pathlib import Path
import source_layouts as s

class SourceLayoutTests(unittest.TestCase):
 def source(self):return b'#!/bin/bash\nset -u\nlog(){ printf "%s\\n" "$*"; }\nif check; then\n    run "$VALUE"\nfi\n'
 def registry(self):return {'schema':1,'paths':{'/reviewed/helper':[{'id':'helper-v1','canonical_sha256':hashlib.sha256(s.canonical_shell(self.source())).hexdigest()}]}}
 def test_indent_blank_comment_crlf_variants_match_without_exec(self):
  changed=self.source().replace(b'set -u',b' # header\n\n  set -u # comment').replace(b'    run',b'\t run').replace(b'\n',b'\r\n')
  self.assertEqual(s.recognize('/reviewed/helper',changed,self.registry()),'helper-v1')
 def test_destination_is_part_of_recognition(self):
  self.assertIsNone(s.recognize('/another/helper',self.source(),self.registry()))
 def test_commands_literals_redirections_and_interpreter_changes_are_refused(self):
  for changed in [self.source()+b'/bin/true\n',self.source().replace(b'run "$VALUE"',b'run "$OTHER"'),self.source().replace(b'run "$VALUE"',b'run "$VALUE" >/tmp/x'),self.source().replace(b'/bin/bash',b'/bin/sh')]:
   self.assertIsNone(s.recognize('/reviewed/helper',changed,self.registry()))
 def test_hash_inside_literal_or_word_is_not_a_comment(self):
  for line in [b'echo "# not comment"\n',b'echo value#suffix\n',b"echo '# text'\n"]:
   self.assertIn(line,s.canonical_shell(b'#!/bin/bash\n'+line))
 def test_multiline_quotes_heredoc_or_command_substitution_are_not_guessed(self):
  for data in [b'#!/bin/bash\necho "text\n#literal\n"\n',b'#!/bin/bash\ncat <<EOF\n#data\nEOF\n',b'#!/bin/bash\nx=$(\n echo text\n)\n',b'#!/bin/bash\necho `id`\n']:
   self.assertIsNone(s.canonical_shell(data))
 def test_continuation_layout_is_not_stripped(self):
  data=b'#!/bin/bash\necho value \\\n    other\n'
  self.assertIn(b'echo value \\\n    other\n',s.canonical_shell(data))
 def test_escaped_trailing_space_is_preserved(self):
  self.assertIn(b'echo value\\ \n',s.canonical_shell(b'#!/bin/bash\necho value\\ \n'))
 def test_unknown_input_is_never_executed(self):
  with tempfile.TemporaryDirectory() as folder:
   sentinel=Path(folder)/'must-not-exist';data=self.source()+('touch '+str(sentinel)+'\n').encode()
   self.assertIsNone(s.recognize('/reviewed/helper',data,self.registry()));self.assertFalse(sentinel.exists())
 def test_unsafe_permissions_symlink_and_large_file_are_refused(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);p=root/'helper';p.write_bytes(self.source());p.chmod(0o666)
   with self.assertRaises(RuntimeError):s.read_source(p)
   p.chmod(0o600);link=root/'link';link.symlink_to(p)
   with self.assertRaises(OSError):s.read_source(link)
   p.write_bytes(b'x'*131073)
   with self.assertRaises(RuntimeError):s.read_source(p)
 def test_source_snapshot_refuses_concurrent_change_without_overwriting(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'helper';p.write_bytes(self.source());p.chmod(0o600);expected=hashlib.sha256(p.read_bytes()).hexdigest();p.write_bytes(b'custom administrator content')
   with self.assertRaises(RuntimeError):s.assert_source_unchanged(p,expected)
   self.assertEqual(p.read_bytes(),b'custom administrator content')
 def test_os_path_protocol_is_used_without_reading_an_unrelated_host_path(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'helper';p.write_bytes(self.source());p.chmod(0o600)
   class View:
    def __str__(self):return '/this-must-not-be-opened'
    def __fspath__(self):return str(p)
   self.assertEqual(s.read_source(View()),self.source())
 def test_source_review_uses_profile_and_collects_exact_snapshot(self):
  from unittest.mock import patch
  import install
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'helper';p.write_bytes(self.source()+b'# local note\n');p.chmod(0o700);snapshots={}
   def recognize(path,data):return s.recognize('/reviewed/helper',data,self.registry())
   with patch.object(install,'recognize',side_effect=recognize):install.review_sources([str(p)],{str(p):[]},'other',snapshots=snapshots)
   self.assertEqual(snapshots[str(p)],hashlib.sha256(p.read_bytes()).hexdigest());s.assert_source_unchanged(p,snapshots[str(p)])

class OpaqueModelTests(unittest.TestCase):
 def fixture(self):
  return b'#!/bin/bash\nx="first\n# literal data\nlast"\necho "$x"\n'
 def registry(self):
  return {'schema':1,'paths':{'/helper':[{'id':'opaque-v1','line_model':s.build_line_model(self.fixture(),[(2,4)])}]}}
 def test_outside_formatting_is_accepted_but_quoted_data_is_exact(self):
  changed=self.fixture().replace(b'echo "$x"',b'# local note\n  echo "$x" # note')
  self.assertEqual(s.recognize('/helper',changed,self.registry()),'opaque-v1')
  for changed in [self.fixture().replace(b'# literal data',b'# modified data'),self.fixture().replace(b'# literal data',b'# new line\n# literal data'),self.fixture()+b'touch /tmp/not-allowed\n']:
   self.assertIsNone(s.recognize('/helper',changed,self.registry()))
 def test_unicode_whitespace_or_line_separator_is_not_shell_whitespace(self):
  for changed in [self.fixture().replace(b'echo',b'\xc2\xa0#hidden\necho'),self.fixture().replace(b'\necho',b'\xe2\x80\xa8echo')]:
   self.assertIsNone(s.recognize('/helper',changed,self.registry()))
 def test_package_identity_changes_when_review_registry_changes(self):
  from install_journal import package_identity
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);p=root/'reviewed-source-layouts.json';p.write_text('{}');before=package_identity(root);p.write_text('{"schema":1}')
   self.assertNotEqual(package_identity(root),before)

class LoggingWrapperTests(unittest.TestCase):
 def command(self):
  return r'''echo "$(date '+\%F \%T') CRON watchdog iniciado" >> /var/log/health.log; timeout 120 /usr/local/sbin/check_mariadb_freeradius_health.sh >> /var/log/health.log 2>&1; echo "$(date '+\%F \%T') CRON watchdog finalizado rc=$?" >> /var/log/health.log'''
 def test_reviewed_logging_timeout_wrapper_and_spacing_are_recognized(self):
  from legacy_migration import migrate_cron
  for command in [self.command(),self.command().replace('; timeout',';  timeout'), 'sleep 30; '+self.command()]:
   migrated,count=migrate_cron('* * * * * root '+command+'\n');self.assertEqual(count,1);self.assertTrue(migrated.startswith('# GUARDIAN MIGRATED: '))
 def test_extra_command_substitution_redirection_or_script_is_refused(self):
  from legacy_migration import migrate_cron,reviewed_logging_wrapper,MENTION
  for command in [self.command()+'; /bin/true',self.command().replace('watchdog iniciado','$(id) watchdog iniciado'),self.command().replace('/usr/local/sbin/check_mariadb_freeradius_health.sh','/bin/true'),self.command().replace('timeout 120','timeout 120 /bin/bash -c'),self.command().replace('/var/log/health.log','/tmp/health.log')]:
   self.assertFalse(reviewed_logging_wrapper(command))
   if MENTION.search(command):
    with self.assertRaises(RuntimeError):migrate_cron('* * * * * root '+command+'\n')
   else:self.assertEqual(migrate_cron('* * * * * root '+command+'\n')[1],0)
 def test_unquoted_newline_is_not_accepted_as_whitespace(self):
  from legacy_migration import reviewed_logging_wrapper
  self.assertFalse(reviewed_logging_wrapper(self.command().replace('timeout 120','timeout\n120')))

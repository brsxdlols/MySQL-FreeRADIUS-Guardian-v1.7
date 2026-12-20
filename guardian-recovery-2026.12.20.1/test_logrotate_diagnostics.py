import tempfile,unittest
from pathlib import Path
from logrotate_diagnostics import diagnose

class RotationDiagnosticTests(unittest.TestCase):
    def test_duplicate_and_backup_configs_are_reported_without_modification(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);configs=root/'rules';configs.mkdir()
            data='/var/log/example.log {\n rotate 100\n copytruncate\n}\n'
            (configs/'example').write_text(data);(configs/'example.bak-20260809').write_text(data)
            before={p.name:p.read_bytes() for p in configs.iterdir()}
            report=diagnose(configs,root/'missing',logs=(),periodic=())
            kinds={f['kind'] for f in report['findings']}
            self.assertIn('duplicate_log_definition',kinds);self.assertIn('backup_in_config_directory',kinds)
            self.assertEqual(before,{p.name:p.read_bytes() for p in configs.iterdir()})
    def test_partial_state_and_large_log_are_warnings_without_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'rules').mkdir();log=root/'radius.log'
            with log.open('wb') as stream:stream.truncate(105000000)
            state=root/'status';state.write_text('logrotate state -- version 2\n"/var/log/other.log" 2026-12-1-0:0:0\n')
            report=diagnose(root/'rules',state,(log,),())
            self.assertIn('large_log',{x['kind'] for x in report['findings']})
            self.assertIn('log_not_yet_in_state',{x['kind'] for x in report['findings']})
            self.assertEqual(log.stat().st_size,105000000)
    def test_existing_tracked_log_and_daily_job_do_not_claim_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'rules').mkdir();log=root/'radius.log';log.write_text('small')
            state=root/'status';state.write_text('"'+str(log)+'" 2026-12-2-0:0:0\n')
            daily=root/'daily';daily.write_text('existing')
            self.assertEqual(diagnose(root/'rules',state,(log,),(daily,))['findings'],[])

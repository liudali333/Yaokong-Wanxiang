import unittest
from unittest.mock import patch
import setup_services
from supervisor import Supervisor, RuntimeStatus
from pathlib import Path
import tempfile

class ReviewRegression(unittest.TestCase):
    def test_cleanup_failure_stops_retry(self):
        attempts=[]; messages=[]
        def connect(): attempts.append(1); return 'capture_failed'
        def cleanup(): raise RuntimeError('not stopped')
        with tempfile.TemporaryDirectory() as folder:
            status=RuntimeStatus(Path(folder)/'state.json')
            supervisor=Supervisor(connect,cleanup,status=status,notify=messages.append,sleep=lambda _:False)
            supervisor.run()
            self.assertEqual(len(attempts),1)
            self.assertEqual(status.read()['state'],'failed')
            self.assertEqual(status.read()['reason'],'cleanup_failed')
    def test_uninstall_does_not_start_installer_if_cache_missing(self):
        with patch.object(setup_services,'_cached_installer',return_value=None), patch.object(setup_services,'download_installer') as download:
            with self.assertRaises(RuntimeError):setup_services.vb_cable_uninstall()
            download.assert_not_called()
if __name__=='__main__':unittest.main()

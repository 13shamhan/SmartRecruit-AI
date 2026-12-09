import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from public_launcher import paths,stop
from storage import Store

class LauncherTests(unittest.TestCase):
    def test_corrupt_state_revokes_access_without_killing_processes(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(directory)
            base,state,config,flag=paths(store)
            base.mkdir()
            state.write_text('broken json',encoding='utf-8')
            config.write_text(json.dumps({'enabled':True,'lease_until':12345}),encoding='utf-8')
            with patch('public_launcher.terminate_record') as terminate:
                with self.assertRaises(RuntimeError):stop(store)
                terminate.assert_not_called()
            self.assertFalse(json.loads(config.read_text())['enabled'])
            self.assertEqual(json.loads(config.read_text())['lease_until'],0)
            self.assertTrue(flag.exists())

if __name__=='__main__':unittest.main()

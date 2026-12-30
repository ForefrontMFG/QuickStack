"""The Reload button, against the Fusion stand-in."""
import importlib
import sys
import types
import unittest
from unittest import mock

from standin import FusionStandIn


class Reload(FusionStandIn):
    def setUp(self):
        super().setUp()
        sys.modules.pop('quickstack_reload', None)
        self.addCleanup(sys.modules.pop, 'quickstack_reload', None)
        self.mod = importlib.import_module('quickstack_reload')
        self.did, self.on, self.starts = [], True, True
        test = self

        class AddIn(object):
            isAddIn, folder = True, test.mod.HERE
            isRunning = property(lambda s: test.on)

            def stop(self):
                test.did.append('stop')
                test.on = False
                return True

            def run(self, wait):
                test.did.append('run')
                test.on = test.starts
                return test.starts
        self.addin = AddIn()
        self.app.scripts.itemByPath.side_effect = lambda p: self.addin if p == self.mod.HERE else None

    def test_stops_then_runs(self):
        self.assertIsNone(self.mod.reload())
        self.assertEqual((self.did, self.on), (['stop', 'run'], True))
        self.assertTrue(self.mod.just_reloaded())
        self.assertFalse(self.mod.just_reloaded())                  # says so once

    def test_another_copy_is_left_alone(self):
        self.app.scripts.itemByPath.side_effect = lambda p: None
        self.app.scripts.itemsByName.return_value = [types.SimpleNamespace(isAddIn=True, folder='/elsewhere/QuickStack')]
        self.assertIn('left running', self.mod.reload())
        self.assertEqual(self.did, [])

    def test_says_when_it_did_not_start_or_stop(self):
        self.starts = False
        self.assertIn('didn\'t start again', self.mod.reload())
        self.assertFalse(self.mod.just_reloaded())
        self.on, self.did[:] = True, []
        with mock.patch.object(type(self.addin), 'stop', lambda s: None):
            self.assertIn('didn\'t stop', self.mod.reload(wait=0))
        self.assertEqual(self.did, [])

    def test_the_button_waits_for_its_own_command(self):
        self.mod.ask()
        self.mod.ask()
        self.assertEqual(self.did, [])                              # Fusion calls the event when it's idle
        self.app.registerCustomEvent.assert_called_once()           # one handler, also after a reload
        self.mod._kept[1].notify(None)
        self.assertEqual((self.did, self.boxes), (['stop', 'run'], []))
        self.app.scripts.itemByPath.side_effect = RuntimeError('no')
        self.mod._kept[1].notify(None)
        self.assertIn('Scripts and Add-Ins', self.boxes[-1])


if __name__ == '__main__':
    unittest.main()

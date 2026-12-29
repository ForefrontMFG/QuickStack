"""The clamp stock lines in Orient Part's Result (with a stand-in for Fusion)."""

import types
import unittest

from standin import FusionStandIn
from qs import names as nm
from qs import orient as om


class ClampLines(FusionStandIn):
    def lines(self, under, got, kind=nm.HARD_JAW, mode=om.MODE_FIX_BOX):
        job = self.load('fusion_job')
        ctl = job.OrientController.__new__(job.OrientController)
        ctl.lib = types.SimpleNamespace(clamp_stock=lambda st: got,
                                        item=lambda urn: {'name': 'Serrated', 'kind': kind})
        ctl._stack = lambda: {'jaws': {'urn': 'urn:jaw'}}
        ctl._mode, ctl._axis = (lambda: mode), (lambda: om.AXIS_X)
        ctl._fmt = lambda cm: '{:g} mm'.format(round(cm * 10, 3))
        return ctl._clamp_lines(types.SimpleNamespace(face_top=0.05, face_bottom=under))

    def test_measured_and_enough(self):
        self.assertEqual(self.lines(0.9, (0.8, True)), ['Top stock 0.5 mm   Under the part 9 mm (jaws grip 8 mm)'])

    def test_measured_and_too_little(self):
        got = self.lines(0.4, (0.8, True))
        self.assertEqual(len(got), 2)
        self.assertTrue(got[1].startswith('⚠ Only 4 mm of stock under the part'))

    def test_the_machines_number_says_so(self):
        got = self.lines(0.9, (0.508, False))
        self.assertIn('open Serrated and click Register again', got[1])
        self.assertNotIn('Register', self.lines(0.9, (0.508, False), kind=nm.SOFT_JAW)[1])

    def test_does_not_apply(self):
        for got in (None, (0.0, False)):
            self.assertEqual(self.lines(0.0, got), ['Top stock 0.5 mm   Under the part 0 mm'])


if __name__ == '__main__':
    unittest.main()

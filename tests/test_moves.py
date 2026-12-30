"""Adjust position as parameters: the formulas, and catching the job up after one was changed."""

import json
import math
import re
import unittest
from unittest import mock

from qs import moves
from qs import xform as X
from qs.library import saved_shift
from standin import FusionStandIn


def turn(rx, rz):
    a, b = math.radians(rx), math.radians(rz)
    flip = [[1, 0, 0, 0], [0, math.cos(a), -math.sin(a), 0], [0, math.sin(a), math.cos(a), 0], [0, 0, 0, 1]]
    spin = [[math.cos(b), -math.sin(b), 0, 0], [math.sin(b), math.cos(b), 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    return X.mul(spin, flip)


class Formulas(unittest.TestCase):
    def test_names(self):
        self.assertEqual(moves.param_names('op1'), ('OP1_X', 'OP1_Y', 'OP1_Z'))
        self.assertEqual(moves.param_names('op6')[2], 'OP6_Z')
        self.assertEqual(moves.param_names('prep')[0], 'Prep_X')

    def test_text(self):
        self.assertEqual(moves.formula([(1.0, 'OP1_X'), (-1.0, 'OP2_X'), (1e-12, 'OP2_Y')]), 'OP1_X - OP2_X')
        self.assertEqual(moves.formula([(-1.0, 'OP2_Z')]), '-1 * OP2_Z')
        self.assertEqual(moves.formula([(0.5, 'OP2_X'), (-0.8660254, 'OP2_Y')]), '0.5 * OP2_X - 0.8660254 * OP2_Y')
        self.assertEqual(moves.formula([(0.0, 'OP2_X')]), '0 mm')

    def test_same_as_adjust_position(self):
        """A later stack moved by its parameters ends up where Build would lay it out with that shift."""
        shift = (0.3, -0.7, 0.2)
        for rx, rz in ((0, 0), (180, 0), (90, 0), (180, 90), (35, 20)):
            held = X.mul(X.trans((1.0, 2.0, 3.0)), turn(rx, rz))
            res = {'occ': {'stock': X.trans((0, 0, 5)), 'holder': X.trans((1, 0, 2))},
                   'targets': {'stock': ('FM_Stock', X.trans((0, 0, 5)))}}
            plain = X.place_held(res, held)
            moved = X.place_held(X.shift_held(res, shift), held)
            terms = moves.stack_terms('op2', [r[:3] for r in plain['base'][:3]], False)
            vals = moves.values({'op2': shift})
            for i in range(3):
                self.assertAlmostEqual(moved['occ']['holder'][i][3] - plain['occ']['holder'][i][3],
                                       moves.value(terms[i], vals), places=6)

    def test_along_a_turned_joint(self):
        terms, vals = moves.stock_terms(), moves.values({'op1': (1.0, 2.0, 3.0)})
        rot = [r[:3] for r in turn(90, 30)[:3]]
        off = [moves.value(t, vals) for t in moves.along(terms, rot)]
        for r, want in enumerate((1.0, 2.0, 3.0)):
            self.assertAlmostEqual(sum(rot[r][i] * off[i] for i in range(3)), want, places=6)

    def test_text_means_the_value(self):
        vals = moves.values({'op1': (0.3, 0.1, 0.0), 'op2': (0.5, -0.2, 0.7)})
        for t in moves.along(moves.stack_terms('op2', [r[:3] for r in turn(180, 30)[:3]], True),
                             [r[:3] for r in turn(90, 45)[:3]]):
            text = re.sub(r'\b0 mm\b', '0', moves.formula(t))
            self.assertAlmostEqual(eval(text, {}, vals), moves.value(t, vals), places=6)


class CaughtUp(unittest.TestCase):
    HELD = {'op2': X.trans((1.0, 0.0, 9.0)), 'op3': None}

    def test_nothing_changed(self):
        job = {'op2_shift': [1.0, 0.0, 0.0]}
        got = moves.caught_up(job, self.HELD, {'op2': '{}'}, {'op1': (0, 0, 0), 'op2': (1.0, 0, 0)}, saved_shift)
        self.assertEqual(got, (job, self.HELD, {'op2': '{}'}))

    def test_a_later_op(self):
        job, held, sigs = moves.caught_up({'op2_raise': 0.5}, self.HELD, {'op2': '{"a": 1}'},
                                          {'op2': (0.0, 0.0, 0.2)}, saved_shift)
        self.assertEqual(saved_shift(job, 'op2'), (0.0, 0.0, 0.2))
        self.assertEqual(json.loads(sigs['op2']), {'a': 1, 'shift': [0.0, 0.0, 0.2]})
        self.assertEqual(held, self.HELD)

    def test_back_to_zero(self):
        job, _, sigs = moves.caught_up({'op2_shift': [1, 0, 0]}, {}, {'op2': '{"a": 1, "shift": [1, 0, 0]}'},
                                       {'op2': (0.0, 0.0, 0.0)}, saved_shift)
        self.assertIsNone(saved_shift(job, 'op2'))
        self.assertEqual(json.loads(sigs['op2']), {'a': 1})

    def test_op1_takes_the_later_ops_along(self):
        start = {'op1_shift': [0.5, 0, 0]}
        job, held, _ = moves.caught_up(start, self.HELD, {}, {'op1': (0.8, 0.0, 0.1)}, saved_shift)
        self.assertAlmostEqual(held['op2'][0][3], 1.3)
        self.assertAlmostEqual(held['op2'][2][3], 9.1)
        self.assertEqual((start, self.HELD['op2'][0][3]), ({'op1_shift': [0.5, 0, 0]}, 1.0))

    def test_recut(self):
        self.assertFalse(moves.recut(None, (1, 0, 0)))
        self.assertFalse(moves.recut({'depth_cm': 1}, (1, 0, 0)))          # cut before 0.52.0
        self.assertFalse(moves.recut({'cut_shift': [0, 0, 0]}, None))
        self.assertTrue(moves.recut({'cut_shift': [0, 0, 0]}, (0, 0, 0.1)))


class Parameters(FusionStandIn):
    def setUp(self):
        super().setUp()
        self.fm = self.load('fusion_move')

    def design(self, **params):
        d = mock.MagicMock()
        d.userParameters.itemByName.side_effect = params.get
        return d

    def test_never_takes_over_a_parameter_of_the_users(self):
        own = mock.MagicMock(comment='my own', value=3.0)
        with self.assertRaisesRegex(RuntimeError, 'OP2_X'):
            self.fm._set_params(self.design(OP2_X=own), 'op2', (1, 0, 0))
        self.fm._drop_params(self.design(OP2_X=own), 'op2')
        self.assertEqual(own.value, 3.0)
        self.assertFalse(own.deleteMe.called)

    def test_one_that_fails_does_not_stop_the_others(self):
        done = []

        def stack(design, key, *rest):
            if key == 'op2':
                raise RuntimeError('no')
            done.append((key, rest[1]))
        with mock.patch.object(self.fm, '_set_params'), mock.patch.object(self.fm, '_link_stock'), \
                mock.patch.object(self.fm, '_ground_pieces') as ground, mock.patch.object(self.fm, '_drop_params') as drop, \
                mock.patch.object(self.fm, '_link_stack', side_effect=stack):
            notes = self.fm.link(self.design(), {'op1': None, 'op2': None, 'op3': None}, {'op2': 0, 'op3': 0})
        self.assertEqual((len(notes), done), (1, [('op3', True)]))
        self.assertEqual(ground.call_args[0][1], 'op2')
        self.assertNotIn('op3', [c[0][1] for c in drop.call_args_list])


class Reminder(FusionStandIn):
    def test_moved_since_the_jaws_were_cut(self):
        fj, fm = self.load('fusion_job'), self.load('fusion_move')
        job = {'softjaw': {'cut_shift': [0, 0, 0]}, 'op2_shift': None}
        with mock.patch.object(fm, 'records', side_effect=lambda d: (job, {}, {})):
            self.assertFalse(fj._moved_since_cut(mock.MagicMock()))
            job['op2_shift'] = [0.0, 0.0, 0.1]
            self.assertTrue(fj._moved_since_cut(mock.MagicMock()))
        self.assertFalse(fj._moved_since_cut(None))            # no design open
        self.adsk.core.MessageBoxButtonTypes.OKButtonType = self.adsk.core.MessageBoxIconTypes.WarningIconType = 0
        fj._warn_recut('Run Soft Jaws again.')
        self.assertIn('Run Soft Jaws again.', self.boxes[0])

    def test_orient_still_opens_after_the_message(self):
        fj, args = self.load('fusion_job'), mock.MagicMock()
        self.adsk.core.MessageBoxButtonTypes.OKButtonType = self.adsk.core.MessageBoxIconTypes.WarningIconType = 0
        with mock.patch.object(fj, '_moved_since_cut', return_value=True), mock.patch.object(fj, '_design'), \
                mock.patch.object(fj, 'OrientController') as ctl:
            ctl.return_value.build.return_value = False
            fj._OrientCreated().notify(args)
        self.assertTrue(ctl.return_value.build.called, self.boxes)
        self.assertEqual(len(self.boxes), 1)
        self.assertIn('OP 2 has moved', self.boxes[0])


if __name__ == '__main__':
    unittest.main()

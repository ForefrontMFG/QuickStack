"""Machine WCS setting (Settings default or its own) and finding where a stack sits."""
import json
import os
import tempfile
import unittest

from qs import defaults as D
from qs import names as nm
from qs import library as L
from qs.library import Library


class MachineWcs(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), 'lib.json')
        self.lib = Library(self.path)

    def test_new_machine_uses_the_settings_default(self):
        m = self.lib.save_machine('HMC')
        self.assertEqual(m['wcs'], {'op1': None})
        self.assertIsNone(L.machine_wcs(m))
        self.assertEqual(L.op1_wcs(m, L.WCS_PALLET), L.WCS_PALLET)
        self.assertEqual(L.op1_wcs(m, L.WCS_STOCK_TOP), L.WCS_STOCK_TOP)

    def test_built_in_default_is_the_part_top(self):
        self.assertEqual(L.op1_wcs(None), L.WCS_MODEL_TOP)
        self.assertEqual(L.op1_wcs({}, 'junk'), L.WCS_MODEL_TOP)

    def test_a_machines_own_choice_wins(self):
        for k in L.OP1_WCS:
            self.assertEqual(L.op1_wcs({'wcs': {'op1': k}}, L.WCS_PALLET), k)

    def test_machines_saved_before_the_choice_use_the_default(self):
        old = {'id': 'mam', 'name': 'MAM', 'plates': [], 'stock': {}, 'fusion_machine': '', 'notes': ''}
        self.assertIsNone(L.machine_wcs(old))
        self.assertIsNone(L.machine_wcs(dict(old, wcs={'op1': 'part', 'op2': 'pallet'})))    # saved by 0.40
        self.assertEqual(L.machine_wcs(dict(old, wcs={'op1': 'pallet', 'op2': 'part'})), L.WCS_PALLET)

    def test_op1_choices_and_labels(self):
        self.assertEqual([L.WCS_LABELS[k] for k in L.OP1_WCS],
                         ['Model Top Center', 'Stock Top Center', 'Zero Point Top Center', 'Table Top Center', 'Stock Bottom Center'])
        self.assertEqual([L.WCS_LABELS[k] for k in L.OP2_WCS],
                         ['Table Top Center', 'Zero Point Top Center', 'Model Top Center'])
        self.assertEqual(L.op2_wcs_choices(L.WCS_PALLET), L.OP2_WCS)
        self.assertIn(L.WCS_MODEL_BOTTOM, L.op2_wcs_choices(L.WCS_MODEL_BOTTOM))      # already chosen: kept

    def test_saved_and_reloaded(self):
        self.lib.save_machine('MAM 42V', wcs={'op1': L.WCS_STOCK_BOTTOM})
        self.lib.save()
        again = Library(self.path)
        again.load()
        self.assertEqual(L.machine_wcs(again.machines['mam-42v']), L.WCS_STOCK_BOTTOM)
        with open(self.path) as f:
            self.assertEqual(json.load(f)['machines']['mam-42v']['wcs'], {'op1': 'stock_bottom'})

    def test_unknown_or_op2_only_choice_falls_back(self):
        for bad in ('somewhere', L.WCS_MODEL_BOTTOM):         # Model Bottom Center is OP 2 only
            self.assertEqual(self.lib.save_machine('X' + bad, wcs={'op1': bad})['wcs'],
                             {'op1': None})

    def test_rename_keeps_wcs(self):
        self.lib.save_machine('MAM', wcs={'op1': L.WCS_PALLET})
        self.assertEqual(self.lib.rename_machine('mam', 'MAM 42V')['wcs'], {'op1': L.WCS_PALLET})


class Op1OffsetAndSoftjawZero(unittest.TestCase):
    """VF-2SS: G55 fixed on top of the plate for OP 1 and cutting the soft jaws, OP 2 on G56."""
    VF2 = {'id': 'vf2', 'wcs': {'op1': 'plate_top', 'op1_offset': 2, 'softjaw': 'op1'}}

    def test_machines_without_them_are_as_before(self):
        for m in (None, {}, {'id': 'x', 'wcs': {'op1': 'pallet'}}):
            self.assertEqual(L.machine_op1_offset(m), 1)
            self.assertIsNone(L.softjaw_zero({'machine': 'x'}, m))
        self.assertEqual(L.clean_wcs({'op1': 'pallet', 'op1_offset': 1, 'softjaw': 'jaws'}), {'op1': 'pallet'})

    def test_bad_values_fall_back(self):
        for bad in (0, 7, 'G55', None):
            self.assertEqual(L.op1_offset(bad), 1)

    def test_saved_reloaded_and_renamed(self):
        path = os.path.join(tempfile.mkdtemp(), 'lib.json')
        lib = Library(path)
        lib.save_machine('VF2', wcs=self.VF2['wcs'])
        lib.save()
        again = Library(path)
        again.load()
        again.rename_machine('vf2', 'VF2SS')
        self.assertEqual(again.machines['vf2']['wcs'], self.VF2['wcs'])

    def test_softjaw_uses_op1s_plate_zero(self):
        self.assertEqual(L.softjaw_zero({'machine': 'vf2'}, self.VF2), (L.WCS_PLATE_TOP, 2))
        # The job's own OP 1 offset, and one set by hand in the setup, win on the same machine.
        self.assertEqual(L.softjaw_zero({'machine': 'vf2', 'op1_offset': 3}, self.VF2), (L.WCS_PLATE_TOP, 3))
        self.assertEqual(L.softjaw_zero({'machine': 'vf2', 'op1_offset': 3}, self.VF2, 1), (L.WCS_PLATE_TOP, 1))
        # OP 1 on another machine: this machine's offset.
        self.assertEqual(L.softjaw_zero({'machine': 'other', 'op1_offset': 3}, self.VF2, 4), (L.WCS_PLATE_TOP, 2))

    def test_softjaw_cant_share_a_zero_on_the_stock(self):
        for op1 in (L.WCS_STOCK_TOP, L.WCS_STOCK_BOTTOM):
            m = {'id': 'vf2', 'wcs': {'op1': op1, 'op1_offset': 2, 'softjaw': 'op1'}}
            self.assertIsNone(L.softjaw_zero({'machine': 'vf2'}, m))

    def test_softjaw_follows_op1s_zero_from_settings(self):
        m = {'id': 'vf2', 'wcs': {'op1': None, 'op1_offset': 2, 'softjaw': 'op1'}}
        self.assertEqual(L.softjaw_zero({}, m, None, L.WCS_PLATE_TOP), (L.WCS_PLATE_TOP, 2))
        self.assertIsNone(L.softjaw_zero({}, m))                      # Settings starts on Model Top Center

    def test_orient_starts_op1_on_the_machines(self):
        self.assertEqual(D.op1_offset_start({}, False, self.VF2), 2)
        self.assertEqual(D.op1_offset_start({}, False, None), 1)
        self.assertEqual(D.op1_offset_start({'machine': 'vf2'}, True, self.VF2), 1)     # older job: was G54
        self.assertEqual(D.op1_offset_start({'op1_offset': 4}, True, self.VF2), 4)

    def test_later_ops_start_above_op1(self):
        start = lambda op1, rec={}, built=False, cfg={}: [
            D.later_offset_start(n, rec, built, cfg, op1) for n in range(2, 7)]
        self.assertEqual(start(1), [2, 3, 4, 5, 6])                   # as before
        self.assertEqual(start(2), [3, 4, 5, 6, 6])                   # OP 1 G55: OP 2 G56 ...
        self.assertEqual(start(2, cfg={'defaults': {'op2_offset': 5}})[0], 5)
        self.assertEqual(start(2, rec={'op2_offset': 2})[0], 2)       # the job's own choice stays
        self.assertEqual(start(2, built=True), [2, 3, 4, 5, 6])

    def test_op2_on_another_machine_uses_that_machines_offset(self):
        trt = {'id': 'trt', 'wcs': {'op1_offset': 2}}
        table = {'id': 'table', 'wcs': {'op1': 'plate_top', 'op1_offset': 4, 'softjaw': 'op1'}}
        op2 = lambda m: D.later_offset_start(2, {}, False, {}, D.later_base(2, trt, m))
        self.assertEqual(op2(table), 5)                               # G58
        self.assertEqual(op2(trt), 3)                                 # G56
        self.assertEqual(op2(None), 3)                                # no stack yet: counts from OP 1
        # Its soft jaws are cut on the table too: the table's OP 1 zero, not the rotary's.
        self.assertEqual(L.softjaw_zero({'machine': 'trt', 'op1_offset': 2}, table, 2), (L.WCS_PLATE_TOP, 4))

    def test_op_not_built_yet(self):
        self.assertTrue(D.op_not_built(2, {'op1_offset': 2, 'op_count': 1}))
        self.assertFalse(D.op_not_built(2, {'op1_offset': 2, 'op_count': 2}))
        for old in ({'op_count': 1}, {'op1_offset': 2}, {}, None):
            self.assertFalse(D.op_not_built(2, old))

    def test_new_from_job_carries_it(self):
        from qs import newfrom as N
        self.assertIn('op1_offset', N.CARRY)


class PlateTop(unittest.TestCase):
    ADAPTER, PLATE = ['FM_PlateMount', 'FM_WCS', 'FM_AP_Center'], ['FM_PlateMount', 'FM_WCS', 'FM_ZP_Center_96']

    def test_zero_point_plate_wins(self):
        self.assertEqual(nm.plate_top({'adapter': self.ADAPTER, 'plate': self.PLATE}), ('plate', 'FM_WCS'))
        self.assertEqual(nm.plate_top({'adapter': self.ADAPTER, 'holder': ['FM_ZP_96']}), ('adapter', 'FM_WCS'))

    def test_none_without_a_plate(self):
        self.assertIsNone(nm.plate_top({'holder': ['FM_Bottom', 'FM_WCS']}))
        self.assertIsNone(nm.plate_top({'plate': ['FM_PlateMount']}))

    def test_is_plate_top(self):
        for n in ('FM_WCS', 'fm_wcs', 'Plate:FM_WCS'):
            self.assertTrue(nm.is_plate_top(n), n)
        for n in ('FM_PlateMount', 'FM_ZP_96', 'Joint Origin1'):
            self.assertFalse(nm.is_plate_top(n), n)


class JobOp2Wcs(unittest.TestCase):
    def test_default_is_pallet(self):
        self.assertEqual(L.op2_wcs(None), L.WCS_PALLET)
        self.assertEqual(L.op2_wcs('part'), L.WCS_PALLET)
        self.assertEqual(L.op2_wcs(L.WCS_STOCK_TOP), L.WCS_PALLET)     # OP 1 only

    def test_kept(self):
        self.assertEqual(L.op2_wcs(L.WCS_MODEL_BOTTOM), L.WCS_MODEL_BOTTOM)     # jobs from 0.41 to 0.44.0
        self.assertEqual(L.op2_wcs(L.WCS_MODEL_TOP), L.WCS_MODEL_TOP)
        self.assertEqual(L.op2_wcs(L.WCS_PALLET), L.WCS_PALLET)

    def test_new_from_job_carries_it(self):
        from qs import newfrom as N
        self.assertIn('op2_wcs', N.CARRY)


class WorkOffsets(unittest.TestCase):
    def test_labels(self):
        self.assertEqual([lab for _, lab in L.WORK_OFFSETS], ['G54', 'G55', 'G56', 'G57', 'G58', 'G59'])
        self.assertEqual(L.offset_label(1), 'G54')
        self.assertEqual(L.offset_label(2), 'G55')

    def test_op1_is_g54_and_op2_defaults_to_g55(self):
        self.assertEqual(L.OP1_OFFSET, 1)
        self.assertEqual(L.op2_offset(None), 2)
        self.assertEqual(L.op2_offset(''), 2)

    def test_op2_has_no_g54(self):
        self.assertEqual([lab for _, lab in L.OP2_OFFSETS], ['G55', 'G56', 'G57', 'G58', 'G59'])
        self.assertEqual(L.op2_offset(1), 2)                 # G54 saved by 0.41 dev: G55

    def test_op2_kept_or_cleaned(self):
        self.assertEqual(L.op2_offset('6'), 6)
        self.assertEqual(L.op2_offset(0), 2)
        self.assertEqual(L.op2_offset(7), 2)
        self.assertEqual(L.op2_offset('G55'), 2)

    def test_new_from_job_carries_it(self):
        from qs import newfrom as N
        self.assertIn('op2_offset', N.CARRY)


class SetupNames(unittest.TestCase):
    def test_old_and_new_names_match(self):
        from qs.newfrom import key_for
        for n in ('OP 1', 'Op 1', 'OP1', 'op 1'):
            self.assertEqual(key_for(n), 'op1', n)
        for n in ('OP 2', 'Op 2', 'OP2'):
            self.assertEqual(key_for(n), 'op2', n)
        self.assertEqual(key_for('OP2 Softjaws'), 'softjaw')
        self.assertIsNone(key_for('OP1 Incorrect'))


class StackBase(unittest.TestCase):
    ADAPTER = ['FM_PlateMount', 'FM_WCS', 'FM_AP_Center']
    PLATE = ['FM_PlateMount', 'FM_WCS', 'FM_ZP_Center_96']
    KSC3 = ['FM_Center', 'FM_JawSeat_A1', 'FM_JawSeat_A2', 'FM_ZP_96']

    def test_adapter_is_the_bottom(self):
        # MAM: adapter plate on the pallet, KSC3 on it (the user's FM_PlateMount)
        got = nm.stack_base({'adapter': self.ADAPTER, 'holder': self.KSC3, 'jaw1': ['FM_Bolt']})
        self.assertEqual(got, ('adapter', 'FM_PlateMount'))

    def test_adapter_under_a_zero_point_plate(self):
        got = nm.stack_base({'adapter': self.ADAPTER, 'plate': self.PLATE, 'holder': self.KSC3})
        self.assertEqual(got, ('adapter', 'FM_PlateMount'))

    def test_zero_point_plate(self):
        self.assertEqual(nm.stack_base({'plate': self.PLATE, 'riser': ['FM_PlateMount'], 'holder': self.KSC3}),
                         ('plate', 'FM_PlateMount'))

    def test_any_capitalisation(self):
        self.assertEqual(nm.stack_base({'plate': ['fm_platemount']}), ('plate', 'fm_platemount'))

    def test_vise_bolted_to_the_table(self):
        self.assertEqual(nm.stack_base({'holder': ['FM_Center', 'FM_Bottom', 'FM_ZP_96']}),
                         ('holder', 'FM_Bottom'))
        self.assertEqual(nm.stack_base({'holder': self.KSC3}), ('holder', 'FM_ZP_96'))

    def test_is_base_point(self):
        for n in ('FM_PlateMount', 'fm_platemount', 'FM_Bottom', 'FM_ZP_96', 'Plate:FM_PlateMount'):
            self.assertTrue(nm.is_base_point(n), n)
        for n in ('FM_WCS', 'FM_ZP_Center_96', 'FM_Center', 'FM_AP_Center', 'Joint Origin1'):
            self.assertFalse(nm.is_base_point(n), n)

    def test_square_axis(self):
        self.assertEqual(nm.square_axis((1, 0, 0)), (0, 1))
        self.assertEqual(nm.square_axis((-1.0, -0.0, 0.0)), (0, -1))      # OP 2 plate X (turned over)
        self.assertEqual(nm.square_axis((0, 0, -1)), (2, -1))
        self.assertEqual(nm.square_axis((0, 0.9999999, 1e-7)), (1, 1))
        self.assertEqual(nm.square_axis((0.7071, 0.7071, 0)), (None, None))

    def test_nothing_to_sit_on(self):
        self.assertIsNone(nm.stack_base({'holder': ['FM_Center']}))
        self.assertIsNone(nm.stack_base({'plate': ['FM_WCS']}))
        self.assertIsNone(nm.stack_base({}))


if __name__ == '__main__':
    unittest.main()

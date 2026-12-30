"""Each op's Adjust position as parameters of the job: names, joint formulas, and catching the job's
records up after a parameter was changed in Fusion. No Fusion dependency (tested).

OP 1's stock hangs on a joint whose offsets are OP1_X / OP1_Y / OP1_Z. Prep and OP 2 and later hold a
part that is already in place, so there the stack's pieces are one rigid group on one joint and moves the other way; it
also follows OP 1's parameters, since those move the part."""

import json
import math

AXES = 'XYZ'
COMMENT = 'QuickStack: '
_IDENT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def param_names(key):
    """('OP2_X', 'OP2_Y', 'OP2_Z') for 'op2'; Prep_X ... for 'prep'."""
    head = 'Prep' if key == 'prep' else key.upper()
    return tuple('{}_{}'.format(head, a) for a in AXES)


def comment(key, axis):
    label = 'Prep' if key == 'prep' else 'OP ' + key[2:]
    return '{}moves what {} holds along the machine\'s {} (Adjust position)'.format(COMMENT, label, axis)


def stock_terms():
    """World X, Y and Z of OP 1's stock."""
    return [[(1.0, name)] for name in param_names('op1')]


def along(terms, frame_rot):
    """World terms as a joint's own offsets: along the X, Y and Z of its frame (the columns of frame_rot)."""
    out = []
    for i in range(3):
        total = {}
        for r in range(3):
            for c, name in terms[r]:
                total[name] = total.get(name, 0.0) + frame_rot[r][i] * c
        out.append([(c, name) for name, c in total.items()])
    return out


def stack_terms(key, base_rot, follow_op1):
    """World X, Y and Z of a later op's (or Prep's) stack. base_rot turns that op's machine axes into the
    job's: the stack goes the other way, so the part ends up moved by the op's parameters.
    follow_op1: False, True, or which of OP 1's axes have parameters ('XY' on a dovetail fixture)."""
    follow = AXES if follow_op1 is True else follow_op1 or ''
    names, op1 = param_names(key), param_names('op1')
    return [([(1.0, op1[i])] if AXES[i] in follow else []) + [(-base_rot[i][j], names[j]) for j in range(3)]
            for i in range(3)]


# The block on a dovetail fixture: OP1_X and OP1_Y move the block and the part, and the dovetail stays with
# the fixture. These are the sketch dimensions, all from the middle of the fixture, that place the block.
BLOCK_DIMS = {'x+': 'StockX / 2 + ({x})', 'y+': 'StockY / 2 + ({y})',
              'line x+': 'StockX / 2 + 3 mm + ({x})', 'line x-': 'StockX / 2 + 3 mm - ({x})'}


def block_formula(tag, along_block=None):
    """The formula for one of BLOCK_DIMS. along_block: the shift's terms along the block's X and Y (moves.along),
    or None for a block in the middle."""
    x, y = [formula(t) for t in along_block[:2]] if along_block else ('0 mm', '0 mm')
    return BLOCK_DIMS[tag].format(x=x, y=y)


def turned_back(shift, degrees):
    """The machine's (x, y) shift along a block that sits turned by `degrees`."""
    a = math.radians(degrees)
    x, y = (shift or (0.0, 0.0))[:2]
    return x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)


def _clean(terms):
    out = []
    for c, name in terms:
        c = round(c, 9)
        if abs(c) > 1e-6:
            out.append((c, name))
    return out


def formula(terms):
    """'OP1_X - OP2_X', '0.5 * OP2_X - 0.8660254 * OP2_Y', or '0 mm'."""
    text = ''
    for c, name in _clean(terms):
        size = name if abs(abs(c) - 1.0) < 1e-6 else '{:.9f}'.format(abs(c)).rstrip('0').rstrip('.') + ' * ' + name
        text += (' - ' if c < 0 else ' + ') + size if text else ('-1 * ' + size if c < 0 else size)
    return text or '0 mm'


def value(terms, values):
    """The formula's value in cm; values: {parameter name: cm}."""
    return sum(c * values.get(name, 0.0) for c, name in _clean(terms))


def values(shifts):
    """{parameter name: cm} from {op key: (x, y, z) or None}."""
    return {n: float(v) for k, s in shifts.items() for n, v in zip(param_names(k), s or (0.0, 0.0, 0.0))}


def same(a, b):
    a, b = a or (0.0, 0.0, 0.0), b or (0.0, 0.0, 0.0)
    return all(abs(x - y) < 1e-6 for x, y in zip(a, b))


def caught_up(job, held, sigs, now, saved_shift):
    """(job, held_frames, extra_sigs) as they'd be had the parameters' values been typed in Adjust position.

    now: {op key: (x, y, z) cm} for the ops linked to parameters. Copies: nothing given is changed."""
    job, held, sigs = dict(job or {}), dict(held or {}), dict(sigs or {})
    if 'op1' in now:
        was = saved_shift(job, 'op1') or (0.0, 0.0, 0.0)
        by = [a - b for a, b in zip(now['op1'], was)]
        if any(abs(v) > 1e-9 for v in by):             # the part moved, and every later stack with it
            for k, m in held.items():
                if m:
                    held[k] = [[row[0], row[1], row[2], row[3] + (by[r] if r < 3 else 0.0)] for r, row in enumerate(m)]
    for k, s in now.items():
        if same(s, saved_shift(job, k)):
            continue
        job[k + '_shift'] = [float(v) for v in s] if any(abs(v) > 1e-9 for v in s) else None
        job.pop(k + '_raise', None)
        if sigs.get(k):
            try:
                sig = json.loads(sigs[k])
            except ValueError:
                continue
            if job[k + '_shift']:
                sig['shift'] = [round(v, 6) for v in job[k + '_shift']]
            else:
                sig.pop('shift', None)
            sigs[k] = json.dumps(sig, sort_keys=True)
    return job, held, sigs


def recut(softjaw, shift):
    """Were the soft jaws cut with OP 2's part somewhere else? (Unknown for jaws cut before 0.52.0: no.)"""
    return bool(softjaw) and 'cut_shift' in softjaw and not same(softjaw['cut_shift'], shift)

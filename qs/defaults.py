"""Settings > Defaults: the choices New Job and Orient Part start with. No Fusion dependency.

Saved in the settings file as cfg['defaults']. A job's own saved choice always wins over these:
they only set what a new job starts with.
"""

from .library import (OP1_OFFSET, OP1_WCS, OP1_WCS_DEFAULT, OP2_WCS_DEFAULT, OP2_OFFSET_DEFAULT, WCS_PLATE_TOP,
                      machine_op1_offset, op1_offset, op1_wcs, op2_wcs, op2_offset)
from .ops import default_offset
from .orient import MODE_LABELS, MODE_REL_BOX

PART_FILE, PART_OPEN, PART_HERE, PART_PANEL = 'file', 'open', 'here', 'panel'
PART_FROM = (PART_FILE, PART_OPEN, PART_HERE, PART_PANEL)
NEWFROM_PART_FROM = (PART_FILE, PART_OPEN, PART_PANEL)     # New From Job always copies the part
FACE_DOWN, FACE_UP = 'down', 'up'
FACE_IS = (FACE_DOWN, FACE_UP)
STOCK_MODES = tuple(k for k, _ in MODE_LABELS)

BUILT_IN = {'part_from': PART_FILE, 'newfrom_part_from': PART_FILE, 'face_is': FACE_DOWN,
            'op1_wcs': OP1_WCS_DEFAULT, 'op2_wcs': OP2_WCS_DEFAULT,
            'op2_offset': OP2_OFFSET_DEFAULT, 'stock_mode': MODE_REL_BOX}


def _pick(value, allowed, fallback):
    return value if value in allowed else fallback


def get(cfg):
    """The defaults from settings, each one checked (anything unknown falls back to the built-in)."""
    d = (cfg or {}).get('defaults')
    d = d if isinstance(d, dict) else {}
    return {
        'part_from': _pick(d.get('part_from'), PART_FROM, BUILT_IN['part_from']),
        'newfrom_part_from': _pick(d.get('newfrom_part_from'), NEWFROM_PART_FROM,
                                   BUILT_IN['newfrom_part_from']),
        'face_is': _pick(d.get('face_is'), FACE_IS, BUILT_IN['face_is']),
        'op1_wcs': _pick(d.get('op1_wcs'), OP1_WCS, BUILT_IN['op1_wcs']),
        'op2_wcs': op2_wcs(d.get('op2_wcs')),
        'op2_offset': op2_offset(d.get('op2_offset')),
        'stock_mode': _pick(d.get('stock_mode'), STOCK_MODES, BUILT_IN['stock_mode']),
    }


def start_value(key, rec, built, cfg):
    """What Orient Part's `key` starts at: the job's saved choice; for a job built before it was
    saved, what QuickStack used then (so re-orienting doesn't quietly change it); otherwise the
    Settings default. `rec` is the job's (or New From Job parent's) record, `built` True for a job
    that has been through Orient Part."""
    rec = rec or {}
    clean = {'op2_wcs': op2_wcs, 'op2_offset': op2_offset}.get(key)
    if rec.get(key) is not None and clean is not None:
        return clean(rec[key])
    if built:
        return BUILT_IN[key]
    return get(cfg)[key]


def op1_offset_start(rec, built, machine):
    """The work offset Orient Part's OP 1 starts at: the job's saved one; G54 for a job built before
    it was saved; otherwise the machine's."""
    v = (rec or {}).get('op1_offset')
    if v is not None:
        return op1_offset(v)
    return OP1_OFFSET if built else machine_op1_offset(machine)


def op_not_built(n, rec):
    """True for an op a built job doesn't have yet (past its saved Setups count): its saved offset was
    only filled in, never used. Jobs from before OP 1's offset was saved are left alone."""
    try:
        return (rec or {}).get('op1_offset') is not None and n > int(rec['op_count'])
    except (KeyError, TypeError, ValueError):
        return False


def later_base(op1, machine, op_machine):
    """The OP 1 offset a later op counts up from. Its stack can be on another machine than OP 1's (OP 1
    on the rotary, OP 2 on the table): then it's that machine's OP 1 offset, not this job's (op1)."""
    if op_machine and op_machine.get('id') != (machine or {}).get('id'):
        return machine_op1_offset(op_machine)
    return op1_offset(op1)


def later_offset_start(n, rec, built, cfg, op1):
    """What OP n's (n >= 2) work offset starts at, with OP 1 on offset `op1` (see later_base): the job's saved one,
    else its usual one, moved up when OP 1 doesn't start at G54 so they don't land on the same one
    (OP 1 on G55: OP 2 G56, OP 3 G57 ...)."""
    start = op_start(n, 'offset', rec, built, cfg)
    if built or (rec or {}).get('op{}_offset'.format(n)) is not None:
        return start
    return max(start, default_offset(op1_offset(op1) + n - 1))


def op_start(n, field, rec, built, cfg):
    """What Orient Part's OP n 'wcs' or 'offset' starts at. OP 2: as start_value. Later ops: the
    job's saved choice, else the Settings OP 2 WCS default and the op's own work offset (OP 3 G56,
    OP 4 G57 ...)."""
    if n == 2:
        return start_value('op2_' + field, rec, built, cfg)
    v = (rec or {}).get('op{}_{}'.format(n, field))
    if field == 'wcs':
        return op2_wcs(v) if v is not None else get(cfg)['op2_wcs']
    return op2_offset(v) if v is not None else default_offset(n)


def prep_zero(machine, prep_machine, offset, default_wcs):
    """(WCS choice, work offset) for a new Prep setup, or None for the block's own bottom center (as
    before 0.44.3). Only for shops that zero on the plate: Prep then uses the plate it sits on, with OP 1's
    offset, or on another machine that machine's OP 1 offset."""
    prep_machine = prep_machine or machine
    if op1_wcs(prep_machine, default_wcs) != WCS_PLATE_TOP:
        return None
    same = (prep_machine or {}).get('id') == (machine or {}).get('id')
    return WCS_PLATE_TOP, offset if same else machine_op1_offset(prep_machine)

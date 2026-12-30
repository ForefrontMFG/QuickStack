"""Hang each op on one joint whose X, Y and Z offsets are parameters of the job (see moves).

QuickStack takes these joints out before it lays anything out (unlink) and puts them back when every
piece is in place (link), so the rest of the code sees grounded pieces where they are."""

import json

import adsk.core

from . import moves
from . import names as nm
from . import ops as qo
from . import trail
from . import xform as X
from .library import saved_shift
from .fusion_job import ATTR, SEAT_JOINT, STOCK_NAME, _recompute, _top_occ, _unground, block_dims, has_loose_block

MOVE = 'move'                  # the role of a later stack's one joint: 'QS stack op2:move'
RIGID = 'rigid'                # the rigid group that keeps its pieces together: 'QS stack op2:rigid'
KEYS = ('op1', 'prep') + tuple(qo.all_later_keys())


def _s():
    from . import fusion_stack
    return fusion_stack


def _joint_of(design, key):
    want = _s()._jname(key, 'stock' if key == 'op1' else MOVE)
    return next((j for j in design.rootComponent.joints if j.name == want), None)


def _offsets(joint):
    return joint.offsetX, joint.offsetY, joint.offset


def _names(design, key):
    """The parameters an op has. On a dovetail fixture OP 1 has no Z: the block sits on the fixture's top."""
    names = moves.param_names(key)
    return names[:2] if key == 'op1' and has_loose_block(design) else names


def _seat(design):
    return next((j for j in design.rootComponent.joints if j.name == SEAT_JOINT), None)


def follow(design, linked):
    """Which way later stacks follow OP 1 (moves.stack_terms)."""
    return ''.join(moves.AXES[:len(_names(design, 'op1'))]) if linked else False


def _linked(design, key):
    joint = _seat(design) if key == 'op1' and has_loose_block(design) else _joint_of(design, key)
    if joint is None:
        return False
    if key != 'op1':
        return True
    names = moves.param_names('op1')                   # OP 1 has this joint without parameters too
    try:
        return any(n in p.expression for p in _offsets(joint) for n in names)
    except Exception:
        return False


def now(design):
    """{op key: (x, y, z) cm} the parameters say, for the ops that hang on them."""
    out = {}
    params = design.userParameters
    for key in KEYS:
        found = [params.itemByName(n) for n in _names(design, key)]
        if all(p is not None for p in found) and _linked(design, key):
            out[key] = (tuple(p.value for p in found) + (0.0,))[:3]
    return out


def _read(design, name):
    a = design.attributes.itemByName(ATTR, name)
    try:
        return json.loads(a.value) if a else {}
    except (ValueError, TypeError):
        return {}


def records(design):
    """(job, held_frames, extra_sigs) with changes made to the parameters since the last build. Reads only."""
    job, held, sigs = _read(design, 'job'), _read(design, 'held_frames'), _read(design, 'extra_sigs')
    try:
        return moves.caught_up(job, held, sigs, now(design), saved_shift)
    except Exception as ex:
        trail.step('parameters not read ({})'.format(ex))
        return job, held, sigs


def unlink(design, keys=KEYS):
    """Save what the parameters say with the job, then leave every later stack grounded where it is."""
    job, held, sigs = records(design)
    for name, rec in (('job', job), ('held_frames', held), ('extra_sigs', sigs)):
        if design.attributes.itemByName(ATTR, name) is not None:
            design.attributes.add(ATTR, name, json.dumps(rec))
    for key in keys:
        if key != 'op1' and _joint_of(design, key) is not None:
            trail.step('parameters: unlinking {}'.format(key))
            _ground_pieces(design, key)


def _matrix(m4):
    m = adsk.core.Matrix3D.create()
    m.setWithArray([v for row in m4 for v in row])
    return m


def _pieces(group):
    return [n.createForAssemblyContext(group) for n in list(group.component.occurrences)]


def _put(design, group, pieces, where):
    """The group at the origin and its pieces grounded at `where`."""
    S = _s()
    if not X.close(S._m4(group.transform2), X.ident(), 1e-6):
        _unground(group)
        group.transform2 = adsk.core.Matrix3D.create()
    for o, m4 in zip(pieces, where):
        _unground(o)
        o.transform2 = _matrix(m4)
        o.isGrounded = True                            # before anything recomputes, or it slips back
    S._capture(design)
    _verify(S, pieces, where)


def _verify(S, pieces, where):
    check = S._check_moved(pieces, where)
    if check != 'ok':
        raise RuntimeError('its pieces did not stay put ({})'.format(check))


def _drop(design, key):
    for g in list(design.rootComponent.allRigidGroups):   # Fusion files it under the Workholding group
        if g.name == _s()._jname(key, RIGID):
            g.deleteMe()
    _s()._drop_links(design, key)


def _ground_pieces(design, key):
    S = _s()
    group = S._group(design, create=False, key=key)
    if group is None:
        _drop(design, key)
        return
    pieces = _pieces(group)
    where = [S._m4(o.transform2) for o in pieces]
    _drop(design, key)
    _put(design, group, pieces, where)


def _set_params(design, key, shift):
    params, units = design.userParameters, design.unitsManager
    for name, axis, cm in zip(_names(design, key), moves.AXES, shift or (0.0, 0.0, 0.0)):
        p = params.itemByName(name)
        if p is None:
            params.add(name, adsk.core.ValueInput.createByReal(cm), units.defaultLengthUnits, moves.comment(key, axis))
        elif not (p.comment or '').startswith(moves.COMMENT):
            raise RuntimeError('this job already has its own parameter called {}. Rename it and Build again'.format(name))
        elif abs(p.value - cm) > 1e-9:                 # else keep what the user typed, e.g. 0.125 in
            p.value = cm


def _drop_params(design, key):
    for name in moves.param_names(key):
        p = design.userParameters.itemByName(name)
        if p is not None and (p.comment or '').startswith(moves.COMMENT):
            try:
                p.deleteMe()
            except Exception:
                pass                                   # used in something of the user's own


def forget(design, key):
    """An op left unlinked: no parameters that do nothing. The next Build brings them back."""
    _drop_params(design, key)


def _drive(joint, terms):
    for p, t in zip(_offsets(joint), terms):
        p.expression = moves.formula(t)


def place_block(design, shift):
    """On a dovetail fixture: OP1_X and OP1_Y move the block and the part, and the dovetail, its pin slot and
    the lines to pick stay with the fixture. Call it with the fixture in place and the block in the middle.
    Returns (x, y, z), how far the block now sits off the middle along its own axes. A shift that didn't work
    raises, with the block back in the middle and no parameters."""
    S = _s()
    stock, seat = _top_occ(design, STOCK_NAME), _seat(design)
    part = seat.occurrenceOne
    rot = [row[:3] for row in S._m4(stock.transform2)[:3]]
    along = moves.along(moves.stock_terms()[:2] + [[]], rot)
    vals = moves.values({'op1': shift})
    was = S._m4(part.transform2)
    try:
        trail.step('parameters: block on OP1_X and OP1_Y')
        _set_params(design, 'op1', shift)
        z = design.userParameters.itemByName(moves.param_names('op1')[2])
        for tag, dim in block_dims(stock.component):
            dim.expression = moves.block_formula(tag, along)
        for p, t in zip(_offsets(seat)[:2], along):
            p.expression = moves.formula(t)
        _recompute(design)
        want = X.mul(X.trans([moves.value(t, vals) for t in moves.stock_terms()[:2]] + [0.0]), was)
        check = S._check_moved([part], [want])
        if check != 'ok':
            raise RuntimeError('the part did not follow the block ({})'.format(check))
        if z is not None and (z.comment or '').startswith(moves.COMMENT):
            try:
                z.deleteMe()                           # from when this job was on a vise
            except Exception:
                pass
        return tuple(moves.value(t, vals) for t in along)
    except Exception:
        for tag, dim in block_dims(stock.component):
            dim.expression = moves.block_formula(tag)
        for p in _offsets(seat)[:2]:
            p.expression = '0 mm'
        _recompute(design)
        _drop_params(design, 'op1')
        raise


def _link_stock(design, vals):
    """OP 1: the stock (and the part in it) on parameters, from where it is now."""
    S = _s()
    stock = _top_occ(design, STOCK_NAME)
    was = S._m4(stock.transform2)
    try:
        _hang_stock(design, S, stock, was, vals)
    except Exception:
        S.unjoint_stock(design)                        # as it was before: fixed where it sat
        _unground(stock)
        stock.transform2 = _matrix(was)
        stock.isGrounded = True
        S._capture(design)
        raise


def _hang_stock(design, S, stock, was, vals):
    frame = X.mul(was, S.frames_of(stock)[nm.STOCK])
    terms = moves.stock_terms()
    back = X.trans([-moves.value(t, vals) for t in terms])
    for j in list(design.rootComponent.joints):
        if j.name == S._jname('op1', 'stock'):
            j.deleteMe()
    for things in (design.rootComponent.jointOrigins, design.rootComponent.sketches):
        for t in list(things):
            if t.name == S._tname('op1', 'stock'):
                t.deleteMe()
    S._joint(design, 'stock', stock, nm.STOCK, S._target(design, 'stock', X.mul(back, frame)), X.mul(back, was))
    _drive(_joint_of(design, 'op1'), moves.along(terms, [row[:3] for row in frame[:3]]))
    _recompute(design)
    check = S._check_moved([stock], [was])
    if check != 'ok':
        raise RuntimeError('the stock did not stay put ({})'.format(check))


def _link_stack(design, key, base_rot, follow_op1, vals):
    """Prep, OP 2 and later: the whole stack on one joint, from where it is now."""
    S = _s()
    group = S._group(design, create=False, key=key)
    pieces = _pieces(group)
    where = [S._m4(o.transform2) for o in pieces]
    _drop(design, key)
    _put(design, group, pieces, where)
    if len(pieces) > 1:
        col = adsk.core.ObjectCollection.create()
        for o in pieces:
            col.add(o)
        design.rootComponent.rigidGroups.add(col, False).name = S._jname(key, RIGID)
    for o in pieces:
        o.isGrounded = False
    # Any piece and any of its joint origins will do: the rest go with it.
    held, fm = next((o, j.name) for o in pieces for j in o.component.jointOrigins)
    at = S._m4(held.transform2)
    frame = X.mul(at, S.frames_of(held)[fm])
    terms = moves.stack_terms(key, base_rot, follow_op1)
    back = X.trans([-moves.value(t, vals) for t in terms])
    S._joint(design, MOVE, held, fm, S._target(design, MOVE, X.mul(back, frame), key), X.mul(back, at), key)
    _drive(_joint_of(design, key), moves.along(terms, [row[:3] for row in frame[:3]]))
    _recompute(design)
    _verify(S, pieces, where)


def _link(design, key, shift, base, follow, vals):
    label = 'Prep' if key == 'prep' else qo.name(qo.number(key))
    try:
        trail.step('parameters: linking {}'.format(key))
        _set_params(design, key, shift)
        if key == 'op1':
            _link_stock(design, vals)
        else:
            _link_stack(design, key, base, follow, vals)
        return []
    except Exception as ex:
        trail.step('parameters: {} not linked ({})'.format(key, ex))
        notes = ['⚠ {} can\'t be moved with parameters: {}. Use Adjust position in Orient Part.'.format(label, ex)]
        try:
            if key != 'op1':
                _ground_pieces(design, key)
        except Exception as ex2:
            notes.append('⚠ {} may be out of place ({}): press Undo and Build again.'.format(label, ex2))
        _drop_params(design, key)
        return notes


def link_one(design, key, shift, base, others):
    """Only this later op again (Soft Jaws); others: now() for the ops still linked."""
    return _link(design, key, shift, base, follow(design, 'op1' in others), moves.values(dict(others, **{key: shift})))


def link(design, shifts, bases, block=False):
    """Hang the ops on their parameters. shifts: {op key: (x, y, z) cm or None} for each op that can move;
    bases: {key: 3x3 turn of that op's machine axes into the job's} for Prep and OP 2 and later.
    block: OP 1 is a block on a dovetail fixture that place_block has already linked.
    An op that can't be linked is left grounded where it is. Returns notes for the message."""
    notes, vals = [], moves.values(shifts)
    op1 = follow(design, block)
    for key in [k for k in KEYS if k in shifts]:
        if key == 'op1' and block:
            continue
        bad = _link(design, key, shifts[key], bases.get(key), op1, vals)
        notes += bad
        if key == 'op1' and not bad:
            op1 = follow(design, True)
    for key in KEYS:
        if key not in shifts:
            _drop_params(design, key)
    return notes

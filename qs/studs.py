"""Add Studs: where the four zero-point stud holes go, and their sizes. No Fusion in here (see fusion_studs.py).

Each hole is a counterbore (it locates the stud) over a tapped hole, chamfered where it meets the face.
Points and directions are (x, y, z) in cm. Sizes are mm and degrees; depths are from the face.
"""

import math

from . import orient as om

KEY = 'stud_holes'                      # in the settings file: {pattern: sizes}, the shop's own defaults
PATTERNS = ('52', '96')

# (id, label, unit). 'thread' is text.
FIELDS = (('cbore_dia', 'Counterbore diameter', 'mm'), ('cbore_depth', 'Counterbore depth', 'mm'),
          ('thread', 'Thread', None), ('tap_dia', 'Tap drill', 'mm'),
          ('thread_depth', 'Thread depth', 'mm'), ('hole_depth', 'Hole depth', 'mm'),
          ('tip_angle', 'Drill point angle', 'deg'), ('chamfer', 'Chamfer', 'mm'),
          ('thread_chamfer_dia', 'Thread chamfer diameter', 'mm'))

# For Lang studs.
STANDARD = {
    '52': {'cbore_dia': 12.025, 'cbore_depth': 6.0, 'thread': 'M8x1.25', 'tap_dia': 6.8, 'thread_depth': 18.0,
           'hole_depth': 20.0, 'tip_angle': 140.0, 'chamfer': 0.7, 'thread_chamfer_dia': 8.5},
    '96': {'cbore_dia': 16.025, 'cbore_depth': 6.0, 'thread': 'M10x1.5', 'tap_dia': 8.5, 'thread_depth': 22.0,
           'hole_depth': 24.0, 'tip_angle': 140.0, 'chamfer': 0.7, 'thread_chamfer_dia': 10.5},
}


class StudError(ValueError):
    pass


def sizes(cfg, pattern):
    """The sizes the boxes start with: the saved ones, and the standard one for any that is missing or damaged."""
    out = dict(STANDARD[pattern])
    every = (cfg or {}).get(KEY)
    mine = every.get(pattern) if isinstance(every, dict) else None
    for k, v in (mine.items() if isinstance(mine, dict) else ()):
        if k == 'thread':
            if isinstance(v, str) and v.strip():
                out[k] = v.strip()
        elif k in out and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0:
            out[k] = float(v)
    return out


def save(cfg, pattern, spec):
    """cfg with these as the pattern's defaults. The other pattern's stay."""
    old = cfg.get(KEY) if isinstance(cfg.get(KEY), dict) else {}
    return dict(cfg, **{KEY: dict(old, **{pattern: {k: spec[k] for k, _, _ in FIELDS}})})


def problems(s):
    """What stops these sizes from being cut, one line each."""
    p = []
    if not s['thread']:
        p.append('Enter the thread, for example M8x1.25.')
    if not 0 < s['tap_dia'] < s['cbore_dia']:
        p.append('The counterbore has to be wider than the tap drill.')
    if s['cbore_depth'] <= 0:
        p.append('The counterbore needs a depth.')
    if not s['cbore_depth'] < s['thread_depth'] <= s['hole_depth']:
        p.append('The thread has to end below the counterbore, and no deeper than the hole.')
    if not 0 < s['tip_angle'] < 180:
        p.append('The drill point angle has to be between 0 and 180 degrees.')
    if s['chamfer'] < 0 or s['chamfer'] * 2 >= s['cbore_dia']:
        p.append('The chamfer is too big for the counterbore.')
    t = s['thread_chamfer_dia']
    if t and not s['tap_dia'] < t < s['cbore_dia']:
        p.append('The thread chamfer has to be between the tap drill and the counterbore (0 for none).')
    return p


def side(x_dir, normal, degrees=0.0):
    """The way the pattern's sides run: x_dir laid flat on the face, turned counter-clockwise looking at the face."""
    n = om.unit(normal)
    x = om.sub(x_dir, om.scale(n, om.dot(x_dir, n)))
    if om.length(x) < 1e-6:
        raise StudError('X along points straight into the face. Pick an edge that lies along it.')
    x, a = om.unit(x), math.radians(degrees)
    return om.sub(om.scale(x, math.cos(a)), om.scale(om.cross(n, x), -math.sin(a)))


def corners(center, normal, x, pattern):
    """The four hole centers. x: from side()."""
    y, h = om.cross(om.unit(normal), x), int(pattern) / 20.0          # half a side, in cm
    return [tuple(c + sx * h * a + sy * h * b for c, a, b in zip(center, x, y))
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]

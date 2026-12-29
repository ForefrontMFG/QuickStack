"""Keeps Fusion's own Save from uploading a job that stays on this computer: the save is cancelled and
the job is exported to the local jobs folder instead. Other designs save as usual.

The property that cancels a save is `isOperationCancelled`. Fusion's help for documentSaving says
`isSaveCanceled`, which doesn't exist: setting it does nothing and the file uploads."""

import traceback

import adsk.core
import adsk.fusion

from . import config_file, trail

EVENT_ID = 'QuickStack_LocalSave'
REASON = 'This QuickStack job stays on this computer, so it was not saved to the cloud.'
_handlers = []
_waiting = []                    # documents whose save was cancelled, still to export


def _design(doc):
    return adsk.fusion.Design.cast(doc.products.itemByProductType('DesignProductType')) if doc else None


def keep_off_cloud(design):
    """True when this design is a job made to stay on this computer and must not be saved to the cloud."""
    from . import fusion_job as J
    marked = any(design.attributes.itemByName(J.ATTR, n) is not None for n in (J.LOCAL_ATTR, 'export_name'))
    if not marked:
        return False
    try:
        return J.where_to_save(design)[0] != config_file.CLOUD
    except Exception:
        trail.step('Save: could not tell where the job goes, so not to the cloud\n' + traceback.format_exc())
        return True


class _Saving(adsk.core.DocumentEventHandler):
    def notify(self, args):
        app = adsk.core.Application.get()
        try:
            doc = args.document or app.activeDocument
            design = _design(doc)
            if design is None or not keep_off_cloud(design):
                return
        except Exception:
            trail.step('Save: could not check this design\n' + traceback.format_exc())
            return
        try:
            args.isOperationCancelled = True
            if not args.isOperationCancelled:
                raise RuntimeError('Fusion did not accept the cancel')
        except Exception:
            trail.step('Save: could NOT be stopped\n' + traceback.format_exc())
            app.userInterface.messageBox(
                '⚠ QuickStack could not stop this save. The job is meant to stay on this computer, but Fusion '
                'may be uploading it now.', 'QuickStack')
            return
        try:
            args.cancelReason = REASON
        except Exception:
            pass
        trail.step('Save: kept off the cloud')
        # Export once Fusion has finished with the cancelled save, not from inside it.
        if not any(d == doc for d in _waiting):
            _waiting.append(doc)
        app.fireCustomEvent(EVENT_ID, '')


def export_waiting():
    """Export every job whose save was cancelled. Returns what to tell the user, one text per job."""
    from .fusion_job import _save
    out = []
    while _waiting:
        doc = _waiting.pop(0)
        try:
            design = _design(doc) if doc.isValid else None
            # Asked again: the settings could have changed, and _save may only export here.
            if design is None or not keep_off_cloud(design):
                out.append('⚠ The job was not exported. Export it yourself (File > Export, .f3d).')
            else:
                out.append(_save(design, 'QuickStack: local save').strip())
        except Exception:
            trail.step('Save: export failed\n' + traceback.format_exc())
            out.append('⚠ The job was not exported. Export it yourself (File > Export, .f3d).')
    return out


class _Export(adsk.core.CustomEventHandler):
    def notify(self, args):
        said = export_waiting()
        if said:
            adsk.core.Application.get().userInterface.messageBox(
                'This job stays on this computer, so Fusion\'s Save did not send it to the cloud.\n\n{}\n\n'
                'When you close it, choose Don\'t Save.'.format('\n\n'.join(said)), 'QuickStack')


def start():
    stop()
    app = adsk.core.Application.get()
    event = app.registerCustomEvent(EVENT_ID)
    for ev, h in ((event, _Export()), (app.documentSaving, _Saving())):
        ev.add(h)
        _handlers.append((ev, h))


def stop():
    app = adsk.core.Application.get()
    for ev, h in _handlers:
        try:
            ev.remove(h)
        except Exception:
            pass
    _handlers.clear()
    _waiting.clear()
    try:
        app.unregisterCustomEvent(EVENT_ID)
    except Exception:
        pass

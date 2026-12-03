"""Opt-in, bounded TextEdit-only entry around the unchanged Trace V2 producer.

Default/status reads permission facts only. Capture requires an explicit run, a
fresh private session, screen+AX access, and paused/absent legacy capture. No
input tap, browser automation, model inference, or automatic background start.
"""
import argparse
import hashlib
import json
import math
import os
import re
import runpy
import sqlite3
import subprocess
import sys
from pathlib import Path

PRODUCER_REVISION = 'c612be79c3dd25294192bf867cba6e1918705875'
PILOT_ROOT = Path.home() / 'Library/Application Support/Trace/V2-Pilot'
ALLOWED_APP = 'com.apple.TextEdit'
SESSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z')


def worker_target(argv):
    if argv[:1] != ['-m']:
        return None
    if len(argv) < 2 or argv[1] != 'trace_v2.macos.ocr_worker':
        raise ValueError('Only the fixed V2 OCR worker may use module dispatch')
    return argv[1]


def permission_facts():
    from trace_v2.macos.permissions import report
    return report()


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def legacy_idle(roots=None, alive=_alive):
    if roots is None:
        support = Path.home() / 'Library/Application Support'
        roots = [support / 'LMemM/data', support / 'Trace/data']
    for root in roots:
        for name in ('.lmemm.pid', '.trace.pid'):
            pidfile = Path(root) / name
            if not pidfile.exists() and not pidfile.is_symlink():
                continue
            try:
                if pidfile.is_symlink():
                    return False
                pid = int(pidfile.read_text().strip())
                if pid <= 1:
                    return False
                if not alive(pid):
                    continue
                statusfile = pidfile.with_suffix('.status.json')
                if statusfile.is_symlink():
                    return False
                status = json.loads(statusfile.read_text())
                if status.get('pid') != pid or status.get('paused') is not True:
                    return False
            except (OSError, ValueError, TypeError):
                return False
    return True


def _ready(facts, idle):
    return (facts.get('screen_recording') is True and
            facts.get('accessibility') is True and idle is True)


def prepare_session(session, duration, facts, idle, *, root=None):
    if not SESSION.fullmatch(session) or not math.isfinite(duration) or not 10 <= duration <= 300:
        raise ValueError('Use a simple new session name and a duration of 10 to 300 seconds')
    if not _ready(facts, idle):
        raise PermissionError('Screen Recording and Accessibility must be enabled; pause legacy Trace first')
    root = Path(root) if root is not None else PILOT_ROOT
    if root.is_symlink() or root.parent.is_symlink():
        raise ValueError('Pilot data root must not be a symlink')
    if root.exists() and (root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077):
        raise PermissionError('Pilot root must be owned by this user and private (0700)')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = root / session
    target.mkdir(mode=0o700)  # exclusive: never resume/reuse or follow a session symlink
    return target


class _RestrictedReader:
    def __init__(self, reader, owner):
        self.reader, self.owner = reader, owner
        self.version = reader.version

    def read(self, *args):
        self.owner._ensure_allowed(args[-1])
        return self.reader.read(*args)


    def close(self):
        close = getattr(self.reader, 'close', None)
        if close is not None:
            close()

    def stats(self):
        probe = getattr(self.reader, 'stats', None)
        return probe() if probe is not None else None


class RestrictedSources:
    """A capture boundary; does not change the producer's gates or evidence schema."""
    def __init__(self, source, front, facts=permission_facts, idle=legacy_idle):
        self.source, self.front, self.facts, self.idle = source, front, facts, idle
        self.capture_version = source.capture_version
        self.ocr = _RestrictedReader(source.ocr, self)
        self.accessibility = _RestrictedReader(source.accessibility, self)
        self._context = None
        self.screenshot_scope = 'front_app'

    @property
    def screenshot_scope(self):
        return 'front_app'

    @screenshot_scope.setter
    def screenshot_scope(self, value):
        if value != 'front_app':
            raise ValueError('Pilot capture cannot widen beyond front_app')
        self.source.screenshot_scope = value

    def _ensure_allowed(self, context=None):
        if not _ready(self.facts(), self.idle()):
            raise PermissionError('Pilot permissions or legacy pause changed')
        front = self.front()
        if front.get('bundle_id') != ALLOWED_APP or not front.get('pid'):
            raise PermissionError('Pilot only records TextEdit')
        if context is not None:
            app = context.application or {}
            if app.get('bundle_id') != ALLOWED_APP or app.get('pid') != front['pid']:
                raise PermissionError('Foreground changed during capture')
        return front

    def context(self):
        from trace_v2.observations import Context
        self._context = None
        try:
            first = self._ensure_allowed()
            context = self.source.context()
            self._ensure_allowed(context)
            if context.application.get('pid') != first['pid']:
                raise PermissionError('Foreground changed during metadata read')
            self._context = context
            return context
        except Exception:
            # No disallowed app/window metadata is retained, even if lookup raced.
            return Context({}, {}, {}, error_code='PilotCaptureBlocked')

    def secure_input(self):
        return self.source.secure_input()

    def screenshot(self):
        if self._context is None:
            raise PermissionError('No permitted capture context')
        self._ensure_allowed(self._context)
        return self.source.screenshot()


def pilot_parts(store, ocr=None):
    from trace_v2.run import macos_parts
    from trace_v2.macos.context import ContextSource
    from trace_v2.macos import windows
    source, _tap, warmup, report, notifications, front = macos_parts(store, ocr=ocr)
    # Browser automation and all input-event capture are deliberately disabled.
    source._context = ContextSource(browser_state=lambda bundle: {})
    restricted = RestrictedSources(source, windows.frontmost_application)
    return restricted, None, warmup, report, notifications, front


def inspect_session(directory):
    """Count-only, read-only summary; raw evidence remains in the V2 store."""
    dbfile = Path(directory) / 'observations.sqlite3'
    with sqlite3.connect(f'{dbfile.as_uri()}?mode=ro', uri=True) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        counts = {table: db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                  for table in ('observations', 'extractions', 'interaction_events', 'moments', 'moment_revisions')
                  if table in tables}
        readers = [list(row) for row in db.execute(
            'SELECT reader,status,count(*) FROM extractions GROUP BY reader,status')]
        screenshots = [list(row) for row in db.execute(
            'SELECT status,count(*) FROM screenshots GROUP BY status')]
    return {'counts': counts, 'readers': readers, 'screenshots': screenshots}


def verify_sources(bundle):
    resources = Path(bundle) / 'Contents/Resources'
    manifest = json.loads((resources / 'v2-pilot-build.json').read_text())
    if manifest.get('producer_revision') != PRODUCER_REVISION:
        raise ValueError('Pilot producer revision differs from the pinned engine')
    files = {}
    for path in sorted((resources / 'trace_v2').rglob('*')):
        if '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        if path.is_symlink():
            raise ValueError('Packaged producer source contains a symlink')
        if path.is_file():
            files[str(path.relative_to(resources / 'trace_v2'))] = hashlib.sha256(path.read_bytes()).hexdigest()
    if not files or files != manifest['engine_sha256']:
        raise ValueError('Packaged V2 source differs from its build manifest')
    entry = resources / 'scripts/v2_capture_pilot.py'
    if entry.is_symlink() or hashlib.sha256(entry.read_bytes()).hexdigest() != manifest['pilot_entry_sha256']:
        raise ValueError('Pilot entry differs from its build manifest')
    return True


def run_capture(session, duration):
    resources = Path(__file__).resolve().parents[1]
    bundle = resources.parent.parent
    verify_sources(bundle)
    if getattr(sys, 'frozen', False):
        subprocess.run(['codesign', '--verify', '--deep', '--strict', str(bundle)], check=True)
    facts, idle = permission_facts(), legacy_idle()
    directory = prepare_session(session, duration, facts, idle)
    from trace_v2.run import main as producer_main
    manifest = {'producer_revision': PRODUCER_REVISION, 'allowed_apps': [ALLOWED_APP],
                'input_events': False, 'browser_automation': False, 'network_inference': False,
                'duration_s': duration, 'screenshot_scope': 'front_app', 'permissions_at_start': facts}
    provenance = Path(__file__).resolve().parents[1] / 'v2-pilot-build.json'
    if provenance.is_file():
        manifest['build'] = json.loads(provenance.read_text())
    (directory / 'pilot-session.json').write_text(json.dumps(manifest, indent=2))
    result = producer_main(['--data-dir', str(directory), '--duration', str(duration),
                           '--interval', '3', '--stats-every', '3', '--structure', '--moments'], parts=pilot_parts)
    summary = inspect_session(directory)
    summary['exit_code'] = result
    (directory / 'pilot-outcome.json').write_text(json.dumps(summary, indent=2))
    return result, {'session': session, **summary}


def request_access(kind):
    if kind == 'screen':
        import Quartz
        Quartz.CGRequestScreenCaptureAccess()
    else:
        import ApplicationServices as AS
        AS.AXIsProcessTrustedWithOptions({AS.kAXTrustedCheckOptionPrompt: True})


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    target = worker_target(argv)
    if target:
        sys.argv = [target, *argv[2:]]
        runpy.run_module(target, run_name='__main__')
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command')
    sub.add_parser('status')
    capture = sub.add_parser('run')
    capture.add_argument('--session', required=True)
    capture.add_argument('--duration', type=float, default=180)
    access = sub.add_parser('request-access')
    access.add_argument('kind', choices=('screen', 'accessibility'))
    args = parser.parse_args(argv)
    os.umask(0o077)
    if args.command == 'run':
        code, report = run_capture(args.session, args.duration)
    else:
        if args.command == 'request-access':
            request_access(args.kind)
        code = 0
        report = {'state': 'idle', 'producer_revision': PRODUCER_REVISION,
                  'permissions': permission_facts(), 'legacy_idle': legacy_idle(),
                  'allowed_apps': [ALLOWED_APP], 'input_events': False}
    print(json.dumps(report, indent=2), flush=True)
    if not argv:
        from AppKit import NSAlert
        alert = NSAlert.alloc().init()
        alert.setMessageText_('Trace V2 Capture is idle')
        alert.setInformativeText_('No recording has started. TextEdit-only sessions must be started explicitly.\n'
                                 + json.dumps(report['permissions'], indent=2))
        alert.addButtonWithTitle_('Close')
        alert.runModal()
    return code


if __name__ == '__main__':
    raise SystemExit(main())

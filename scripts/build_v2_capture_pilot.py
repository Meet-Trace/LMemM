"""Build a separate signed V2 pilot utility from a verified standalone runtime.

Does not run capture, grant permissions, install launch agents, replace apps, or
modify the donor runtime. Keep generated bundles and evidence out of Git.
"""
import argparse
import io
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

PRODUCER = 'c612be79c3dd25294192bf867cba6e1918705875'
IDENTIFIER = 'com.meettrace.v2.capture-pilot'
ENTRY = '''import os, sys
resources = os.environ.get('RESOURCEPATH', os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [resources, os.path.join(resources, 'scripts')]
os.chdir(resources)
from v2_capture_pilot import main
raise SystemExit(main())
'''


def _engine_files(root):
    found = {}
    for path in sorted((root / 'trace_v2').rglob('*')):
        if '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        if path.is_symlink():
            raise ValueError('Producer source may not contain symlinks')
        if path.is_file():
            found[str(path.relative_to(root / 'trace_v2'))] = hashlib.sha256(path.read_bytes()).hexdigest()
    if '__init__.py' not in found:
        raise ValueError('Missing V2 producer package')
    return found


def verify_producer(source):
    archive = subprocess.check_output(['git', 'archive', PRODUCER, 'trace_v2'], cwd=source)
    expected = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
        for member in tree:
            if member.isfile():
                name = str(Path(member.name).relative_to('trace_v2'))
                expected[name] = hashlib.sha256(tree.extractfile(member).read()).hexdigest()
            elif member.issym() or member.islnk():
                raise ValueError('Pinned producer must not contain links')
    if _engine_files(Path(source)) != expected:
        raise ValueError('Working V2 source differs from the exact pinned Git tree')
    return True


def stage_bundle(runtime, source, output, *, source_revision):
    runtime, source, output = Path(runtime), Path(source), Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError('Refusing to replace an existing pilot bundle')
    resources = runtime / 'Contents/Resources'
    if not (resources / 'standalone.json').is_file() or not (resources / 'app_main.py').is_file():
        raise ValueError('A standalone Trace runtime is required')
    if (resources / 'trace_v2').exists():
        raise ValueError('Runtime unexpectedly already contains a V2 producer')
    files = _engine_files(source)  # validate before creating any destination
    entry = source / 'scripts/v2_capture_pilot.py'
    if not entry.is_file() or entry.is_symlink():
        raise ValueError('Missing pilot entry point')
    shutil.copytree(runtime, output, symlinks=True)
    target = output / 'Contents/Resources'
    shutil.copytree(source / 'trace_v2', target / 'trace_v2',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (target / 'scripts').mkdir(exist_ok=True)
    shutil.copy2(entry, target / 'scripts/v2_capture_pilot.py')
    (target / 'app_main.py').write_text(ENTRY)
    manifest = {'producer_revision': PRODUCER, 'source_revision': source_revision,
                'engine_sha256': files,
                'pilot_entry_sha256': hashlib.sha256(entry.read_bytes()).hexdigest(),
                'bundle_identifier': IDENTIFIER}
    (target / 'v2-pilot-build.json').write_text(json.dumps(manifest, indent=2, sort_keys=True))
    plist = output / 'Contents/Info.plist'
    info = plistlib.loads(plist.read_bytes())
    info.update(CFBundleIdentifier=IDENTIFIER, CFBundleName='Trace V2 Capture',
                CFBundleDisplayName='Trace V2 Capture', CFBundleVersion='0.0.1')
    # The pilot does not use the microphone, speech recognition, or browser automation.
    for key in ('NSMicrophoneUsageDescription', 'NSSpeechRecognitionUsageDescription', 'NSAppleEventsUsageDescription'):
        info.pop(key, None)
    plist.write_bytes(plistlib.dumps(info))
    verify_sources(output)
    return output


def verify_sources(bundle):
    from v2_capture_pilot import verify_sources as verify
    return verify(bundle)


def signing_identity():
    explicit = os.environ.get('TRACE_SIGN_IDENTITY')
    if explicit == '-':
        raise ValueError('An installed pilot requires a persistent signer, not ad-hoc signing')
    if explicit:
        return explicit
    result = subprocess.run(['security', 'find-identity', '-v', '-p', 'codesigning'],
                            capture_output=True, text=True, check=True)
    match = re.search(r'\b([0-9A-Fa-f]{40}) "Trace Local Development"', result.stdout)
    if not match:
        raise ValueError('Set TRACE_SIGN_IDENTITY or create the persistent local Trace signer')
    return match.group(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    source = Path(__file__).resolve().parents[1]
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError('Refusing to replace an existing pilot bundle')
    identity = signing_identity()
    subprocess.run(['codesign', '--verify', '--deep', '--strict', str(args.runtime)], check=True)
    verify_producer(source)
    # V2 engine remains the producer's exact committed tree; pilot code lives separately.
    for command in (['git', 'diff', '--exit-code', PRODUCER, 'HEAD', '--', 'trace_v2'],
                    ['git', 'diff', '--exit-code', '--', 'trace_v2']):
        subprocess.run(command, cwd=source, check=True, stdout=subprocess.DEVNULL)
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip()
    staging = args.output.with_name(args.output.name + '.building')
    result = stage_bundle(args.runtime, source, staging, source_revision=revision)
    subprocess.run(['codesign', '--force', '--deep', '--sign', identity, str(result)], check=True)
    subprocess.run(['codesign', '--verify', '--deep', '--strict', str(result)], check=True)
    requirement = subprocess.run(['codesign', '-d', '-r-', str(result)], capture_output=True, text=True, check=True)
    if 'cdhash ' in requirement.stderr + requirement.stdout:
        raise ValueError('Pilot signing identity is bound to a build hash')
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError('Pilot destination appeared during build; staged bundle preserved')
    result.rename(args.output)
    result = args.output
    print(json.dumps({'bundle': str(result.resolve()), 'source_revision': revision,
                      'producer_revision': PRODUCER, 'identifier': IDENTIFIER, 'signer': identity}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

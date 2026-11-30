"""Local original opening uses a service-authorized root, never a source-supplied root."""
from pathlib import Path


def local_original(source):
    if not source.get('can_open_file') or not source.get('workspace_root'):
        raise ValueError('Original unavailable')
    try:
        root=Path(source['workspace_root']).resolve(strict=True)
        path=Path(source['locator']).resolve(strict=True)
        if not root.is_dir() or not path.is_file() or not path.is_relative_to(root):
            raise ValueError('Original unavailable')
        return path
    except (OSError,RuntimeError,KeyError,TypeError) as error:
        raise ValueError('Original unavailable') from error

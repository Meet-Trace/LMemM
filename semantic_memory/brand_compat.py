"""Read legacy installation identities without changing retained user data."""
import os
from pathlib import Path

def env(name,default=None):
    if name in os.environ:return os.environ[name]
    return os.environ.get(name.replace('TRACE_','LMEMM_',1),default)

def inherit_environment():
    for key,value in list(os.environ.items()):
        if key.startswith('LMEMM_'):os.environ.setdefault('TRACE_'+key[6:],value)

def installed_data_dir(home=None):
    support=Path(home or Path.home())/'Library/Application Support'
    legacy=support/'LMemM/data'
    # Existing installs keep one authority. No silent copy, reset or split store.
    return str(legacy if legacy.exists() else support/'Trace/data')

def pid_path(directory):
    directory=Path(directory);legacy=directory/'.lmemm.pid'
    return str(legacy if legacy.exists() else directory/'.trace.pid')

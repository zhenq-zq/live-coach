"""Run a python module of ours with no network, no reads of the home folder outside the project,
and writes only inside one work directory. Used for everything that loads a third-party model."""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def command(script, work, *args):
    """The sandboxed command line and environment; scratch files go to WORK/tmp."""
    work = os.path.realpath(work)
    home = os.path.join(work, 'tmp')
    os.makedirs(home, exist_ok=True)
    env = {'PATH': '/usr/bin:/bin', 'HOME': home, 'TMPDIR': home, 'NUMBA_CACHE_DIR': home,
           'LANG': 'en_US.UTF-8', 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
           'MODELSCOPE_CACHE': os.path.join(home, 'modelscope'), 'PYTHONDONTWRITEBYTECODE': '1', 'KMP_WARNINGS': '0'}
    cmd = ['/usr/bin/sandbox-exec', '-D', f'PROJECT={ROOT}', '-D', f'WORK={work}',
           '-D', f'PYHOME={os.path.realpath(sys.base_prefix)}', '-f', os.path.join(ROOT, 'coach', 'asr.sb'),
           sys.executable, script, *args]
    return cmd, env, home


def run(script, work, *args):
    cmd, env, home = command(script, work, *args)
    try:
        subprocess.run(cmd, check=True, env=env, cwd=home)
    finally:
        shutil.rmtree(home, ignore_errors=True)  # WORK/tmp: only our wav copies and caches

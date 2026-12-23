"""Install a Chroma-compatible SQLite provider in this venv only, if needed."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import sysconfig

MARKER='# PEL virtual-environment SQLite compatibility\n'
CONTENT=MARKER+'''import sys
import sqlite3
if sqlite3.sqlite_version_info < (3, 35, 0):
    import pysqlite3
    sys.modules['sqlite3'] = pysqlite3
'''


def enable():
    if sqlite3.sqlite_version_info >= (3,35,0):
        return dict(changed=False,sqlite_version=sqlite3.sqlite_version)
    if sys.prefix==sys.base_prefix:
        raise RuntimeError('Run using the project virtual environment')
    if not sys.platform.startswith('linux'):
        raise RuntimeError('Binary SQLite compatibility is intended for Linux')
    path=Path(sysconfig.get_path('purelib'))/'sitecustomize.py'
    if not path.resolve().is_relative_to(Path(sys.prefix).resolve()):
        raise RuntimeError('Customization must stay inside this virtual environment')
    if path.exists() and path.read_text(encoding='utf-8')!=CONTENT:
        raise RuntimeError('Existing sitecustomize.py is preserved; review before combining')
    subprocess.run([sys.executable,'-m','pip','install','pysqlite3-binary==0.5.4.post2'],check=True)
    import pysqlite3
    if pysqlite3.sqlite_version_info < (3,35,0):
        raise RuntimeError('Installed provider is still too old')
    path.write_text(CONTENT,encoding='utf-8')
    subprocess.run([sys.executable,'-c','import sqlite3, chromadb; assert sqlite3.sqlite_version_info >= (3,35,0); print(sqlite3.sqlite_version)'],check=True)
    return dict(changed=True,sqlite_version=pysqlite3.sqlite_version,scope='project virtual environment only')


if __name__=='__main__':
    print(json.dumps(enable()))

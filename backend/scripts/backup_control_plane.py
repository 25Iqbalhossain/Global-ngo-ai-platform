"""Offline administrative SQLite backup, no credentials printed. Keep output encrypted and access restricted."""
import argparse
import os
import sqlite3
from pathlib import Path

def backup(source: Path, target: Path):
    source=source.resolve(); target=target.resolve()
    if not source.is_file() or target.exists():
        raise ValueError('source must exist and target must not exist')
    fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    try:
        with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as src, sqlite3.connect(target) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise RuntimeError('backup integrity check failed')
    except BaseException:
        target.unlink(missing_ok=True); raise
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('source',type=Path);p.add_argument('target',type=Path);a=p.parse_args();backup(a.source,a.target)

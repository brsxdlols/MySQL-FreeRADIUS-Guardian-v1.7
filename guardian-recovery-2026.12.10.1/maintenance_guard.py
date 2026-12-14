"""Shared, non-inheritable action lease compatible with RADACCT Integrity."""
import os, stat, fcntl
from pathlib import Path

ACTION_LOCK='/run/mkauth-guardian-action.lock'

def maintenance_running(procroot=None):
    procroot=Path('/proc') if procroot is None else Path(procroot)
    scripts={b'/opt/mk-auth/scripts/backup.php',b'/opt/mk-auth/update/upgradebd.php'}
    executables={'/usr/sbin/logrotate','/sbin/logrotate','/usr/bin/mysqldump','/usr/bin/mariadb-dump'}
    for process in procroot.glob('[0-9]*'):
        try:
            with (process/'cmdline').open('rb') as stream:args=stream.read(65536).split(b'\0')
            if scripts.intersection(args):return True
            if os.readlink(str(process/'exe')) in executables:return True
        except OSError:pass
    return False

def action_handle(path=ACTION_LOCK):
    fd=os.open(str(path),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
            raise RuntimeError('Unsafe shared maintenance lock')
        os.set_inheritable(fd,False)
        return os.fdopen(fd,'a')
    except Exception:
        os.close(fd);raise

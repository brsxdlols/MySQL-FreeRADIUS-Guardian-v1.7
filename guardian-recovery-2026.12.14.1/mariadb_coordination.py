#!/usr/bin/env python3
"""Coordinate native checks and serialize MariaDB starts; never stop or signal."""
import fcntl,json,os,subprocess,sys,time
from maintenance_guard import action_handle
from pathlib import Path
LOG=Path('/var/log/mkauth-mariadb-coordination.log')
STATE=Path('/var/lib/mkauth-guardian-recovery/state.json')
GLOBAL_LOCK='/var/run/mkauth-guardian-global-recovery.lock'
START_LOCK='/var/run/mkauth-mariadb-start.lock'
def log(event,**fields):
    with LOG.open('a') as f:
        os.chmod(str(LOG),0o600)
        f.write(json.dumps(dict(at=time.time(),event=event,**fields))+'\n')
def processes():
    found=[]
    for p in Path('/proc').glob('[0-9]*'):
        try:
            if p.joinpath('comm').read_text().strip() not in ('mysqld','mariadbd','mysqld_safe'):continue
            st=p.joinpath('stat').read_text().rsplit(')',1)[1].split()
            if st[0]!='Z':found.append(int(p.name))
        except OSError:pass
    return found
def run(mode):
    if mode not in ('native','start'):raise RuntimeError('Unknown mode')
    lockpath=GLOBAL_LOCK if mode=='native' else START_LOCK
    with open(lockpath,'a') as lock, action_handle() as action:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            log('busy',mode=mode);return 0 if mode=='native' else 1
        if mode=='native':
            try:fcntl.flock(action,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:log('native_skipped_maintenance');return 0
            state=json.loads(STATE.read_text()) if STATE.exists() else {}
            phase=state.get('recovery',{}).get('phase')
            if phase and phase!='done':
                log('native_skipped_recovery',phase=phase);return 0
            # The former PHP health routine can restart services independently.
            # Coordinate a start-only path instead; never invoke it on a live DB.
            log('native_start_only_check')
            return run('start')
        found=processes()
        log('start_checked',existing_pids=found,parent=os.getppid())
        if found:
            # A live daemon may still be initializing. Never use ping failure to start another.
            log('start_suppressed_existing_process',pids=found)
            return 0
        try:listeners=subprocess.check_output(['ss','-H','-ln'],timeout=3).decode()
        except Exception:
            log('start_refused_socket_check_unavailable');return 1
        if any(field.rsplit(':',1)[-1]=='3306' for row in listeners.splitlines() for field in row.split()) or any(path in listeners for path in ['/run/mysqld/mysqld.sock','/var/run/mysqld/mysqld.sock']):
            log('start_refused_existing_listener');return 1
        env=dict(os.environ,MKAUTH_START_GATE_ACTIVE='1')
        result=subprocess.call(['/etc/init.d/mysql','start'],env=env,close_fds=True)
        log('start_end',code=result);return result
if __name__=='__main__':
    try:raise SystemExit(run(sys.argv[1]))
    except Exception as e:
        try:log('coordination_error',type=type(e).__name__)
        except Exception:pass
        raise SystemExit(1)

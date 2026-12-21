#!/usr/bin/env python3
"""Install one normal-recovery coordinator. Reviewed hashes only; dry-run default."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time
from source_layouts import read_source,recognize,assert_source_unchanged
from legacy_migration import reviewed_legacy,read_legacy,active_legacy_processes,cron_updates
from guardian_safety import atomic_bytes,mysql_read
from installer_settings import parse_settings,validate
from exact_signal import supported as exact_signals_supported
from backup_timeout_install import automatic_plan as native_timeout_plan
from legacy_quiesce import Quiesce

HERE=Path(__file__).resolve().parent
DEST='/usr/local/lib/mkauth-guardian-recovery'
OLD=['/var/check_backup_freeradius.sh','/usr/local/sbin/mkauth_mysql_radius_guardian.sh','/usr/local/sbin/mkauth_backup_guardian.sh']
AUX='/usr/local/sbin/check_mariadb_freeradius_health.sh'
SHIM=('#!/bin/sh\n# Guardian Recovery 2026.10.24.2 — single coordinator\nexec /usr/bin/python3 '+DEST+'/guardian_controller.py\n').encode()
LOCKS=['/var/run/mkauth-guardian-recovery-install.lock','/run/mkauth-guardian-action.lock','/var/run/mkauth-guardian-global-recovery.lock','/var/run/check_backup_freeradius.lock','/var/run/mkauth_mysql_radius_guardian.lock','/var/run/mkauth_mysql_radius_guardian_v18.lock','/var/run/mkauth_backup_guardian.lock','/var/run/mkauth-limpeza.lock','/var/run/mkauth-native-backup-supervisor.lock']

def backup_plan(template,schedule):
    # Recovery updates must never install, replace or re-route a backup generator.
    return {'supervised':None,'blueprint':None,'schedule':schedule,'status':'preserved_not_managed'}


def review_sources(paths,supported,shim_hash,snapshots=None):
    existing=[Path(path).exists() or Path(path).is_symlink() for path in paths]
    single=existing==[True,False,False]
    for index,path in enumerate(paths):
        if not existing[index]:
            if snapshots is not None:snapshots[str(path)]=None
            continue
        target=Path(path)
        if not target.is_file() or target.is_symlink():raise RuntimeError('Missing/symlink Guardian '+str(path))
        data=read_source(target);digest=hashlib.sha256(data).hexdigest()
        legacy=reviewed_legacy(data) if index==0 else None
        if digest not in supported[str(path)]+[shim_hash] and legacy is None:
            layout=recognize(str(path),data)
            if layout is None:raise RuntimeError('Script personalizado ou layout ainda nao revisado: '+str(path)+' | SHA256 '+digest+' | nenhum script desconhecido foi executado ou substituido')
            print(json.dumps({'source_compatibility':'reviewed_layout','path':str(path),'layout':layout,'sha256':digest}))
        if legacy is not None:read_legacy(target)
        if snapshots is not None:snapshots[str(path)]=digest
    return 'legacy_single_monitor' if single else 'reviewed_guardians' if any(existing) else 'first_install'


def ensure_no_active_recovery(state_path=None):
    path=Path(state_path or '/var/lib/mkauth-guardian-recovery/state.json')
    if not path.exists():return
    if path.is_symlink() or not path.is_file() or path.stat().st_size>1048576:
        raise RuntimeError('Unsafe recovery state; manual review required')
    active=json.loads(path.read_text()).get('recovery') or {}
    if active.get('phase') not in (None,'done','manual'):
        raise BlockingIOError('Recovery in progress; installation deferred')
    command=active.get('command')
    if command:
        proc=Path('/proc')/str(int(command['pid']))/'stat'
        try:
            fields=proc.read_text().rsplit(')',1)[1].split()
            if fields[0]!='Z' and fields[19]==command['start']:
                raise BlockingIOError('Recovery command still running; installation deferred')
        except FileNotFoundError:pass


def inherited_only(path):
    info=os.stat(path);holders=[]
    for proc in Path('/proc').glob('[0-9]*'):
        if proc.name==str(os.getpid()):continue
        try:
            for fd in proc.joinpath('fd').iterdir():
                try:
                    current=fd.stat()
                    if (current.st_dev,current.st_ino)==(info.st_dev,info.st_ino):
                        holders.append(proc.joinpath('comm').read_text().strip());break
                except OSError:pass
        except OSError:pass
    return bool(holders) and set(holders).issubset({'mysqld','mariadbd','mysqld_safe','freeradius','radiusd','logger','cron'})

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--expected-provider',required=True);parser.add_argument('--apply',action='store_true');parser.add_argument('--enable-normal-recovery',action='store_true');parser.add_argument('--allow-sigkill-exact-mariadb',action='store_true');parser.add_argument('--allow-sigkill-exact-radius',action='store_true');parser.add_argument('--cancel-redundant-radius-ddl',action='store_true');parser.add_argument('--restart-database-on-persistent-queue',action='store_true');parser.add_argument('--local-config-file');parser.add_argument('--quiesce-reviewed-legacy',action='store_true');parser.add_argument('--limit-native-backup-10m',action='store_true');parser.add_argument('--preserve-custom-backup',action='store_true');parser.add_argument('--radius-term-only',action='store_true');parser.add_argument('--review-for-retry',action='store_true',help=argparse.SUPPRESS);args=parser.parse_args()
    if args.radius_term_only and args.allow_sigkill_exact_radius:raise RuntimeError('Politicas RADIUS conflitantes; nenhuma alteracao aplicada')
    if args.review_for_retry and (args.apply or not args.quiesce_reviewed_legacy):raise RuntimeError('Revisao de retomada exige pausa legada explicita e nao aplica o pacote')
    if args.limit_native_backup_10m and args.preserve_custom_backup:raise RuntimeError('Escolha limitar backup nativo OU preservar backup personalizado; nunca ambos')
    if os.geteuid()!=0:raise RuntimeError('root required')
    if not exact_signals_supported():raise RuntimeError('Kernel/arquitetura sem pidfd para sinais exatos; nenhuma alteracao aplicada. Requer Linux x86_64 com pidfd_open e pidfd_send_signal.')
    provider=mysql_read('SELECT nome FROM mkradius.sis_provedor LIMIT 1;').strip()
    if provider!=args.expected_provider:raise RuntimeError('Provider mismatch')
    datadir=mysql_read('SELECT @@datadir;').strip().rstrip('/')
    if datadir!='/var/lib/mysql':raise RuntimeError('Nonstandard datadir requires review')
    cnf=Path('/etc/default/check_backup_freeradius')
    candidate=None
    if cnf.is_symlink():raise RuntimeError('Local configuration symlink refused')
    if args.local_config_file:
        supplied=Path(args.local_config_file);info=supplied.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o077 or info.st_size>65536:raise RuntimeError('Setup data must be a private root-owned regular file')
        candidate=json.loads(supplied.read_text());validate(parse_settings(candidate['content']))
    if not cnf.is_file() and candidate is None:raise RuntimeError('Local configuration or private first-install setup required')
    supported=json.loads((HERE/'supported-source-hashes.json').read_text());shim_hash=hashlib.sha256(SHIM).hexdigest()
    source_profile=review_sources(OLD,supported,shim_hash)
    review_sources([AUX],supported,shim_hash)
    ensure_no_active_recovery()
    handles=[];quiesce=None
    try:
        if args.quiesce_reviewed_legacy and (args.apply or args.review_for_retry):
            handle=open(LOCKS[0],'a');handles.append(handle)
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            preview,count=cron_updates([Path('/etc/crontab')]+list(Path('/etc/cron.d').glob('*')),Path('/var/spool/cron/crontabs/root'))
            folder=Path('/root/mkauth-guardian-quiesce-backups')/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+str(os.getpid()))
            quiesce=Quiesce(preview,count,folder,active_legacy_processes)
            quiesce.pause()
            if count:print('Agendamentos legados revisados pausados temporariamente. Aguardando término natural; nenhum processo será encerrado.',flush=True)
            quiesce.drain()
        for path in LOCKS:
            if quiesce is not None and path==LOCKS[0]:continue
            handle=open(path,'a');handles.append(handle)
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                if path in {'/var/run/check_backup_freeradius.lock','/var/run/mkauth_mysql_radius_guardian.lock','/var/run/mkauth_mysql_radius_guardian_v18.lock','/var/run/mkauth_backup_guardian.lock','/var/run/mkauth-limpeza.lock'} and inherited_only(path):
                    print(json.dumps({'inherited_lock_preserved':path}));continue
                raise BlockingIOError('Lock ocupado: '+path)
        ensure_no_active_recovery()
        source_snapshots={}
        review_sources(OLD,supported,shim_hash,snapshots=source_snapshots);review_sources([AUX],supported,shim_hash,snapshots=source_snapshots)
        if candidate is not None:
            actual=hashlib.sha256(cnf.read_bytes()).hexdigest() if cnf.exists() else None
            if actual!=candidate['base_sha256']:raise RuntimeError('Local configuration changed during setup; refusing overwrite')
        if active_legacy_processes():raise BlockingIOError('Legacy monitor still active')
        if candidate is not None and candidate.get('legacy_source_sha256'):
            _,actual_legacy=read_legacy(OLD[0])
            if actual_legacy!=candidate['legacy_source_sha256']:raise RuntimeError('Legacy source changed during setup; no changes applied')
        if quiesce is not None:
            quiesce.verify();cron_changes,cron_count=quiesce.planned,quiesce.count
        else:
            cron_changes,cron_count=cron_updates([Path('/etc/crontab')]+list(Path('/etc/cron.d').glob('*')),Path('/var/spool/cron/crontabs/root'))
        plan={}
        for name in ['guardian_safety.py','source_layouts.py','reviewed-source-layouts.json','install_journal.py','lock_diagnostics.py','cgnat_patch.py','native_rollback.py','legacy_quiesce.py','logrotate_diagnostics.py','maintenance_guard.py','recovery_policy.py','recovery_core.py','radius_signals.py','incident_capture.py','notification_messages.py','exact_signal.py','ddl_guard.py','guardian_controller.py','install.py','backup_timeout_install.py','installer_settings.py','legacy_migration.py','supported-source-hashes.json']:
            file=HERE/name;plan[DEST+'/'+file.name]=(file.read_bytes(),0o600)
        template=Path('/var/lib/mkauth-guardian-recovery/native-template.json')
        backup=backup_plan(template,'')
        if args.preserve_custom_backup:backup['status']='custom_preserved_no_timeout'
        if args.limit_native_backup_10m:
            backup_changes,backup_status=native_timeout_plan(HERE)
            plan.update(backup_changes)
            backup['status']=backup_status
        if backup['supervised']:plan[str(template)]=(json.dumps(backup['blueprint'],indent=2).encode()+b'\n',0o600)
        for path in OLD+[AUX]:plan[path]=(SHIM,0o700)
        plan.update(cron_changes)
        plan['/usr/local/sbin/mkauth-guardian-diagnose-logs']=(('#!/bin/sh\nexec /usr/bin/python3 '+DEST+'/logrotate_diagnostics.py \"$@\"\n').encode(),0o700)
        plan['/etc/cron.d/mkauth-guardian-normal-recovery']=(('SHELL=/bin/sh\nPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n* * * * * root /usr/bin/python3 '+DEST+'/guardian_controller.py >/dev/null 2>&1\n* * * * * root sleep 30; /usr/bin/python3 '+DEST+'/guardian_controller.py >/dev/null 2>&1\n').encode(),0o644)
        source_settings=candidate['content'] if candidate is not None else cnf.read_text()
        cooldown_matches=re.findall(r'^\s*(?:export\s+)?COOLDOWN_SECONDS=(.*)$',source_settings,re.M)
        if len(cooldown_matches)>1:raise RuntimeError('Duplicate cooldown setting; manual review required')
        settings=Path('/etc/default/mkauth-guardian-normal-recovery.json')
        config=json.loads(settings.read_text()) if settings.exists() else {'enabled':False,'destructive_recovery':False}
        config.update(provider=provider,destructive_recovery=False)
        cooldown=config.get('cooldown_seconds',300)
        if cooldown_matches:
            parts=__import__('shlex').split(cooldown_matches[0],comments=True)
            if len(parts)!=1 or not parts[0].isdigit():raise RuntimeError('Invalid local cooldown; no shell executed')
            cooldown=int(parts[0])
        if not isinstance(cooldown,int) or isinstance(cooldown,bool) or not 180<=cooldown<=3600:
            raise RuntimeError('Cooldown must be between 180 and 3600 seconds')
        config['cooldown_seconds']=cooldown
        config['allow_sigkill_exact_mariadb']=False
        for flag in ['allow_sigkill_exact_radius','cancel_redundant_radius_ddl','restart_database_on_persistent_queue']:
            if getattr(args,flag):config[flag]=True
            config.setdefault(flag,False)
        config['restart_database_on_persistent_queue']=False
        config['automatic_database_stop']=False
        config['allow_sigkill_exact_radius']=not args.radius_term_only
        config['automatic_radius_sigkill']=not args.radius_term_only
        if args.restart_database_on_persistent_queue:
            print('Opção antiga de reinício do banco por fila: ignorada por segurança. MySQL ativo será preservado.',flush=True)
        if config['cancel_redundant_radius_ddl'] and mysql_read("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='information_schema' AND TABLE_NAME='PROCESSLIST' AND COLUMN_NAME='QUERY_ID';").strip()!='1':raise RuntimeError('Cancelamento exato requer QUERY_ID do MariaDB; nenhuma alteracao aplicada')
        if args.enable_normal_recovery:config['enabled']=True
        plan[str(settings)]=(json.dumps(config,indent=2).encode()+b'\n',0o600)
        original=candidate['content'] if candidate is not None else cnf.read_text();original=re.sub(r'(?m)^\s*(?:export\s+)?GUARDIAN_ALLOW_DESTRUCTIVE_RECOVERY=.*$','GUARDIAN_ALLOW_DESTRUCTIVE_RECOVERY=nao',original)
        if 'GUARDIAN_ALLOW_DESTRUCTIVE_RECOVERY=nao' not in original:original+='\nGUARDIAN_ALLOW_DESTRUCTIVE_RECOVERY=nao\n'
        plan[str(cnf)]=(original.encode(),0o600)
        plan['/etc/logrotate.d/mkauth-guardian-normal-recovery']=(b'/var/log/mkauth-guardian-normal-recovery.log {\n size 10M\n rotate 7\n missingok\n notifempty\n compress\n copytruncate\n}\n',0o644)
        changed={}
        for path,(content,mode) in plan.items():
            target=Path(path)
            if target.is_symlink():raise RuntimeError('Symlink target refused '+path)
            if path.endswith('.py'):compile(content,path,'exec')
            if content.startswith(b'#!/bin/sh'):subprocess.run(['bash','-n'],input=content,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            if not target.exists() or target.read_bytes()!=content or stat.S_IMODE(target.stat().st_mode)!=mode:changed[path]=(content,mode)
        print(json.dumps({'mode':'apply' if args.apply else 'dry-run','source_profile':source_profile,'legacy_cron_entries_migrated':cron_count,'normal_recovery':config['enabled'],'cooldown_seconds':config['cooldown_seconds'],'allow_sigkill_exact_mariadb':config['allow_sigkill_exact_mariadb'],'allow_sigkill_exact_radius':config['allow_sigkill_exact_radius'],'automatic_radius_sigkill':config['automatic_radius_sigkill'],'cancel_redundant_radius_ddl':config['cancel_redundant_radius_ddl'],'restart_database_on_persistent_queue':config['restart_database_on_persistent_queue'],'legacy_destructive_recovery':False,'backup_supervision':backup['supervised'],'backup_status':backup['status'],'changed_paths':sorted(changed)}))
        if not args.apply or not changed:return 0
        if cron_count and quiesce is None and not 10<=time.localtime().tm_sec<=40:
            print('BUSY: migracao de cron legada exige janela entre os segundos 10 e 40; repetir sem remover locks')
            raise BlockingIOError('Legacy cron scheduling boundary')
        if active_legacy_processes():raise BlockingIOError('Legacy monitor still active')
        # Disable reviewed legacy cron entries before replacing scripts; activate the coordinator last.
        coordinator=str(Path('/etc/cron.d/mkauth-guardian-normal-recovery'))
        ordered=[p for p in changed if p in cron_changes]+[p for p in changed if p not in cron_changes and p!=coordinator]+([coordinator] if coordinator in changed else [])
        changed={p:changed[p] for p in ordered}
        backup=Path('/root/mkauth-normal-recovery-backups')/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+str(os.getpid()))
        backup.mkdir(parents=True,mode=0o700);os.chmod(str(backup.parent),0o700)
        records=[]
        for path,(content,mode) in changed.items():
            target=Path(path);record={'path':path,'existed':target.exists(),'installed_sha256':hashlib.sha256(content).hexdigest()}
            if target.exists():
                info=target.stat();record.update(mode=stat.S_IMODE(info.st_mode),uid=info.st_uid,gid=info.st_gid,sha256=hashlib.sha256(target.read_bytes()).hexdigest())
                copy=backup/path.lstrip('/');copy.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                if quiesce is not None and path in quiesce.original:
                    atomic_bytes(copy,quiesce.original[path]);record['sha256']=hashlib.sha256(quiesce.original[path]).hexdigest()
                else:shutil.copyfile(str(target),str(copy))
                os.chmod(str(copy),0o600)
            records.append(record)
        atomic_bytes(backup/'manifest.json',json.dumps(records,indent=2).encode())
        installed=[]
        try:
            for path in ['/var/lib/mkauth-guardian-recovery','/var/lib/mkauth-guardian-safety']:
                Path(path).mkdir(mode=0o700,exist_ok=True);os.chmod(path,0o700)
            for path,(content,mode) in changed.items():
                if path in source_snapshots:assert_source_unchanged(Path(path),source_snapshots[path])
                if path not in cron_changes and active_legacy_processes():raise BlockingIOError('Legacy process started during migration')
                Path(path).parent.mkdir(mode=0o700,parents=True,exist_ok=True);atomic_bytes(path,content,mode);installed.append(path)
        except Exception:
            for record in reversed(records):
                if record['path'] not in installed:continue
                if record['existed']:
                    atomic_bytes(record['path'],(backup/record['path'].lstrip('/')).read_bytes(),record['mode']);os.chown(record['path'],record['uid'],record['gid'])
                else:os.unlink(record['path'])
            raise
        if quiesce is not None:quiesce.committed=True
        print(json.dumps({'status':'installed','backup':str(backup),'service_restarts_during_install':0}))
        return 0
    finally:
        try:
            if quiesce is not None:quiesce.finish()
        finally:
            for handle in reversed(handles):handle.close()

if __name__=='__main__':
    try:raise SystemExit(main())
    except BlockingIOError as error:print('BUSY: '+str(error)+'; locks preservados');raise SystemExit(3)
    except Exception as error:print(json.dumps({'status':'refused','type':type(error).__name__,'reason':str(error)}));raise SystemExit(2)

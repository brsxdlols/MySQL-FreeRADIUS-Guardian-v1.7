"""Explicit file-only rollback for a reviewed native coordination backup."""
import argparse,fcntl,hashlib,json,os
from pathlib import Path
from guardian_safety import atomic_bytes,mysql_read
from maintenance_guard import action_handle

ALLOWED={'/etc/init.d/mysql','/etc/cron.d/mysql','/usr/local/lib/mkauth-guardian-recovery/mariadb_coordination.py'}
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def review(root,parent='/root',destinations=None):
    root=Path(root)
    if root.is_symlink() or root.resolve().parent!=Path(parent).resolve() or not root.name.startswith('mkauth-native-coordination-'):
        raise RuntimeError('Unexpected native backup path')
    manifest=root/'manifest.json'
    if manifest.is_symlink() or not manifest.is_file():raise RuntimeError('Missing regular manifest')
    records=json.loads(manifest.read_text());result=[];seen=set()
    if not isinstance(records,list) or not 1<=len(records)<=3:raise RuntimeError('Unexpected native manifest size')
    for index,record in enumerate(records,1):
        name=record['path']
        if name not in ALLOWED or name in seen:raise RuntimeError('Unexpected or duplicate native destination')
        seen.add(name);target=Path(name) if destinations is None else Path(destinations[name])
        if target.is_symlink() or not target.is_file() or digest(target)!=record.get('installed_sha256'):
            raise RuntimeError('Native destination diverged or backup lacks installed hash')
        source=root/str(index)
        if record['exists'] and (source.is_symlink() or not source.is_file() or digest(source)!=record.get('original_sha256')):
            raise RuntimeError('Native original backup mismatch')
        result.append((record,target,source))
    return result

def restore(plan):
    # Restore the cron/init routes before removing a newly installed helper.
    ordered=sorted(plan,key=lambda x:0 if x[0]['path']=='/etc/cron.d/mysql' else 1 if x[0]['path']=='/etc/init.d/mysql' else 2)
    for record,target,source in ordered:
        if target.is_symlink() or digest(target)!=record['installed_sha256']:raise RuntimeError('Native target changed before restore')
        if record['exists']:
            atomic_bytes(target,source.read_bytes(),record['mode'],owner=(record['uid'],record['gid']))
        else:target.unlink()

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('backup');parser.add_argument('--expected-provider',required=True);parser.add_argument('--apply',action='store_true');args=parser.parse_args(argv)
    if os.geteuid()!=0:raise RuntimeError('root required')
    if mysql_read('SELECT nome FROM mkradius.sis_provedor LIMIT 1;').strip()!=args.expected_provider:raise RuntimeError('Provider mismatch')
    with open('/var/run/mkauth-guardian-global-recovery.lock','a') as global_lock,action_handle() as maintenance:
        fcntl.flock(global_lock,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(maintenance,fcntl.LOCK_EX|fcntl.LOCK_NB)
        from install import ensure_no_active_recovery
        ensure_no_active_recovery();plan=review(args.backup)
        print('Rollback da coordenação: '+('APLICAR' if args.apply else 'SIMULAÇÃO')+'. Restaura configuração anterior; nenhum serviço será reiniciado.')
        if args.apply:restore(plan)
    return 0

if __name__=='__main__':raise SystemExit(main())

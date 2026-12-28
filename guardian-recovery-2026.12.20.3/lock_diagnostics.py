"""Read-only Linux lock evidence. Never acquire/unlink locks or signal processes."""
import argparse,datetime,json,os,re,stat,time
from pathlib import Path

DEFAULT_PATHS=('/run/mkauth-guardian-action.lock','/var/run/mkauth-guardian-global-recovery.lock','/var/run/mkauth-mariadb-start.lock','/var/run/check_backup_freeradius.lock','/var/run/mkauth-native-backup-supervisor.lock')
DAEMONS={'mysqld','mariadbd','mysqld_safe','freeradius','radiusd'}

def limited(path,budget):
    with Path(path).open('rb') as stream:data=stream.read(budget+1)
    if len(data)>budget:raise ValueError('read_limit')
    return data.decode('utf-8',errors='replace')

def lock_rows(text):
    rows=[]
    for line in text.splitlines():
        fields=line.split()
        if len(fields)>1 and fields[1]=='->':fields.pop(1);waiting=True
        else:waiting=False
        if len(fields)<8:continue
        try:
            device,inode=fields[5].rsplit(':',1);major,minor=device.split(':')
            rows.append({'kind':fields[1],'mode':fields[3],'pid':int(fields[4]),'device':os.makedev(int(major,16),int(minor,16)),'inode':int(inode),'waiting':waiting})
        except (ValueError,IndexError):continue
    return rows

def process_start(text):
    fields=text.rsplit(')',1)[1].split()
    return {'state':fields[0],'parent_pid':int(fields[1]),'start_ticks':int(fields[19])}

def diagnose(paths=DEFAULT_PATHS,procroot='/proc',max_processes=8192,max_fds=512,deadline_seconds=5):
    proc=Path(procroot);started=time.monotonic();issues=[];records=[];index={}
    for name in paths:
        path=Path(name);record={'path':str(path),'status':'unknown','kernel_locks':[],'open_descriptors':[]};records.append(record)
        try:
            info=path.lstat()
            if not stat.S_ISREG(info.st_mode):record['status']='not_regular';continue
            record.update(status='observed',device=info.st_dev,inode=info.st_ino)
            index.setdefault((info.st_dev,info.st_ino),[]).append(record)
        except FileNotFoundError:record['status']='absent'
        except OSError:record['status']='unreadable';issues.append('lock_metadata_unreadable')
    try:
        for row in lock_rows(limited(proc/'locks',4*1024**2)):
            for record in index.get((row['device'],row['inode']),[]):record['kernel_locks'].append(row)
    except (OSError,ValueError):issues.append('kernel_lock_table_unavailable')
    scanned=0
    try:
        with os.scandir(str(proc)) as iterator:
            for entry in iterator:
                if not entry.name.isdigit():continue
                if scanned>=max_processes or time.monotonic()-started>deadline_seconds:issues.append('process_scan_limited');break
                scanned+=1;process=proc/entry.name
                try:
                    identity=process_start(limited(process/'stat',16384));executable=os.readlink(str(process/'exe'));count=0
                    with os.scandir(str(process/'fd')) as descriptors:
                        for descriptor in descriptors:
                            if time.monotonic()-started>deadline_seconds:issues.append('process_scan_limited');break
                            if count>=max_fds:issues.append('fd_scan_limited');break
                            count+=1
                            try:info=os.stat(descriptor.path)
                            except FileNotFoundError:continue
                            matched=index.get((info.st_dev,info.st_ino),[])
                            if not matched:continue
                            evidence=dict(identity,pid=int(entry.name),fd=int(descriptor.name),executable=executable)
                            evidence['possible_daemon_lock_inheritance']=Path(executable).name in DAEMONS
                            # Descriptor presence is not proof of lock ownership or inheritance.
                            evidence['process_lock_owner_confirmed']=any(row['pid']==int(entry.name) and not row['waiting'] for record in matched for row in record['kernel_locks'])
                            if process_start(limited(process/'stat',16384))['start_ticks']!=identity['start_ticks']:issues.append('process_identity_changed');break
                            for record in matched:record['open_descriptors'].append(evidence)
                except FileNotFoundError:continue
                except (OSError,ValueError,IndexError):issues.append('process_evidence_unavailable')
    except OSError:issues.append('process_table_unavailable')
    for record in records:
        if record['status']=='observed':
            record['lock_state']='held' if any(not r['waiting'] for r in record['kernel_locks']) else 'not_observed_held'
    return {'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'complete':not issues,'issues':sorted(set(issues)),'processes_scanned':scanned,'locks':records,'note':'FD aberto nao prova posse da trava; suspeita de heranca exige revisao. Ausencia em amostra nao garante ausencia posterior.'}

def main(argv=None):
    parser=argparse.ArgumentParser(description='Diagnostico somente leitura dos locks Guardian; nao remove nem adquire travas')
    parser.add_argument('--path',action='append',help='Caminho exato de lock adicional para diagnostico')
    args=parser.parse_args(argv);result=diagnose(tuple(args.path) if args.path else DEFAULT_PATHS)
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['complete'] else 2

if __name__=='__main__':raise SystemExit(main())

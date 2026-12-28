"""Durable frontend phase evidence. No service actions or automatic rollback."""
import contextlib,datetime,fcntl,hashlib,json,os,stat,uuid
from pathlib import Path
from guardian_safety import atomic_bytes

JOURNAL_ROOT=Path('/var/lib/mkauth-guardian-recovery/installations')

def timestamp():return datetime.datetime.now(datetime.timezone.utc).isoformat()

def private_directory(path):
    path=Path(path)
    # Never follow an unexpected symlink at any existing ancestor.
    for parent in reversed((path,)+tuple(path.parents)):
        if parent.exists() or parent.is_symlink():
            info=parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0:raise RuntimeError('Unsafe installation journal directory')
            if info.st_mode&0o022 and not (info.st_mode&stat.S_ISVTX):raise RuntimeError('Writable installation journal ancestor')
        else:parent.mkdir(mode=0o700)
    info=path.stat()
    if info.st_mode&0o077:raise RuntimeError('Installation journal directory must be private')

def read_record(path):
    path=Path(path)
    try:fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:return None
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o077 or info.st_size>131072 or info.st_nlink!=1:raise RuntimeError('Unsafe installation journal record')
        value=json.loads(stream.read(131073))
    if not isinstance(value,dict) or value.get('schema')!=1 or value.get('status') not in ('running','incomplete','complete'):raise RuntimeError('Unsupported installation journal record')
    if not isinstance(value.get('phases'),dict) or len(value['phases'])>8:raise RuntimeError('Invalid installation journal phases')
    if not isinstance(value.get('id'),str) or len(value['id'])!=32 or any(c not in '0123456789abcdef' for c in value['id']):raise RuntimeError('Invalid installation journal identity')
    return value

def package_identity(folder):
    # Hash executable sources, not settings, command output, credentials or provider names.
    result=hashlib.sha256()
    sources=list(Path(folder).glob('*.py'))+[Path(folder)/name for name in ('supported-source-hashes.json','reviewed-source-layouts.json') if (Path(folder)/name).is_file()]
    for path in sorted(sources):
        if path.name.startswith('test_') or 'fixture' in path.name:continue
        result.update(path.name.encode());result.update(b'\0');result.update(path.read_bytes())
    return result.hexdigest()

def request_identity(provider,version,options,package):
    return {'provider_sha256':hashlib.sha256(provider.encode('utf-8')).hexdigest(),'version':version,'options':sorted(options),'package_sha256':package}

class InstallationJournal:
    def __init__(self,root,identity,resume=False,supersede=False,preflight=None,automatic=False):
        self.root=Path(root);self.identity=identity;self.resume=resume;self.supersede=supersede;self.preflight=preflight;self.automatic=automatic;self.lock=None;self.record=None
    def __enter__(self):
        private_directory(self.root)
        fd=os.open(str(self.root/'frontend.lock'),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o077 or info.st_nlink!=1:raise RuntimeError('Unsafe frontend lock')
            os.set_inheritable(fd,False);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.lock=os.fdopen(fd,'a');fd=None
            previous=read_record(self.root/'current.json')
            pending=previous is not None and previous['status']!='complete'
            supersede_proof=None
            if pending:
                phases=previous['phases']
                if any(p.get('status')=='running' or p.get('failure_type') in ('StartPending','TimeoutExpired','KeyboardInterrupt','SystemExit') for p in phases.values()):raise RuntimeError('Etapa interrompida sem resultado confirmado; revisao manual necessaria antes de retomar')
                eligible=set(phases)=={'core'} and phases['core'].get('status')=='failed' and phases['core'].get('failure_type')=='return_code' and phases['core'].get('returncode') in (2,3) and not phases['core'].get('rollback_backup') and not phases['core'].get('backup_locations')
                if self.supersede or (self.automatic and not self.resume and eligible):
                    core=phases.get('core',{})
                    if set(phases)!={'core'} or core.get('status')!='failed' or core.get('failure_type')!='return_code' or core.get('returncode') not in (2,3) or core.get('rollback_backup') or core.get('backup_locations'):raise RuntimeError('Substituicao limitada a falha conhecida apenas no nucleo, sem fase aplicada confirmada')
                    if previous.get('request',{}).get('provider_sha256')!=self.identity['provider_sha256']:raise RuntimeError('Provedor divergente; tentativa anterior preservada')
                    if self.preflight is None:raise RuntimeError('Substituicao exige simulacao integral do plano atual')
                    supersede_proof=self.preflight()
                    if not isinstance(supersede_proof,dict) or not supersede_proof.get('plan_sha256'):raise RuntimeError('Prova de simulacao ausente')
                else:
                    if not self.resume:raise RuntimeError('Instalacao anterior incompleta; consulte --show-install-state e retome explicitamente')
                    if previous.get('request')!=self.identity:raise RuntimeError('Retomada exige mesmo pacote, provedor e opcoes; revisao manual necessaria')
            elif self.resume or self.supersede:raise RuntimeError('Nenhuma instalacao incompleta para retomar/substituir')
            if previous:
                history=self.root/'history';private_directory(history)
                destination=history/(previous['id']+'.json')
                if destination.exists() or destination.is_symlink():
                    if read_record(destination)!=previous:raise RuntimeError('Installation history conflict')
                else:atomic_bytes(destination,json.dumps(previous,indent=2).encode())
            self.record={'schema':1,'id':uuid.uuid4().hex,'status':'running','request':self.identity,'started':timestamp(),'phases':{},'resumes':previous['id'] if pending else None}
            if supersede_proof:self.record['supersede_proof']=supersede_proof
            self.save();return self
        except BaseException:
            if self.lock is not None:self.lock.close();self.lock=None
            if fd is not None:os.close(fd)
            raise
    def save(self):
        self.record['updated']=timestamp();atomic_bytes(self.root/'current.json',json.dumps(self.record,indent=2).encode())
    def begin(self,name):
        if self.record['status']=='complete' or name in self.record['phases']:raise RuntimeError('Installation phase cannot be repeated in one attempt')
        if name not in ('core','enhancements','cgnat','verification'):raise RuntimeError('Unreviewed installation phase')
        if any(p['status']=='running' for p in self.record['phases'].values()):raise RuntimeError('Overlapping installation phases')
        self.record['phases'][name]={'status':'running','started':timestamp()};self.save()
    def finish(self,name,backup=None):
        phase=self.record['phases'][name]
        if phase['status']!='running':raise RuntimeError('Installation phase not running')
        phase.update(status='complete',finished=timestamp())
        if backup and isinstance(backup,str) and backup.startswith('/root/mkauth-') and len(backup)<256:phase['rollback_backup']=backup
        self.save()
    def backup_location(self,name,path):
        phase=self.record['phases'][name]
        if phase['status']!='running' or not isinstance(path,str) or not path.startswith('/root/mkauth-') or len(path)>256:raise RuntimeError('Unreviewed installation backup location')
        locations=phase.setdefault('backup_locations',[])
        if path not in locations:
            if len(locations)>=4:raise RuntimeError('Too many phase backup locations')
            locations.append(path)
        self.save()
    def fail(self,name,kind='return_code',code=None):
        phase=self.record['phases'][name];phase.update(status='failed',failure_type=kind,finished=timestamp())
        if type(code) is int:phase['returncode']=code
        self.record['status']='incomplete';self.save()
    def commit(self):
        if self.record['phases'].get('core',{}).get('status')!='complete' or self.record['phases'].get('verification',{}).get('status')!='complete' or any(p['status']!='complete' for p in self.record['phases'].values()):raise RuntimeError('Cannot complete partial installation')
        self.record.update(status='complete',finished=timestamp());self.save()
    def __exit__(self,kind,value,traceback):
        try:
            if self.record is not None and self.record['status']!='complete':
                for name,phase in self.record['phases'].items():
                    if phase['status']=='running':self.fail(name,kind.__name__ if kind else 'incomplete_return')
                self.record['status']='incomplete';self.save()
        finally:
            if self.lock:self.lock.close();self.lock=None
        return False

@contextlib.contextmanager
def journal_session(root,identity,resume=False,supersede=False,preflight=None,automatic=False):
    with InstallationJournal(root,identity,resume,supersede,preflight,automatic) as journal:yield journal

"""Opt-in removal of reviewed run_cgnat call forms; never edit module definitions."""
import pwd,grp,stat
import fcntl,hashlib,json,os,re,shutil,subprocess,tempfile,time,resource
from pathlib import Path
from guardian_safety import atomic_bytes
from maintenance_guard import action_handle,maintenance_running

BASES=('/etc/freeradius/3.0','/etc/freeradius','/etc/raddb')
MARKER='# GUARDIAN: chamada run_cgnat desativada'
CALL=re.compile(r'^\s*-?run_cgnat\s*$')
TOKEN=re.compile(r'\brun_cgnat\b')
CGNAT_IF=re.compile(r'^\s*if\s*\(\s*(?:"%\{tolower:%\{Acct-Status-Type\}\}"\s*==\s*"start"|&?Acct-Status-Type\s*==\s*"?Start"?)\s*\)\s*\{\s*$',re.I)

def code(line,mask_strings=False):
    result=[];quote=None;escaped=False
    for char in line:
        if escaped:
            result.append(' ' if mask_strings and quote else char);escaped=False;continue
        if char=='\\' and quote:
            result.append(' ' if mask_strings else char);escaped=True;continue
        if quote:
            if char==quote:quote=None
            result.append(' ' if mask_strings else char);continue
        if char in ('"',"'"):
            quote=char;result.append(' ' if mask_strings else char);continue
        if char=='#':break
        result.append(char)
    return ''.join(result).rstrip('\r\n')

def transform(data):
    text=data.decode('utf-8',errors='surrogateescape');lines=text.splitlines(keepends=True)
    calls=[];masked=[]
    for i,line in enumerate(lines):
        active=code(line);visible=code(line,True);masked.append(visible)
        if CALL.fullmatch(active):calls.append(i)
        elif TOKEN.search(visible) or re.search(r'%\{run_cgnat\b',active):
            raise RuntimeError('Unsupported run_cgnat expression; no generic block removal permitted')
    if not calls:return data,0
    disabled=set(calls);stack=[];blocks=[]
    for i,visible in enumerate(masked):
        for char in visible:
            if char=='{':stack.append(i)
            elif char=='}':
                if not stack:raise RuntimeError('Unbalanced site braces; review required')
                blocks.append((stack.pop(),i))
    if stack:raise RuntimeError('Unbalanced site braces; review required')
    for start,end in blocks:
        if not CGNAT_IF.fullmatch(code(lines[start])) or masked[end].strip()!='}':continue
        body=[i for i in range(start+1,end) if masked[i].strip()]
        if body and all(i in calls for i in body):
            following=next((masked[i].strip() for i in range(end+1,len(lines)) if masked[i].strip()),'')
            if not re.match(r'^(?:else|elsif)\b',following):disabled.update(range(start,end+1))
    result=[]
    for i,line in enumerate(lines):
        if i in disabled and line.strip():
            indent=re.match(r'^[ \t]*',line)[0]
            result.append(indent+MARKER+' | '+line[len(indent):])
        else:result.append(line)
    return ''.join(result).encode('utf-8',errors='surrogateescape'),len(calls)

def check_site_metadata(info,path):
    mode=stat.S_IMODE(info.st_mode)
    owner_ok=info.st_uid==0
    if not owner_ok:
        try:
            account=pwd.getpwnam('freerad');group=grp.getgrnam('freerad')
            owner_ok=(account.pw_uid!=0 and info.st_uid==account.pw_uid and
                      info.st_gid==group.gr_gid and account.pw_gid==group.gr_gid and
                      mode in (0o600,0o640))
        except KeyError:
            owner_ok=False
    if not owner_ok or mode&0o022 or info.st_size>1048576:
        raise RuntimeError('Arquivo FreeRADIUS requer revisao: {} (uid={}, gid={}, modo={:04o}, tamanho={}); esperado root sem escrita de grupo/outros ou freerad:freerad 600/640, ate 1 MiB'.format(path,info.st_uid,info.st_gid,mode,info.st_size))

def review(base=None):
    if base is None:
        base=next((Path(p) for p in BASES if (Path(p)/'sites-available').is_dir()),None)
    if base is None:raise RuntimeError('FreeRADIUS sites directory not found')
    base=Path(base).resolve();files={};seen=set();count=0
    for folder in ['sites-available','sites-enabled']:
        directory=base/folder
        if not directory.is_dir():continue
        for path in sorted(directory.rglob('*')):
            if any(re.search(r'(?:\.(?:bak|old|save)(?:$|[-_.])|~$)',part,re.I) for part in path.relative_to(directory).parts):continue
            target=path.resolve()
            if target in seen or not path.is_file():continue
            if base not in target.parents:raise RuntimeError('Site symlink outside reviewed base')
            info=target.stat()
            if info.st_size>1048576:raise RuntimeError("Site exceeds review size limit: "+str(target))
            seen.add(target);before=target.read_bytes();after,n=transform(before)
            if before!=after:
                check_site_metadata(info,target)
                for start in (target.parent,directory.resolve()):
                    parent=start
                    while True:
                        metadata=parent.stat();owner_ok=metadata.st_uid==0
                        if not owner_ok:
                            try:
                                account=pwd.getpwnam('freerad');group=grp.getgrnam('freerad')
                                owner_ok=(account.pw_uid!=0 and metadata.st_uid==account.pw_uid and metadata.st_gid==group.gr_gid and account.pw_gid==group.gr_gid)
                            except KeyError:owner_ok=False
                        if not owner_ok or metadata.st_mode&0o022:raise RuntimeError('Unsafe run_cgnat directory ownership or mode: '+str(parent))
                        if parent==base:break
                        if base not in parent.parents:raise RuntimeError('Site directory outside reviewed base')
                        parent=parent.parent
                files[str(target)]={'before':before,'after':after,'mode':info.st_mode&0o777,'uid':info.st_uid,'gid':info.st_gid}
                count+=n
    return {'base':str(base),'files':files,'calls':count,'changed':bool(files)}

def validate(base,log):
    binary=next((shutil.which(name) for name in ['freeradius','radiusd'] if shutil.which(name)),None)
    if binary is None:raise RuntimeError('FreeRADIUS validation binary missing')
    executable=Path(binary).resolve();info=executable.stat()
    if str(executable) not in ('/usr/sbin/freeradius','/usr/sbin/radiusd') or info.st_uid!=0 or info.st_mode&0o022:
        raise RuntimeError('FreeRADIUS validation executable requires review')
    with Path(log).open('wb') as out:
        os.chmod(str(log),0o600)
        def limits():resource.setrlimit(resource.RLIMIT_FSIZE,(4194304,4194304))
        result=subprocess.run([binary,'-d',str(base),'-XC'],stdin=subprocess.DEVNULL,stdout=out,stderr=out,close_fds=True,timeout=30,preexec_fn=limits)
    if result.returncode:raise RuntimeError('FreeRADIUS configuration rejected; inspect private validation log')

class StartPending(RuntimeError):pass

def radius_service():
    for name in ['freeradius','radiusd']:
        candidates=[Path('/etc/init.d')/name]+[Path(folder)/(name+'.service') for folder in ['/etc/systemd/system','/lib/systemd/system','/usr/lib/systemd/system']]
        for candidate in candidates:
            if candidate.is_file():
                info=candidate.stat()
                if info.st_uid!=0 or info.st_mode&0o022:raise RuntimeError('Unsafe Radius service definition')
                return name
    raise RuntimeError('Radius service definition not recognized; no configuration changed')

def unchanged(path,item,after=False):
    path=Path(path)
    if path.is_symlink() or not path.is_file():return False
    info=path.stat()
    return path.read_bytes()==item['after' if after else 'before'] and (info.st_mode&0o777,info.st_uid,info.st_gid)==(item['mode'],item['uid'],item['gid'])

class RadiusActivator:
    def __init__(self):
        from guardian_controller import Production
        service=radius_service()
        self.backend=Production();self.backend.radius_service=service
        self.old=None;self.touched=False;self.pending=False
    def stop(self,record):
        incident={'started':time.time(),'reason':'authorized_disable_run_cgnat'}
        self.backend.stop_radius(record,incident)
        deadline=time.monotonic()+90
        while self.backend.same_process(record):
            if time.monotonic()>=deadline:raise RuntimeError('RADIUS did not exit after exact TERM; no SIGKILL')
            time.sleep(.5)
    def start(self):
        if self.backend.identity('radius'):raise RuntimeError('RADIUS already active; duplicate start refused')
        command=self.backend.start('radius');deadline=time.monotonic()+40
        while command and self.backend.command_running(command):
            self.backend.reap()
            if time.monotonic()>=deadline:self.pending=True;raise StartPending('Start command still running; no overlapping start permitted')
            time.sleep(.5)
        deadline=time.monotonic()+30
        while not self.backend.radius_ready():
            if time.monotonic()>=deadline:raise RuntimeError('RADIUS availability not confirmed after configuration change')
            time.sleep(.5)
    def activate(self):
        if not self.backend.database_ready():raise RuntimeError('MySQL unavailable; RADIUS activation deferred')
        self.old=self.backend.identity('radius');self.touched=True
        if self.old:self.stop(self.old)
        self.start()
    def rollback(self):
        if not self.touched:return
        if self.pending:raise StartPending('Configuration restored; start still pending, manual review required')
        if self.old and self.backend.same_process(self.old):return
        current=self.backend.identity('radius')
        if current:self.stop(current)
        self.start()

def transaction(plan,backup,validator,activate,rollback):
    if not plan['files']:return
    backup=Path(backup);backup.mkdir(mode=0o700,parents=True,exist_ok=False);records=[]
    for index,(name,item) in enumerate(plan['files'].items()):
        path=Path(name)
        if not unchanged(path,item):raise RuntimeError('Site changed since preflight')
        original=backup/str(index);atomic_bytes(original,item['before'])
        records.append({'path':name,'copy':str(index),'sha256':hashlib.sha256(item['before']).hexdigest(),'installed_sha256':hashlib.sha256(item['after']).hexdigest(),'mode':item['mode'],'uid':item['uid'],'gid':item['gid']})
    atomic_bytes(backup/'manifest.json',json.dumps(records,indent=2).encode())
    written=[];activation=False
    try:
        for name,item in plan['files'].items():
            if not unchanged(name,item):raise RuntimeError('Site changed before write')
            atomic_bytes(name,item['after'],item['mode'],owner=(item['uid'],item['gid']));written.append(name)
        validator(plan['base'],backup/'validation.log')
        activation=True;activate()
    except Exception as error:
        for name in reversed(written):
            item=plan['files'][name]
            if not unchanged(name,item,after=True):
                raise RuntimeError('Site diverged; restore requires manual review from '+str(backup)) from error
            atomic_bytes(name,item['before'],item['mode'],owner=(item['uid'],item['gid']))
        if activation:rollback()
        raise
    atomic_bytes(backup/'result.json',json.dumps({'status':'applied','calls':plan['calls'],'database_restarted':False,'radius_restarted':True}).encode())

def apply(plan,backup_observer=None):
    if not plan['changed']:
        print('run_cgnat: nenhuma chamada ativa encontrada nos sites; nenhum serviço reiniciado.',flush=True);return False
    from install import ensure_no_active_recovery
    with open('/var/run/mkauth-guardian-global-recovery.lock','a') as lock,action_handle() as action:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(action,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ensure_no_active_recovery()
        if maintenance_running():raise RuntimeError('Maintenance active; run_cgnat change deferred')
        fresh=review(plan['base'])
        if fresh!=plan:raise RuntimeError('run_cgnat sites changed since review')
        parent=Path(tempfile.mkdtemp(prefix='mkauth-run-cgnat-',dir='/root'));parent.chmod(0o700)
        if backup_observer:backup_observer(str(parent/'backup'))
        activator=RadiusActivator()
        transaction(fresh,parent/'backup',validate,activator.activate,activator.rollback)
        print('run_cgnat: chamadas desativadas e configuração validada. Somente FreeRADIUS reiniciado.',flush=True)
        print('Backup da configuração: '+str(parent/'backup'),flush=True)
    return True

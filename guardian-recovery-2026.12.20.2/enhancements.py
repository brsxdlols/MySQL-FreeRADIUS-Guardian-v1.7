"""Reviewed native-start coordination and opt-in sqlippool upgrade."""
import base64,fcntl,hashlib,json,os,shutil,subprocess,tempfile,time,platform
from pathlib import Path
HERE=Path(__file__).resolve().parent
LIB=Path('/usr/local/lib/mkauth-guardian-recovery')
INIT=Path('/etc/init.d/mysql');CRON=Path('/etc/cron.d/mysql')
GLOBAL_LOCK='/var/run/mkauth-guardian-global-recovery.lock'
STATE=Path('/var/lib/mkauth-guardian-recovery/state.json')
NATIVE=Path('/opt/mk-auth/scripts/mysql.php')
MODULE=Path('/usr/lib/freeradius/rlm_sqlippool.so')
MYSQL_MODULE=Path('/usr/lib/freeradius/rlm_sql_mysql.so')
OLD_MODULE='e7d3e1c0bd902b8433e96c9e53a0070ac4b76fd499ceec1742bdc38b0a52d342'
NEW_MODULE='03b654562cd34cbc51381a8e435c51676d41a33f1e2acb24b837b9d32a2d4fba'
INIT_OLD='333b7444d847fabea63f823458be726ae754e1e0cc0fac6b77c75692bd4070be'
INIT_NEW='c7da8e0ba579dcd127992bb9d32df77f0247f20d86a9c4ba04bbf29f25f821b9'
CRON_OLD='e39bcef084b86b65b23264f64dd0afd901f2d1449b9009f1a2d7c4ad4d33a9d3'
from maintenance_guard import action_handle

def digest(data):return hashlib.sha256(data).hexdigest()
def reviewed_file(path):
    if path.is_symlink() or not path.is_file():raise RuntimeError('Missing or symlink reviewed file: '+str(path))
    st=path.stat()
    if st.st_uid!=0 or st.st_mode&0o022:raise RuntimeError('Unsafe ownership/mode: '+str(path))
    return path.read_bytes()
def native_contents(original_init,original_cron):
    needle=b"  'start')\n  sanity_checks;"
    inject=b"  'start')\n  if [ \"${MKAUTH_START_GATE_ACTIVE:-}\" != 1 ]; then\n    exec /usr/bin/python3 /usr/local/lib/mkauth-guardian-recovery/mariadb_coordination.py start\n  fi\n  sanity_checks;"
    original=b'/opt/mk-auth/scripts/mysql.php'
    wrapper=b'/usr/bin/python3 /usr/local/lib/mkauth-guardian-recovery/mariadb_coordination.py native'
    if original_init.count(needle)!=1 or original_cron.count(original)!=1:raise RuntimeError('Unreviewed native routing')
    return original_init.replace(needle,inject),original_cron.replace(original,wrapper)
def native_cron_route(data):
    if len(data)>4096:raise RuntimeError('Native cron exceeds reviewed size')
    routes=[]
    for line in data.decode('utf-8').splitlines():
        stripped=line.strip()
        if stripped.startswith('# SPEEDIFY MAINTENANCE: '):stripped=stripped[len('# SPEEDIFY MAINTENANCE: '):].strip()
        elif not stripped or stripped.startswith('#'):continue
        fields=stripped.split()
        prefix=['*/15','*','*','*','*','root']
        if fields[:6]!=prefix:raise RuntimeError('Native cron schedule or command requires review')
        command=fields[6:]
        if command==['/opt/mk-auth/scripts/mysql.php']:routes.append('native')
        elif command==['/usr/bin/python3','/usr/local/lib/mkauth-guardian-recovery/mariadb_coordination.py','native']:routes.append('coordinated')
        else:raise RuntimeError('Native cron command requires review')
    if len(routes)!=1:raise RuntimeError('Expected exactly one active or explicitly paused native route')
    return routes[0]

def review_native():
    a=reviewed_file(INIT);b=reviewed_file(CRON);helper=LIB/'mariadb_coordination.py';payload=(HERE/'mariadb_coordination.py').read_bytes()
    compile(payload,str(helper),'exec')
    route=native_cron_route(b)
    if digest(a)==INIT_NEW:
        current=reviewed_file(helper)
        if current!=payload and digest(current) not in {'f48aa8bc79133f9e29a46ab0e398a14296a2fae94f11c909ccf0cd4d736e8321','29fa17dc2aaaf481e1a8eeac080d4dfbefd9b300431a08cda58d05b0e555e47c'}:raise RuntimeError('Coordination helper differs; review required; sha256='+digest(current))
        files={};base={str(INIT):digest(a),str(CRON):digest(b)}
        if current!=payload:
            files[str(helper)]=(payload,0o600);base[str(helper)]=digest(current)
        if route=='native':
            reviewed_file(NATIVE)
            original=b'/opt/mk-auth/scripts/mysql.php'
            wrapper=b'/usr/bin/python3 /usr/local/lib/mkauth-guardian-recovery/mariadb_coordination.py native'
            if b.count(original)!=1:raise RuntimeError('Ambiguous partial native routing')
            files[str(CRON)]=(b.replace(original,wrapper),CRON.stat().st_mode&0o777);base[str(CRON)]=digest(b)
        return {'changed':bool(files),'files':files,'base':base}
    if digest(a)!=INIT_OLD or route!='native':raise RuntimeError('Native init/cron variant not reviewed; no automatic patch')
    reviewed_file(NATIVE)
    if helper.exists() or helper.is_symlink():raise RuntimeError('Unexpected pre-existing coordination helper')
    aa,bb=native_contents(a,b)
    return {'changed':True,'files':{str(INIT):(aa,INIT.stat().st_mode&0o777),str(CRON):(bb,CRON.stat().st_mode&0o777),str(helper):(payload,0o600)},'base':{str(INIT):digest(a),str(CRON):digest(b)}}
def review_module():
    data=reviewed_file(MODULE);sha=digest(data)
    if sha not in (OLD_MODULE,NEW_MODULE):raise RuntimeError('Unreviewed sqlippool binary; automatic replacement refused')
    if platform.machine()!='x86_64':raise RuntimeError('sqlippool candidate requires reviewed x86_64 architecture')
    for package,version in [('freeradius','3.0.17+dfsg-1.1'),('freeradius-mysql','3.0.17+dfsg-1.1'),('libmariadb3','1:10.3.27-0+deb10u1')]:
        actual=subprocess.check_output(['dpkg-query','-W','-f=${Version}',package],timeout=3).decode()
        if actual!=version:raise RuntimeError('Unreviewed package version: '+package)
    if digest(reviewed_file(MYSQL_MODULE))!='e385364d1e3fe682c1489b1e4ceacef1e3a321eaeb1f4abb3016a05c079b3a1a':raise RuntimeError('Unreviewed MySQL driver binary')
    blob=base64.b64decode((HERE/'sqlippool-candidate.b64').read_bytes(),validate=False)
    if digest(blob)!=NEW_MODULE:raise RuntimeError('Candidate checksum mismatch')
    if sha==NEW_MODULE:
        from guardian_controller import Production
        record=Production().identity('radius')
        if not record:raise RuntimeError('RADIUS absent; recover services before binary installation')
        inode=str(MODULE.stat().st_ino)
        maps=Path('/proc/{}/maps'.format(record['pid'])).read_text()
        if not any(str(MODULE) in row and row.split()[4]==inode and '(deleted)' not in row for row in maps.splitlines()):raise RuntimeError('Patched file not loaded; manual review required')
    return {'changed':sha==OLD_MODULE,'binary':blob}
def review(native,module):
    plan={'native':review_native() if native else None,'module':review_module() if module else None}
    print('Verificação prévia: concluída.',flush=True)
    if plan['native'] is None:
        print('Coordenação do MariaDB: ajuste não solicitado.',flush=True)
    elif plan['native']['changed']:
        print('Coordenação do MariaDB: será ajustada para evitar conflito entre rotinas de inicialização.',flush=True)
    else:
        print('Coordenação do MariaDB: já configurada; nenhum ajuste necessário.',flush=True)
    if plan['module'] is None:
        print('Módulo SQLIPPool: atualização não solicitada.',flush=True)
    elif plan['module']['changed']:
        print('Módulo SQLIPPool: atualização prevista.',flush=True)
    else:
        print('Módulo SQLIPPool: já atualizado; nenhuma alteração necessária.',flush=True)
    required=bool(plan['module'] and plan['module']['changed'])
    print('Reinício do FreeRADIUS: '+('necessário para aplicar a atualização do módulo.' if required else 'não necessário.'),flush=True)
    return plan
def native_running():
    for p in Path('/proc').glob('[0-9]*'):
        try:
            if b'/opt/mk-auth/scripts/mysql.php' in p.joinpath('cmdline').read_bytes().split(b'\0'):return True
        except OSError:pass
    return False
def replace(path,data,mode):
    from guardian_safety import atomic_bytes
    atomic_bytes(path,data,mode)

def apply_native(plan,backup):
    if not plan['changed']:return
    for path,expected in plan['base'].items():
        if digest(reviewed_file(Path(path)))!=expected:raise RuntimeError('Native source changed since review')
    from guardian_safety import atomic_bytes
    records=[]
    for path,(data,mode) in plan['files'].items():
        p=Path(path)
        if p.is_symlink():raise RuntimeError('Symlink at apply')
        if path not in plan['base'] and p.exists():raise RuntimeError('Unexpected new coordination destination')
        if path in plan['base'] and digest(p.read_bytes())!=plan['base'][path]:raise RuntimeError('Native source changed since review')
        records.append({'path':path,'exists':p.exists(),'mode':p.stat().st_mode&0o777 if p.exists() else mode,'uid':p.stat().st_uid if p.exists() else 0,'gid':p.stat().st_gid if p.exists() else 0,'installed_sha256':digest(data),'original_sha256':digest(p.read_bytes()) if p.exists() else None})
        if p.exists():atomic_bytes(backup/str(len(records)),p.read_bytes())
    atomic_bytes(backup/'manifest.json',json.dumps(records,indent=2).encode())
    changed=[]
    try:
        # Helper first: a new cron/init route must never reference a missing helper.
        order=sorted(plan['files'],key=lambda p:0 if p.endswith('mariadb_coordination.py') else 1)
        for path in order:
            for source,expected in plan['base'].items():
                if source not in changed and digest(reviewed_file(Path(source)))!=expected:raise RuntimeError('Native source changed during application')
            if path not in plan['base'] and Path(path).exists():raise RuntimeError('Unexpected coordination destination during application')
            data,mode=plan['files'][path];replace(path,data,mode);changed.append(path)
    except Exception:
        conflicts=[]
        for index,r in enumerate(records,1):
            if r['path'] not in changed:continue
            current=Path(r['path'])
            if current.is_symlink() or not current.is_file() or digest(current.read_bytes())!=r['installed_sha256']:
                conflicts.append(r['path']);continue
            if r['exists']:
                replace(r['path'],(backup/str(index)).read_bytes(),r['mode']);os.chown(r['path'],r['uid'],r['gid'])
            else:Path(r['path']).unlink()
        if conflicts:raise RuntimeError('Coordination rollback requires review; modified destinations preserved')
        raise
    print('Coordenação do MariaDB: ajuste concluído.',flush=True)
    print('Cópia de segurança da configuração anterior: '+str(backup),flush=True)
    print('Nenhum serviço foi reiniciado nesta etapa.',flush=True)
def apply(plan,backup_observer=None):
    restart=False
    if plan['native'] and plan['native']['changed']:
        with open(GLOBAL_LOCK,'a') as lock, action_handle() as action:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            fcntl.flock(action,fcntl.LOCK_EX|fcntl.LOCK_NB)
            state=json.loads(STATE.read_text()) if STATE.exists() else {}
            if state.get('recovery',{}).get('phase') not in (None,'done') or native_running():raise RuntimeError('Recovery/native check active; retry without removing locks')
            fresh=review_native()
            root=Path(tempfile.mkdtemp(prefix='mkauth-native-coordination-',dir='/root'));root.chmod(0o700)
            if backup_observer:backup_observer(str(root))
            apply_native(fresh,root)
    if plan['module'] and plan['module']['changed']:
        fresh=review_module()
        if fresh['changed']:
            root=Path(tempfile.mkdtemp(prefix='mkauth-sqlippool-upgrade-',dir='/root'));root.chmod(0o700)
            if backup_observer:backup_observer(str(root))
            candidate=root/'candidate.so';candidate.write_bytes(fresh['binary']);candidate.chmod(0o600)
            shutil.copy2(str(HERE/'sqlippool_upgrade.py'),str(root/'apply.py'))
            # This subprocess owns the global lock through the entire module operation.
            result=subprocess.run([os.sys.executable,str(root/'apply.py'),str(root)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,timeout=360,close_fds=True)
            for row in result.stdout.splitlines():
                try:record=json.loads(row)
                except ValueError:continue
                print(json.dumps(record),flush=True)
            if result.returncode:raise RuntimeError('sqlippool phase failed; see private deployment logs in '+str(root))
            restart=True
    return restart

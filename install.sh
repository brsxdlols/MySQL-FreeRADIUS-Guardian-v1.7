#!/bin/bash
# Fixed Guardian entry point. Candidate use must be explicit.
set -eu
umask 077
[ "$(id -u)" = 0 ] || { echo 'Execute como root' >&2; exit 2; }
command -v python3 >/dev/null || { echo 'Python 3.7+ necessario' >&2; exit 2; }
BOOTSTRAP="$(mktemp /root/guardian-bootstrap.XXXXXXXX.py)"
trap 'rm -f -- "$BOOTSTRAP"' EXIT
cat > "$BOOTSTRAP" <<'GUARDIAN_BOOTSTRAP'
"""Fixed Guardian distribution entry point; immutable payload pinned by manifest."""
import hashlib,json,os,re,resource,shutil,subprocess,sys,tempfile
from pathlib import Path

REPOSITORY='https://raw.githubusercontent.com/brsxdlols/MySQL-FreeRADIUS-Guardian-v1.7/'
DISTRIBUTION=REPOSITORY+'distribution/'
DOWNLOAD_ROOT=Path('/root')
MAX_INSTALLER=32*1024**2

class DistributionError(RuntimeError):pass

def arguments(argv):
    channel='approved';forward=[];seen=False;index=0
    while index<len(argv):
        value=argv[index]
        if value=='--channel' or value.startswith('--channel='):
            if seen:raise DistributionError('Informe o canal uma unica vez')
            seen=True
            if value=='--channel':
                index+=1
                if index>=len(argv):raise DistributionError('Canal ausente')
                channel=argv[index]
            else:channel=value.split('=',1)[1]
        else:forward.append(value)
        index+=1
    if channel not in ('approved','candidate'):raise DistributionError('Canal deve ser approved ou candidate')
    return channel,forward

def validate_manifest(data,channel):
    if len(data)>8192:raise DistributionError('Manifesto excede limite')
    value=json.loads(data.decode('utf-8'))
    if not isinstance(value,dict) or value.get('schema')!=1 or value.get('channel')!=channel:raise DistributionError('Manifesto/canal invalido')
    if value.get('status')=='unavailable':raise DistributionError('Nenhuma versao homologada publicada neste canal. Para piloto explicitamente autorizado, use --channel candidate.')
    expected_status='approved' if channel=='approved' else 'candidate'
    if set(value)!={'schema','channel','status','version','commit','file','sha256'} or value['status']!=expected_status:raise DistributionError('Status ou campos do manifesto invalidos')
    if not isinstance(value['version'],str) or re.fullmatch(r'20[0-9]{2}\.[0-9]{2}\.[0-9]{2}\.[0-9]+',value['version']) is None:raise DistributionError('Versao invalida')
    if value['file']!='instalador-guardian-recovery-'+value['version']+'.sh':raise DistributionError('Nome de instalador invalido')
    for field,size in [('commit',40),('sha256',64)]:
        if not isinstance(value[field],str) or re.fullmatch('[0-9a-f]{'+str(size)+'}',value[field]) is None:raise DistributionError('Identificador de integridade invalido')
    return value

def download(url,target,limit):
    def limits():
        resource.setrlimit(resource.RLIMIT_FSIZE,(limit,limit));os.umask(0o077)
    result=subprocess.run(['curl','-fsSL','--header','Cache-Control: no-cache','--proto','=https','--tlsv1.2','--connect-timeout','10','--max-time','90','--retry','3',url,'-o',str(target)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,close_fds=True,preexec_fn=limits,timeout=300)
    if result.returncode:raise DistributionError('Falha no download; nenhum instalador foi executado')
    if target.is_symlink() or not target.is_file() or target.stat().st_size>limit:raise DistributionError('Download invalido')
    target.chmod(0o600)

def run(argv=None):
    argv=sys.argv[1:] if argv is None else argv
    if argv==['--bootstrap-help']:
        print('Guardian: --channel approved (padrao) ou --channel candidate (piloto). Demais opcoes sao encaminhadas ao instalador verificado.');return 0
    channel,forward=arguments(argv)
    if os.geteuid()!=0:raise DistributionError('Execute como root')
    if DOWNLOAD_ROOT.is_symlink() or DOWNLOAD_ROOT.stat().st_uid!=0 or DOWNLOAD_ROOT.stat().st_mode&0o022:raise DistributionError('Diretorio de download inseguro')
    if shutil.disk_usage(str(DOWNLOAD_ROOT)).free<64*1024**2:raise DistributionError('Espaco insuficiente para download seguro')
    folder=Path(tempfile.mkdtemp(prefix='guardian-download.',dir=str(DOWNLOAD_ROOT)));folder.chmod(0o700)
    metadata=folder/'manifest.json';download(DISTRIBUTION+'channels/'+channel+'.json',metadata,8192)
    manifest=validate_manifest(metadata.read_bytes(),channel)
    installer=folder/manifest['file'];download(REPOSITORY+manifest['commit']+'/'+manifest['file'],installer,MAX_INSTALLER)
    digest=hashlib.sha256(installer.read_bytes()).hexdigest()
    if digest!=manifest['sha256']:raise DistributionError('SHA256 divergente; nenhum instalador foi executado')
    check=subprocess.run(['/bin/bash','-n',str(installer)],stdin=subprocess.DEVNULL,close_fds=True)
    if check.returncode:raise DistributionError('Sintaxe do instalador invalida; execucao recusada')
    print('Guardian '+manifest['version']+' | canal '+channel+' | SHA256 validado',flush=True)
    if channel=='candidate':print('CANDIDATA PARA PILOTO; nao representa homologacao geral.',flush=True)
    print('Pacote preservado em '+str(installer),flush=True)
    return subprocess.call(['/bin/bash',str(installer)]+forward,close_fds=True)

def main(argv=None):
    try:return run(argv)
    except (DistributionError,OSError,ValueError,subprocess.SubprocessError) as error:
        print('GUARDIAN: '+str(error),file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
GUARDIAN_BOOTSTRAP
python3 "$BOOTSTRAP" "$@"

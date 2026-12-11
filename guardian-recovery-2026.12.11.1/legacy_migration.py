"""Strict migration of a reviewed legacy monitor, without executing shell configuration."""
import hashlib,os,re,shlex,stat
from pathlib import Path

LEGACY_BODY_SHA256='88984a27f48873e5a099c47fee19466d4e5d0428fded84480e9635804920bc84'
# Additional exact normalized body reviewed on 2026-11-07; no credentials stored.
LEGACY_BODY_HASHES={LEGACY_BODY_SHA256,'5964c6e7dceca588a136f1032e67c2e329bd24bcc2c775105cb15d81e869d21d'}
# Reviewed labelled legacy variant; only literal provider text is normalized.
LABELLED_BODY_SHA256='4eb725f4603a7846b0e041939a141fa35a5a46a08d56c69c3829d823ca33d245'
LABELLED_ALERT=re.compile('(?m)^([ \\t]*MSG="⚠️ ALERTA: Problema detectado no FreeRADIUS! )[A-Za-z0-9À-ÖØ-öø-ÿ _./()-]{1,80}( \\$PHRASE"\\n)')
CREDENTIAL_KEYS=('TELEGRAM_BOT','TELEGRAM_CHAT_ID')
MONITORS=('/var/check_backup_freeradius.sh','/usr/local/sbin/mkauth_mysql_radius_guardian.sh','/usr/local/sbin/mkauth_backup_guardian.sh','/usr/local/sbin/check_mariadb_freeradius_health.sh')
MENTION=re.compile(r'(?<![\w/.-])(?:'+'|'.join(re.escape(x) for x in MONITORS)+r')(?![\w/.-])')
LITERAL=re.compile(r"(?:'[^'\r\n]*'|\"[^\"$`\\\r\n]*\"|[A-Za-z0-9_:@.\-]+)")

def reviewed_legacy(data):
    try:text=data.decode('utf-8').replace('\r\n','\n')
    except UnicodeDecodeError:return None
    normal=[];values={}
    for line in text.splitlines(keepends=True):
        match=re.fullmatch(r'(TELEGRAM_BOT|TELEGRAM_CHAT_ID)=(.*?)(\r?\n)?',line)
        if match:
            if match[1] in values or not LITERAL.fullmatch(match[2]):return None
            parts=shlex.split(match[2],comments=False)
            if len(parts)!=1:return None
            values[match[1]]=parts[0];normal.append(match[1]+'=<private>\n')
        else:normal.append(line)
    if set(values)!=set(CREDENTIAL_KEYS):return None
    body=''.join(normal)
    if hashlib.sha256(body.encode()).hexdigest() not in LEGACY_BODY_HASHES:
        labelled,count=LABELLED_ALERT.subn(r'\1<provider>\2',body)
        if count!=1 or hashlib.sha256(labelled.encode()).hexdigest()!=LABELLED_BODY_SHA256:return None
    if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]{20,}',values['TELEGRAM_BOT']):return None
    if not re.fullmatch(r'-?[0-9]{1,20}',values['TELEGRAM_CHAT_ID']):return None
    return values

def read_legacy(path):
    path=Path(path)
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022 or info.st_size>131072:
            raise RuntimeError('Legacy monitor must be a root-owned regular file without group/world write access')
        data=stream.read(131073)
    values=reviewed_legacy(data)
    if values is None:raise RuntimeError('Unreviewed legacy monitor; credentials omitted')
    return values,hashlib.sha256(data).hexdigest()

def active_legacy_processes(paths=MONITORS):
    targets={os.fsencode(x) for x in paths};found=[]
    for proc in Path('/proc').glob('[0-9]*'):
        if proc.name==str(os.getpid()):continue
        try:
            args=proc.joinpath('cmdline').read_bytes().split(b'\0')
            if targets.intersection(args):found.append(int(proc.name));continue
            # Cron may already have dispatched a shell which is still sleeping.
            # It must drain before replacing its future script target.
            if b'-c' in args:
                index=args.index(b'-c')
                if index+1<len(args) and any(target in args[index+1] for target in targets):
                    found.append(int(proc.name))
        except OSError:pass
    return found

# Exact logging/timeout wrappers reviewed in the native Demo installation.
# Additional exact cron commands reviewed with legacy MySQL Guardian v1.4.
REVIEWED_WRAPPERS={'343b485bcb0aefdfacfe14249a4084828792492fac2a561887c6d77b6b86cc9e','4c0f5f1dc77eaa20b9d8eff0c011eefc36cd800ddc706120a6f3d0f6e050fd23','68e1ec99bcc2a443f9f2251ddb23c158e1ff6f853f1a637d22e0e2ae22962d50', 'b7f46f55580c45738ff1cb6025c7de698bbe5953ad450d4ef4e4859da2a0693c', 'ad57c2bd1f946e2cb413976f98115f77d0c9b839fa1f3f5aaa69ce6a8fa41d3f', '1f7e97530ca371c4863ba6bda9b76ad4793b3af01dd97edc02c6f7b9183d13fa', '378dfc970dc3fa226126b331067c9bde230f03e108d01f32d50a59731955399e', '8e62a1d313263507fedde5de96a017654c522c5ccb272ca0b9830df0e74ef5d2'}

def reviewed_logging_wrapper(command):
    if '\n' in command or '\r' in command:return False
    try:
        lexer=shlex.shlex(command,posix=True,punctuation_chars=';&|<>');lexer.whitespace_split=False;lexer.commenters='';tokens=list(lexer)
    except ValueError:return False
    if len(tokens)>40:return False
    if tokens[:1]==['sleep']:
        if len(tokens)<3 or tokens[1]!='30' or tokens[2]!=';':return False
        tokens=tokens[3:]
    logfile=None
    def echo(parts):
        if len(parts)<4 or parts[0]!='echo' or parts[2]!='>>':return None
        prefix="$(date '+\\%F \\%T') "
        if not parts[1].startswith(prefix):return None
        label=parts[1][len(prefix):]
        if label.endswith(' rc=$?'):label=label[:-6]
        if not re.fullmatch(r'[A-Za-z0-9À-ÖØ-öø-ÿ _.:()-]{1,100}',label):return None
        if not re.fullmatch(r'/var/log/[A-Za-z0-9][A-Za-z0-9_.-]*\.log',parts[3]):return None
        return parts[3]
    if tokens[:1]==['echo']:
        logfile=echo(tokens)
        if logfile is None or len(tokens)<5 or tokens[4]!=';':return False
        tokens=tokens[5:]
    if len(tokens)<8 or tokens[0] not in ('timeout','/usr/bin/timeout') or tokens[1]!='120' or tokens[2] not in MONITORS:return False
    if tokens[3]!='>>' or not re.fullmatch(r'/var/log/[A-Za-z0-9][A-Za-z0-9_.-]*\.log',tokens[4]) or tokens[5:8]!=['2','>&','1']:return False
    if logfile is not None and tokens[4]!=logfile:return False
    logfile=tokens[4];tokens=tokens[8:]
    if not tokens:return True
    return len(tokens)==5 and tokens[0]==';' and echo(tokens[1:])==logfile


def migrate_cron(text,system=True):
    output=[];count=0
    for row in text.splitlines(keepends=True):
        if row.lstrip().startswith('#') or not MENTION.search(row):output.append(row);continue
        fields=row.strip().split(None,6 if system else 5)
        if len(fields)!=(7 if system else 6) or not all(re.fullmatch(r'[0-9*/,\-]+',x) for x in fields[:5]):
            raise RuntimeError('Legacy cron syntax requires review; no cron changed')
        if system and fields[5]!='root':raise RuntimeError('Legacy cron user requires review; no cron changed')
        command=fields[-1]
        target='(?:'+'|'.join(re.escape(x) for x in MONITORS)+')'
        prefix=r'(?:(?:/bin/|/usr/bin/)?sleep\s+(?:[0-9]|[1-5][0-9])\s*;\s*)?(?:(?:/usr/bin/)?flock\s+-n\s+/var/run/[A-Za-z0-9_.-]+\s+)?(?:(?:/bin/|/usr/bin/)?(?:ba)?sh\s+)?'
        redirects=r'(?:\s*(?:[12]?>{1,2}\s*(?:/dev/null|/var/log/[A-Za-z0-9_.-]+)|2>&1))*'
        if hashlib.sha256(command.encode()).hexdigest() not in REVIEWED_WRAPPERS and not re.fullmatch(prefix+target+redirects+r'\s*',command) and not reviewed_logging_wrapper(command):
            raise RuntimeError('Combined or unreviewed legacy cron command; no cron changed')
        output.append('# GUARDIAN MIGRATED: '+row);count+=1
    return ''.join(output),count

def cron_updates(files,root_spool):
    updates={};total=0
    # Spool edits need crontab(1), not an atomic filesystem replacement that changes its group.
    if root_spool.exists():
        if root_spool.is_symlink():raise RuntimeError('Root crontab symlink refused')
        _,count=migrate_cron(root_spool.read_text(),system=False)
        if count:raise RuntimeError('Legacy monitor in root user crontab requires reviewed crontab migration; no changes applied')
    for path in files:
        # Debian cron.d ignores names containing dots; do not alter archived copies.
        if path.parent==Path('/etc/cron.d') and not re.fullmatch(r'[A-Za-z0-9_-]+',path.name):continue
        if path.is_symlink():raise RuntimeError('Cron symlink refused')
        if not path.is_file():continue
        text=path.read_text();new,count=migrate_cron(text)
        if count:
            info=path.stat()
            if info.st_uid!=0 or info.st_mode&0o022:raise RuntimeError('Unsafe cron ownership or permissions')
            updates[str(path)]=(new.encode(),stat.S_IMODE(info.st_mode));total+=count
    return updates,total

# Exact INFOSEG timeout wrappers and reviewed DIGITAL security-version wrappers.
REVIEWED_WRAPPERS.update({'92cbc2a02d753ab03e25fc1b124e01c29a9c03b371892d7936e555ce11c52700', 'a2c729fcd8547e6aed3c2b39c579174cc4d4c1d5b263ccd06f5633dd4ada7b98', 'e4caffdba1060013e7b6c99c40ea42a57589b03b8b428537f8d24c474347cdd5', '704e946637d3a5f70d22610b54e8c05b307f040c10957cfaf4b4da2e57768fb1', '409f66951f39dce1159b849162aec5e4184a2b0d2113db549489a9c74ae812a3', '4f22ff6922367d7f6a2030d8b709901a67bd4b75cc0a63747a04c70ca1b6a73c'})

# Exact SPEEDIFY Backup Guardian v1.3 cron commands; reviewed for migration only.
REVIEWED_WRAPPERS.update({'e54d57b47988e49cc5b2a6351cb6265a359b78b111fc59f1bfb9c3465bb00e39','e50f90eb7f6ad2f824784942a0e68359670098fb947b1a829d9816b44966cd07'})

"""Pause only reviewed cron entries through a bounded migration transaction."""
import hashlib,json,os,stat,time
from pathlib import Path
from guardian_safety import atomic_bytes
from legacy_migration import migrate_cron

def sha(data):return hashlib.sha256(data).hexdigest()

class Quiesce:
    def __init__(self,planned,count,backup,active,timeout=120):
        self.planned=planned;self.count=count;self.backup=Path(backup)
        self.active=active;self.timeout=timeout;self.original={};self.paused={};self.metadata={}
        self.committed=False
    def pause(self):
        if not self.count:return
        self.backup.mkdir(mode=0o700,parents=True,exist_ok=False)
        os.chmod(str(self.backup),0o700)
        records=[]
        for name,(migrated,mode) in self.planned.items():
            path=Path(name);info=path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                raise RuntimeError('Unsafe cron source during pause')
            original=path.read_bytes()
            fresh,_=migrate_cron(original.decode('utf-8'))
            if fresh.encode()!=migrated:raise RuntimeError('Cron changed since review; no pause applied')
            # The migrated text comes from cron_updates(), which already validated
            # every command. Retain unrelated rows byte-for-byte.
            paused=migrated.replace(b'# GUARDIAN MIGRATED: ',b'# GUARDIAN QUIESCED: ')
            self.original[name]=original;self.paused[name]=paused
            self.metadata[name]=(stat.S_IMODE(info.st_mode),info.st_uid,info.st_gid)
            copy=self.backup/str(len(records));atomic_bytes(copy,original)
            records.append({'path':name,'copy':copy.name,'sha256':sha(original),'paused_sha256':sha(paused),
                            'mode':stat.S_IMODE(info.st_mode),'uid':info.st_uid,'gid':info.st_gid})
        # Durable originals precede any cron change.
        atomic_bytes(self.backup/'manifest.json',json.dumps(records,indent=2).encode())
        try:
            for name,content in self.paused.items():
                if Path(name).is_symlink() or Path(name).read_bytes()!=self.original[name]:
                    raise RuntimeError('Cron changed before pause')
                mode,uid,gid=self.metadata[name]
                atomic_bytes(name,content,mode);os.chown(name,uid,gid)
        except Exception:
            self.restore();raise
    def drain(self):
        deadline=time.monotonic()+self.timeout
        while self.active():
            if time.monotonic()>=deadline:raise BlockingIOError('Legacy monitor did not drain before deadline; no process signalled')
            time.sleep(.5)
        self.verify()
    def verify(self):
        for name,content in self.paused.items():
            path=Path(name)
            if path.is_symlink() or path.read_bytes()!=content:
                raise RuntimeError('Paused cron changed; migration refused')
    def restore(self):
        for name,original in self.original.items():
            path=Path(name)
            if path.is_symlink():raise RuntimeError('Cron became symlink; restore requires review')
            current=path.read_bytes()
            if current==original:continue
            if current!=self.paused[name]:raise RuntimeError('Cron diverged; automatic restoration refused; inspect '+str(self.backup))
            mode,uid,gid=self.metadata[name]
            atomic_bytes(path,original,mode);os.chown(str(path),uid,gid)
    def finish(self):
        if not self.committed:self.restore()

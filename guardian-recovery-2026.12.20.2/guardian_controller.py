#!/usr/bin/env python3
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import time
import urllib.parse
import urllib.request
from guardian_safety import ALTER, atomic_bytes, mysql_read, protector
from recovery_core import begin, step, resume_radius_manual
from exact_signal import send as send_exact, send_radius as send_exact_radius
from ddl_guard import cancel_redundant, LOCK_QUERY
from radius_signals import count_unfinished,count_queue_full
from recovery_policy import decide,radius_escalation_allowed,radius_queue_retry_blocked,RadiusActionDeferred
from maintenance_guard import action_handle,maintenance_running
from incident_capture import capture_queue
from notification_messages import render as render_notification

ROOT=Path('/var/lib/mkauth-guardian-recovery')
CONFIG=Path('/etc/default/mkauth-guardian-normal-recovery.json')
ACTION_LOCK='/run/mkauth-guardian-action.lock'
GLOBAL_LOCK='/var/run/mkauth-guardian-global-recovery.lock'
MAINTENANCE_QUERY="SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE ID<>CONNECTION_ID() AND COMMAND<>'Sleep' AND INFO REGEXP '^[[:space:]]*(ALTER[[:space:]]+TABLE|OPTIMIZE[[:space:]]+TABLE|REPAIR[[:space:]]+TABLE|CREATE[[:space:]]+(UNIQUE[[:space:]]+)?INDEX|BACKUP[[:space:]])';"
LOG=Path('/var/log/mkauth-guardian-normal-recovery.log')

def log(event, **fields):
    record=dict(time=datetime.datetime.now(datetime.timezone.utc).isoformat(),event=event,**fields)
    with LOG.open('a') as stream:
        os.chmod(str(LOG),0o600);stream.write(json.dumps(record)+'\n')

def load_state():
    file=ROOT/'state.json'
    return json.loads(file.read_text()) if file.exists() else {'history':[],'bad_database':0,'bad_radius':0,'bad_queue':0}

def save(state):
    atomic_bytes(ROOT/'state.json',json.dumps(state,indent=2).encode())

def identity(pidfile, expected):
    try:
        pid=int(Path(pidfile).read_text().strip())
        if pid<2:return None
        proc=Path('/proc')/str(pid)
        if proc.joinpath('comm').read_text().strip() not in expected:return None
        return {'pid':pid,'start':proc.joinpath('stat').read_text().rsplit(')',1)[1].split()[19]}
    except (OSError,ValueError,IndexError):return None

def same_process(record):
    if not record:return False
    try:
        parts=Path('/proc/{}/stat'.format(record['pid'])).read_text().rsplit(')',1)[1].split()
        return parts[0]!='Z' and parts[19]==record['start']
    except (OSError,KeyError,IndexError):return False

def notify(message):
    # Reuse local credentials only; never print them or embed them in the package.
    values={}
    try:
        for row in Path('/etc/default/check_backup_freeradius').read_text().splitlines():
            match=re.match(r'^([A-Z_]+)=(.*)$',row)
            if match:
                parsed=shlex.split(match[2],comments=True)
                values[match[1]]=parsed[0] if len(parsed)==1 else ''
        if values.get('USAR_TELEGRAM')!='sim':return None
        token=values.get('TELEGRAM_BOT','');chat=values.get('TELEGRAM_CHAT_ID','')
        if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',token) or not chat:return False
        name=values.get('MKAUTH_NAME','MK-AUTH')
        text=render_notification(message,name) if isinstance(message,dict) else name+' \u2014 '+message
        body=urllib.parse.urlencode({'chat_id':chat,'text':text}).encode()
        with urllib.request.urlopen('https://api.telegram.org/bot'+token+'/sendMessage',data=body,timeout=8) as response:
            reply=json.loads(response.read(65536))
            log('telegram_delivery',ok=bool(reply.get('ok')))
            return bool(reply.get('ok'))
    except Exception as error:
        log('telegram_delivery',ok=False,error=type(error).__name__)
        return False

class Production:
    def __init__(self):self.children=[]
    def identity(self, kind):
        if kind=='database':
            found=identity('/run/mysqld/mysqld.pid',{'mysqld','mariadbd'})
            if found:return found
            # Any live database daemon/launcher prevents an automatic duplicate start.
            for proc in Path('/proc').glob('[0-9]*'):
                try:
                    if proc.joinpath('comm').read_text().strip() not in {'mysqld','mariadbd','mysqld_safe'}:continue
                    parts=proc.joinpath('stat').read_text().rsplit(')',1)[1].split()
                    if parts[0]!='Z':return {'pid':int(proc.name),'start':parts[19]}
                except (OSError,IndexError):pass
            return None
        found=[]
        for proc in Path('/proc').glob('[0-9]*'):
            try:
                if proc.joinpath('comm').read_text().strip() not in {'freeradius','radiusd'}:continue
                if os.readlink(str(proc/'exe')) not in ('/usr/sbin/freeradius','/usr/sbin/radiusd'):continue
                parts=proc.joinpath('stat').read_text().rsplit(')',1)[1].split()
                if parts[0]!='Z':found.append({'pid':int(proc.name),'start':parts[19]})
            except (OSError,IndexError):pass
        if len(found)>1:raise RuntimeError('Multiple Radius instances; refusing ambiguous recovery')
        return found[0] if found else None
    same_process=staticmethod(same_process)
    command_running=same_process
    def spawn(self,args):
        stream=LOG.open('ab');os.chmod(str(LOG),0o600)
        child=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=stream,stderr=stream,close_fds=True,start_new_session=True)
        stream.close();self.children.append(child)
        try:
            proc=Path('/proc/{}/stat'.format(child.pid)).read_text().rsplit(')',1)[1].split()
            return {'pid':child.pid,'start':proc[19]}
        except OSError:return None
    def radius_action_safe(self):
        if not self.database_ready():return False
        try:
            return not maintenance_running() and int(mysql_read(LOCK_QUERY).strip())==0 and int(mysql_read(MAINTENANCE_QUERY).strip())==0
        except Exception:return False
    def stop_radius(self,record,incident):
        if not self.radius_action_safe():raise RadiusActionDeferred('Database unavailable, SQL lock or maintenance')
        evidence=send_exact_radius(record,'TERM',incident,'/root/mkauth-normal-recovery-incidents')
        log('radius_TERM',**evidence)
    def signal_radius(self,record,kind,incident):
        if kind!='KILL' or not radius_escalation_allowed(json.loads(CONFIG.read_text())):
            raise RuntimeError('Exact Radius escalation disabled')
        if not self.radius_action_safe():raise RadiusActionDeferred('Database unavailable, SQL lock or maintenance')
        evidence=send_exact_radius(record,kind,incident,'/root/mkauth-normal-recovery-incidents')
        log('radius_exact_signal',**evidence)
        notify({'event':'escalation','record':incident,'signal':kind,'pid':record['pid'],'service':'radius'})
    def shutdown_database(self):
        raise RuntimeError('Automatic shutdown of a live database is prohibited')
    def signal_database(self,record,kind,incident):
        raise RuntimeError('Automatic database signalling is prohibited')
    def start(self,kind):
        if kind=='database' and (self.database_ready() or self.identity('database')):
            raise RuntimeError('Database already responding or process present; no duplicate start')
        try:
            sockets=subprocess.check_output(['ss','-H','-ln'],timeout=3).decode()
        except Exception:raise RuntimeError('Cannot verify listening sockets; start refused')
        ports={'3306'} if kind=='database' else {'1812','1813'}
        if any(any(field.rsplit(':',1)[-1] in ports for field in row.split()) for row in sockets.splitlines()):
            raise RuntimeError('Service socket already in use; start refused')
        if kind=='database' and any(x in sockets for x in ['/run/mysqld/mysqld.sock','/var/run/mysqld/mysqld.sock']):
            raise RuntimeError('Database socket has listener; start refused')
        service='mysql' if kind=='database' else getattr(self,'radius_service','freeradius')
        log('service_start_requested',service=service)
        return self.spawn(['service',service,'start'])
    def database_ready(self):
        try:return mysql_read('SELECT 1;').strip()=='1'
        except Exception:return False
    def radius_ready(self):
        if not self.identity('radius'):return False
        try:
            out=subprocess.check_output(['ss','-H','-lun'],timeout=3).decode()
            ports={row.split()[3].rsplit(':',1)[-1] for row in out.splitlines() if len(row.split())>3}
            return '1812' in ports and '1813' in ports
        except Exception:return False
    def reap(self):
        for child in self.children:child.poll()

def queue_sample(state):
    path=Path('/var/log/freeradius/radius.log')
    try:
        info=path.stat();offset=state.get('radius_offset',info.st_size)
        reset=info.st_ino!=state.get('radius_inode',info.st_ino) or offset>info.st_size
        with path.open('rb') as stream:
            anchor=state.get('radius_anchor')
            if not reset and anchor and offset>=64:
                stream.seek(offset-64)
                reset=hashlib.sha256(stream.read(64)).hexdigest()!=anchor
            if reset:offset=0
            start=max(offset,info.st_size-1048576)
            stream.seek(start);data=stream.read(min(1048576,max(0,info.st_size-start)))
            consumed=start+len(data)
            if consumed>=64:
                stream.seek(consumed-64);anchor=hashlib.sha256(stream.read(64)).hexdigest()
            else:anchor=None
        state.update(radius_inode=info.st_ino,radius_offset=consumed,radius_anchor=anchor)
        state['queue_full_errors']=count_queue_full(data)
        return count_unfinished(data)
    except OSError:
        state['queue_full_errors']=0;return 0


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--recover-now',choices=['database','radius']);parser.add_argument('--reason',default='authorized_manual_test')
    args=parser.parse_args()
    config=json.loads(CONFIG.read_text())
    ROOT.mkdir(mode=0o700,exist_ok=True);os.chmod(str(ROOT),0o700)
    sql=Path('/opt/mk-auth/mysql/up_database.sql')
    with open(GLOBAL_LOCK,'a') as lock, action_handle(ACTION_LOCK) as action:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 0
        state=load_state();backend=Production();now=time.time()
        try:fcntl.flock(action,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            # Health sampling remains available while maintenance owns action rights.
            db=backend.database_ready();radius=backend.radius_ready();queue=queue_sample(state)
            state.update(last_sample=now,last_health={'database':db,'radius':radius,'queue_errors':queue,'maintenance':True})
            state.update(bad_database=0,bad_radius=0,bad_queue=0,bad_queue_full=0)
            log('maintenance_action_lock_busy',database=db,radius=radius);save(state);return 0
        if sql.is_file() and any(ALTER.fullmatch(row) for row in sql.read_bytes().splitlines(keepends=True)):
            log('protector',result=protector(True,lock_handle=lock))
        active=state.get('recovery')
        if active:
            active['allow_sigkill']=False;active['allow_radius_sigkill']=radius_escalation_allowed(config)
        if config.get('enabled') and config.get('cancel_redundant_radius_ddl') and backend.database_ready():
            try:
                def evidence(record):
                    root=Path('/root/mkauth-normal-recovery-incidents');root.mkdir(mode=0o700,parents=True,exist_ok=True);os.chmod(str(root),0o700)
                    atomic_bytes(root/('ddl-'+str(time.time_ns())+'-'+str(record['connection_id'])+'.json'),json.dumps(record,indent=2).encode())
                fixed=cancel_redundant(mysql_read,evidence)
                if fixed:
                    log('redundant_radius_ddl_cancelled',connection_id=fixed['connection_id'],table=fixed['table'])
                    notify('ALTER redundante em espera cancelado na tabela '+fixed['table']+'. Nenhuma alteração de estrutura executada. Verificando recuperação dos serviços.')
                    state['bad_queue']=0;state['bad_queue_full']=0;save(state)
                    if not active or active['phase']=='done':return 0
            except Exception as error:
                log('redundant_ddl_remediation_refused',type=type(error).__name__)
        if active and active['phase']=='manual':
            resumed=config.get('enabled') and resume_radius_manual(active,backend,allow_radius_sigkill=radius_escalation_allowed(config))
            if resumed:
                log('late_radius_recovery_resumed',phase=active['phase']);save(state)
            else:
                db=backend.database_ready();radius=backend.radius_ready();queue=queue_sample(state)
                try:blocked=db and int(mysql_read(LOCK_QUERY).strip())>0
                except Exception:blocked=False
                state.update(last_sample=now,last_health={'database':db,'radius':radius,'queue_errors':queue,'queue_full_errors':state.get('queue_full_errors',0),'critical_lock':blocked})
                log('manual_intervention_required',phase=active['phase'],database=db,radius=radius)
                if now-state.get('last_manual_notice',0)>300:
                    notify({'event':'recovery_manual','record':active});state['last_manual_notice']=now
                save(state);return 2
        if active and active['phase'] not in ('done','manual'):
            if active.get('database') and active['phase'] in ('stop_radius','wait_radius_stop','radius_KILL','wait_radius_kill','stop_database','database_TERM','database_KILL'):
                if backend.database_ready():
                    active['database']=False;active['phase']='start_radius';active['phase_at']=now
                    log('database_recovery_cancelled_healthy')
                elif backend.identity('database'):
                    active['database']=False;active['phase']='manual';active['error']='Live database unavailable; automatic shutdown prohibited'
                    save(state);notify({'event':'recovery_manual','record':active});return 2
                else:
                    active['phase']='start_database';active['phase_at']=now
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                try:step(active,backend)
                except Exception as error:
                    active.update(phase='manual',phase_at=time.time(),error='Recovery action refused: '+type(error).__name__,error_code='action_refused')
                    log('recovery_action_refused',type=type(error).__name__)
                backend.reap();save(state)
                if active['phase'] in ('done','manual') or active.get('radius_action_deferred'):break
                time.sleep(.5)
            if active['phase']=='done':
                if not active['database'] and active['reason'] in ('persistent_queue_or_lock','queue_capacity_exhausted'):
                    state['radius_queue_probe']={'completed_at':time.time(),'quiet_samples':0}
                state['history']=(state.get('history',[])+[{'at':time.time(),'database':active['database'],'reason':active['reason']}])[-20:]
                state.update(bad_database=0,bad_radius=0,bad_queue=0,bad_queue_full=0,last_recovery=time.time())
                log('recovery_available',reason=active['reason'],availability_only=True)
                notify({'event':'recovery_done','record':active,'health':{'database':True,'radius':True}})
            elif active['phase']=='manual':
                log('recovery_stopped',error=active.get('error'))
                notify({'event':'recovery_manual','record':active});state['last_manual_notice']=time.time()
            elif active.get('radius_action_deferred') and time.time()-state.get('last_radius_action_deferred_notice',0)>=300:
                log('radius_action_deferred_sql');state['last_radius_action_deferred_notice']=time.time()
                notify('Recuperacao RADIUS aguardando banco responder e liberar bloqueios/manutencao. Nenhum novo sinal ou partida foi executado; verificacao automatica continua.')
            save(state);return 0
        if now-state.get('last_sample',0)<20 and not args.recover_now:return 0
        db=backend.database_ready();radius=backend.radius_ready();queue=queue_sample(state)
        blocked=False
        if db:
            try:
                blocked=int(mysql_read(LOCK_QUERY).strip())>0
            except Exception:pass
        state['bad_database']=state.get('bad_database',0)+1 if not db else 0
        state['bad_radius']=state.get('bad_radius',0)+1 if not radius else 0
        state['bad_queue']=state.get('bad_queue',0)+1 if queue>=10 else 0
        full=state.get('queue_full_errors',0)
        state['bad_queue_full']=state.get('bad_queue_full',0)+1 if full else 0
        state.update(last_sample=now,last_health={'database':db,'radius':radius,'queue_errors':queue,'queue_full_errors':state.get('queue_full_errors',0),'critical_lock':blocked})
        retry_blocked=radius_queue_retry_blocked(state,db,radius,queue,full,blocked)
        if queue:
            log('queue_errors_detected',count=queue,consecutive=state['bad_queue'],critical_lock=blocked)
        if full:log('queue_full_detected',count=full,consecutive=state['bad_queue_full'],critical_lock=blocked)
        if (queue or full) and now-state.get('last_queue_evidence',0)>=300:
            try:
                evidence=capture_queue(state['last_health']);state['last_queue_evidence']=now;state['last_queue_evidence_path']=evidence
                log('queue_evidence_saved',path=evidence)
            except Exception as error:log('queue_evidence_failed',error=type(error).__name__)
        request=ROOT/'request.json'
        if request.exists():
            requested=json.loads(request.read_text());request.unlink()
            if now-requested.get('at',0)<600:args.recover_now=requested['kind'];args.reason=requested.get('reason','backup_failure')
        decision=decide(db,bool(backend.identity('database')),radius,state['bad_database'],state['bad_radius'],state['bad_queue'],state['bad_queue_full'],args.recover_now)
        need_database=decision['database'];need_radius=decision['radius']
        if need_radius and blocked:
            if now-state.get('last_sql_block_notice',0)>=300:
                log('sql_lock_radius_recovery_deferred');state['last_sql_block_notice']=now
                notify('Fila RADIUS com bloqueio SQL persistente. Banco e RADIUS preservados; diagnostico registrado para tratar o bloqueio.')
            save(state);return 0
        if need_radius and retry_blocked:
            if not state.get('radius_retry_block') or now-state.get('last_radius_retry_notice',0)>=300:
                state['radius_retry_block']={'at':now,'reason':'queue_not_cleared_after_radius_recovery'}
                log('radius_queue_retry_blocked');state['last_radius_retry_notice']=now
                notify('A fila nao normalizou apos recuperar o RADIUS. Repeticao automatica bloqueada; verificar banco e diagnostico salvo. Nenhum reinicio repetido executado.')
            save(state);return 0
        if decision['unresponsive_live_database'] and now-state.get('last_live_db_notice',0)>=300:
            log('live_database_unresponsive_no_restart');state['last_live_db_notice']=now
            notify('MySQL possui processo ativo, mas não respondeu. Nenhum reinício ou sinal foi executado; investigar banco e manutenção.')
        if db and (need_database or need_radius):
            try:maintenance=int(mysql_read(MAINTENANCE_QUERY).strip())>0
            except Exception:maintenance=True
            if maintenance or maintenance_running():
                log('legitimate_sql_maintenance_actions_deferred');save(state);return 0
        if not config.get('enabled'):
            if need_database or need_radius:log('recovery_disabled',database=need_database)
            save(state);return 0
        if need_database or need_radius:
            history=[x for x in state.get('history',[]) if now-x['at']<3600]
            if now-state.get('last_recovery',0)<max(180,min(3600,int(config.get('cooldown_seconds',300)))) or sum(x['database'] for x in history)>=2 or len(history)>=4:
                log('recovery_rate_limited');save(state);return 0
            reason=args.reason if args.recover_now else ('database_unavailable' if not db else 'queue_capacity_exhausted' if state['bad_queue_full']>=2 else 'persistent_queue_or_lock' if queue else 'radius_unavailable')
            state['recovery']=begin(reason,need_database,allow_sigkill=False,allow_radius_sigkill=radius_escalation_allowed(config))
            if need_database:
                state['recovery']['phase']='start_database'
            state['recovery']['initial_health']=dict(state['last_health'])
            state['recovery']['evidence_path']=state.get('last_queue_evidence_path') if (queue or full) and now-state.get('last_queue_evidence',0)<600 else None
            log('normal_recovery_begin',reason=reason,database=need_database)
            notify({'event':'recovery_begin','record':state['recovery']})
        save(state);return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as error:
        try:log('controller_error',type=type(error).__name__)
        except Exception:pass
        raise SystemExit(2)

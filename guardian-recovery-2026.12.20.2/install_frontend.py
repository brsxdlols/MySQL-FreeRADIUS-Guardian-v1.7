#!/usr/bin/env python3
"""Automatic installer UI. Existing local names and credentials are preserved."""
import argparse
import contextlib
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import os
import time
from guardian_safety import mysql_read
from legacy_migration import read_legacy
from installer_settings import choose_settings,render_settings

VERSION='2026.12.20.2'
from install_journal import JOURNAL_ROOT,journal_session,request_identity,package_identity,read_record

@contextlib.contextmanager
def prepared_config(provider,args):
    path=Path('/etc/default/check_backup_freeradius')
    if path.is_symlink():raise RuntimeError('Configuracao local nao pode ser symlink')
    original=path.read_bytes() if path.exists() else None
    interactive=not(args.dry_run or args.non_interactive)
    if interactive and not sys.stdin.isatty():raise RuntimeError('Terminal interativo necessario; use --non-interactive para manter os valores automaticamente')
    setup_text=original.decode('utf-8') if original is not None else ''
    legacy_hash=None
    legacy=Path('/var/check_backup_freeradius.sh')
    if original is None and (legacy.exists() or legacy.is_symlink()):
        credentials,legacy_hash=read_legacy(legacy)
        import shlex
        setup_text=''.join(key+'='+shlex.quote(value)+'\n' for key,value in credentials.items())
        print('Telegram recuperado de monitor legado revisado; credenciais preservadas sem executar o script.',flush=True)
    values=choose_settings(setup_text,provider,interactive=interactive)
    content=render_settings(original.decode('utf-8') if original is not None else '',values)
    with tempfile.TemporaryDirectory(prefix='mkauth-guardian-settings.',dir='/root') as folder:
        candidate=Path(folder)/'config.json'
        data={'base_sha256':hashlib.sha256(original).hexdigest() if original is not None else None,'content':content,'legacy_source_sha256':legacy_hash}
        fd=os.open(str(candidate),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:json.dump(data,stream)
        yield str(candidate),values['MKAUTH_NAME']

def check_health():
    from guardian_controller import Production
    backend=Production()
    cron=False
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if proc.joinpath('comm').read_text().strip()=='cron':cron=True;break
        except OSError:pass
    return {'database':backend.database_ready(),'radius':backend.radius_ready(),'cron':cron}

def deliver(message):
    from guardian_controller import notify
    return notify(message)

def telegram_followup(message,interactive,repair,read=None):
    read=read or input
    for attempt in range(6):
        try:sent=deliver(message)
        except Exception:sent=False
        if sent is True:
            print('Telegram: OK — confirmacao entregue',flush=True);return True
        if sent is None:
            print('Telegram: desabilitado na configuracao local',flush=True);return None
        print('Telegram: FALHOU — protecao instalada; alerta nao entregue.',flush=True)
        if not interactive or attempt==5:return False
        while True:
            try:choice=read('Telegram: [1] Corrigir token/chat [2] Testar novamente [3] Ignorar e concluir [3]: ').strip()
            except (EOFError,KeyboardInterrupt):return False
            if choice in ('','3'):
                print('Telegram ignorado; instalacao da protecao preservada.',flush=True);return False
            if choice=='2':break
            if choice=='1':
                try:fixed=repair()
                except Exception:fixed=False
                if fixed:break
                print('Configuracao nao alterada ou correcao recusada; protecao preservada.',flush=True)
            else:print('Escolha 1, 2 ou 3.',flush=True)

def run_install(command,dry_run=False):
    # Each subprocess releases its locks before retry. Never delete/steal a lock.
    remaining_wait=90
    for attempt in range(3):
        result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,close_fds=True)
        if result.returncode!=3 or dry_run or 'BUSY:' not in result.stdout:return result
        delay=(12-time.localtime().tm_sec)%60 or 1
        if attempt==2 or delay>remaining_wait:return result
        print('Migracao ocupada ou fora da janela; nova tentativa em '+str(delay)+'s. Locks preservados.',flush=True)
        time.sleep(delay);remaining_wait-=delay
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description='Atualizacao automatica de Guardian existente; sem argumentos instala e habilita recuperacao normal.')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run',action='store_true',help='Somente simular; nao enviar Telegram')
    mode.add_argument('--apply',action='store_true',help='Instalar (padrao)')
    parser.add_argument('--expected-provider',help='Verificacao adicional opcional; identidade detectada automaticamente')
    parser.add_argument('--enable-normal-recovery',action='store_true',help='Compatibilidade; habilitado por padrao nesta interface')
    parser.add_argument('--allow-sigkill-exact-mariadb',action='store_true',help='Compatibilidade antiga; não habilita SIGKILL automático')
    parser.add_argument('--allow-sigkill-exact-radius',action='store_true',help='Compatibilidade; escalonamento exato do RADIUS ja e habilitado por padrao')
    parser.add_argument('--radius-term-only',action='store_true',help='Excecao administrativa: desabilitar SIGKILL do RADIUS e usar somente TERM')
    parser.add_argument('--cancel-redundant-radius-ddl',action='store_true',help='Cancelar somente ALTER de collation redundante em espera nas tabelas RADIUS')
    parser.add_argument('--restart-database-on-persistent-queue',action='store_true',help='Opção antiga aceita por compatibilidade; não reinicia banco ativo por fila')
    parser.add_argument('--quiesce-reviewed-legacy',action='store_true',help='Pausar cron legado revisado durante migração; aguardar até 120s sem matar processos')
    parser.add_argument('--non-interactive',action='store_true',help='Manter nome e Telegram sem perguntas; configuracao ausente usa padroes verificados do datacenter')
    parser.add_argument('--coordinate-native-mariadb',action='store_true',help='Coordenar cron nativo e impedir partida duplicada nos caminhos revisados')
    parser.add_argument('--upgrade-reviewed-sqlippool',action='store_true',help='Autorizar modulo revisado; reinicia somente RADIUS se o binario antigo estiver instalado')
    parser.add_argument('--disable-run-cgnat',action='store_true',help='Desativar chamadas run_cgnat não utilizadas; valida e reinicia somente RADIUS se necessário')
    backup_options=parser.add_mutually_exclusive_group()
    backup_options.add_argument('--preserve-custom-backup',action='store_true',help='Preservar integralmente o backup personalizado; nao aplica limite de 10 minutos')
    backup_options.add_argument('--limit-native-backup-10m',action='store_true',help='Limitar backup nativo a 10 minutos; preservar personalizado automaticamente, sem dump alternativo')
    attempts=parser.add_mutually_exclusive_group()
    attempts.add_argument('--supersede-failed-core',action='store_true',help='Substituir tentativa com falha conhecida apenas no nucleo apos nova simulacao integral; historico preservado')
    attempts.add_argument('--resume-install',action='store_true',help='Revalidar e repetir fases de instalacao incompleta conhecida; nao retoma etapa interrompida de resultado incerto')
    parser.add_argument('--show-install-state',action='store_true',help='Consultar diario local sem acessar banco, rede ou servicos')
    args=parser.parse_args(argv)
    print('\n==========================================================\n GUARDIAN RECOVERY '+VERSION+' — CANDIDATO\n INSTALACAO AUTOMATICA / CONFIGURACAO LOCAL PRESERVADA\n==========================================================',flush=True)
    try:
        if args.radius_term_only and args.allow_sigkill_exact_radius:raise RuntimeError('Politicas RADIUS conflitantes; nenhuma alteracao aplicada')
        if args.show_install_state:
            print(json.dumps(read_record(JOURNAL_ROOT/'current.json') or {'status':'absent'},ensure_ascii=False,indent=2));return 0
        if args.dry_run and (args.resume_install or args.supersede_failed_core):raise RuntimeError('Retomada exige aplicacao explicita; use --show-install-state para consultar')
        provider=mysql_read('SELECT nome FROM mkradius.sis_provedor LIMIT 1;').strip()
        if not provider:raise RuntimeError('Nao foi possivel identificar o provedor no banco')
        if args.expected_provider is not None and args.expected_provider!=provider:
            raise RuntimeError('Provider mismatch: verificacao adicional recusada')
        cgnat_plan=None
        if args.disable_run_cgnat:
            if args.upgrade_reviewed_sqlippool:raise RuntimeError('Execute desativação CGNAT e troca SQLIPPool em janelas separadas')
            import cgnat_patch
            cgnat_plan=cgnat_patch.review()
            print('run_cgnat: '+str(cgnat_plan['calls'])+' chamada(s) ativa(s) revisada(s). '+('FreeRADIUS precisará reiniciar após validação.' if cgnat_plan['changed'] else 'Nenhum reinício necessário.'),flush=True)
        enhancement_plan=None
        enhanced_restart=False
        if args.coordinate_native_mariadb or args.upgrade_reviewed_sqlippool:
            import enhancements
            enhancement_plan=enhancements.review(args.coordinate_native_mariadb,args.upgrade_reviewed_sqlippool)
        print('Provedor detectado no banco: '+provider,flush=True)
        print('Modo: '+('SIMULACAO, sem alteracoes' if args.dry_run else 'APLICACAO AUTOMATICA'),flush=True)
        print('FreeRADIUS: encerramento normal; se nao sair apos 90 segundos, uma tentativa forcada somente no processo exato. MySQL ativo preservado.' if not args.radius_term_only else 'FreeRADIUS: somente encerramento normal, por excecao administrativa. MySQL ativo preservado.',flush=True)
        print('Verificando compatibilidade, locks, arquivos e plano de rollback...',flush=True)
        command=[sys.executable,str(Path(__file__).with_name('install.py')),'--expected-provider',provider,'--enable-normal-recovery']
        if not args.dry_run:command.append('--apply')
        if args.allow_sigkill_exact_mariadb:command.append('--allow-sigkill-exact-mariadb')
        for flag in ['allow_sigkill_exact_radius','cancel_redundant_radius_ddl','restart_database_on_persistent_queue','limit_native_backup_10m','preserve_custom_backup','quiesce_reviewed_legacy','radius_term_only']:
            if getattr(args,flag):command.append('--'+flag.replace('_','-'))
        with contextlib.ExitStack() as lifecycle:
            session=None
            with prepared_config(provider,args) as prepared:
                candidate,label=prepared
                print('MK-AUTH/VM: '+label,flush=True)
                if candidate:command+=['--local-config-file',candidate]
                if not args.dry_run:
                    options=[key for key,value in vars(args).items() if value is True and key not in ('apply','non_interactive','resume_install','show_install_state','supersede_failed_core')]
                    identity=request_identity(provider,VERSION,options,package_identity(Path(__file__).parent))
                    def verify_retry():
                        dry_command=[item for item in command if item!='--apply']
                        if args.quiesce_reviewed_legacy:
                            dry_command.append('--review-for-retry')
                            print('Revalidando tentativa anterior: pausa temporaria apenas dos agendamentos legados revisados; aguarda termino natural e restaura ao sair.',flush=True)
                        proof=run_install(dry_command,dry_run=True)
                        plans=[]
                        for line in proof.stdout.splitlines():
                            try:entry=json.loads(line)
                            except ValueError:continue
                            if isinstance(entry,dict) and entry.get('mode')=='dry-run' and 'changed_paths' in entry:plans.append(entry)
                        if proof.returncode or len(plans)!=1:
                            print(proof.stdout.strip(),flush=True)
                            if proof.stderr:print(proof.stderr.strip(),flush=True)
                            raise RuntimeError('Nova simulacao nao aprovada; tentativa anterior preservada sem substituicao')
                        print('Nova simulacao aprovada; historico da tentativa falhada sera preservado. Nenhum rollback cego.',flush=True)
                        return {'plan_sha256':hashlib.sha256(json.dumps(plans[0],sort_keys=True).encode()).hexdigest(),'validated_at':time.time()}
                    session=lifecycle.enter_context(journal_session(JOURNAL_ROOT,identity,args.resume_install,supersede=args.supersede_failed_core,preflight=verify_retry,automatic=True))
                if session:session.begin('core')
                result=run_install(command,dry_run=args.dry_run)
            records=[]
            for row in result.stdout.splitlines():
                try:
                    record=json.loads(row)
                    if isinstance(record,dict):records.append(record)
                except ValueError:pass
            if result.returncode:
                if session:session.fail('core',code=result.returncode)
                print('INSTALACAO NAO CONCLUIDA. Nenhuma confirmacao de sucesso enviada ao Telegram.',flush=True)
                print(result.stdout.strip(),flush=True)
                if result.stderr:print(result.stderr.strip(),flush=True)
                return result.returncode
            plan=next((r for r in records if 'changed_paths' in r),None)
            if plan is None:raise RuntimeError('Instalador nao retornou plano verificavel')
            changed=plan['changed_paths']
            for path in changed:print(('Planejado: ' if args.dry_run else 'Atualizado: ')+path,flush=True)
            if plan.get('backup_status')=='custom_preserved_no_timeout':
                print('BACKUP PERSONALIZADO: arquivos e agendamentos preservados. Limite de 10 minutos NAO aplicado; supervisao desse fluxo permanece pendente.',flush=True)
            elif plan.get('backup_status')=='native_timeout_600':
                print('BACKUP: somente nativo, limite de 10 minutos. Sem segundo dump. Horario e pausas preservados.',flush=True)
            elif plan.get('backup_status')=='preserved_not_managed':
                print('BACKUP: configuracao existente preservada. Este instalador nao instala nem atualiza geradores ou supervisores de backup.',flush=True)
            elif plan.get('backup_supervision') is False:
                print('BACKUP: cron nativo preservado. Supervisor de backup PENDENTE: modelo requer homologacao; nenhuma tabela ou caminho foi ignorado para liberar a instalacao.',flush=True)
            elif plan.get('backup_supervision') is True:print('BACKUP: agendamento supervisionado configurado; cada arquivo ainda depende de validacao e teste de restauracao.',flush=True)
            if args.dry_run:
                print('SIMULACAO CONCLUIDA. Telegram nao enviado. Execute sem --dry-run para instalar.',flush=True)
                return 0
            applied=next((r for r in records if r.get('status')=='installed'),None)
            if changed and not applied:raise RuntimeError('Confirmacao de aplicacao ausente')
            if session:session.finish('core',backup=applied.get('backup') if applied else None)
            if enhancement_plan is not None:
                if session:session.begin('enhancements')
                try:
                    enhanced_restart=enhancements.apply(enhancement_plan,backup_observer=(lambda path:session.backup_location('enhancements',path)) if session else None)
                    if session:session.finish('enhancements')
                except Exception:
                    print('Guardian instalado; etapa adicional nao concluida. Nao anunciar instalacao completa. Consulte logs privados e preserve os backups.',flush=True)
                    raise
            if cgnat_plan is not None:
                if session:session.begin('cgnat')
                try:
                    enhanced_restart=cgnat_patch.apply(cgnat_plan,backup_observer=(lambda path:session.backup_location('cgnat',path)) if session else None) or enhanced_restart
                    if session:session.finish('cgnat')
                except Exception:
                    print('Guardian instalado; etapa run_cgnat não concluída. Verifique o backup privado e o estado do RADIUS.',flush=True)
                    raise
            if session:session.begin('verification')
            health=check_health()
            if not all(health.get(key) is True for key in ('database','radius','cron')):raise RuntimeError('Arquivos aplicados, mas saude final/cron nao confirmados; instalacao incompleta, consulte --show-install-state')
            if session:
                session.finish('verification');session.commit()
            print('Validacao funcional de accounting e novas autenticacoes: nao realizada nesta instalacao.',flush=True)
            status='INSTALACAO CONCLUIDA' if (changed or enhanced_restart or (enhancement_plan and enhancement_plan['native'] and enhancement_plan['native']['changed'])) else 'JA ATUALIZADO — CONFIGURACAO VALIDADA'
            print('\n'+status,flush=True)
            if applied:print('Backup para rollback: '+applied['backup'],flush=True)
            print('Recuperacao automatica: habilitada',flush=True)
            print('MySQL ativo: preservado, mesmo com fila ou lentidão. Banco realmente parado: início controlado.',flush=True)
            print('FreeRADIUS: TERM e, apos 90 segundos, uma tentativa controlada de SIGKILL no processo exato; MySQL ativo preservado.' if plan.get('automatic_radius_sigkill') is True else 'Encerramento automático: sem SIGKILL. RADIUS preso após TERM exige atenção administrativa.',flush=True)
            print('Fila RADIUS persistente: recuperar somente o RADIUS, fora de manutenção e respeitando limites.',flush=True)
            print('Intervalo mínimo entre recuperações: '+str(plan.get('cooldown_seconds',300))+' segundos.',flush=True)
            print('Diagnóstico de logs (somente leitura): mkauth-guardian-diagnose-logs',flush=True)
            print('MySQL SELECT 1: '+('OK' if health['database'] else 'indisponivel ou nao verificado'),flush=True)
            print('RADIUS processo/portas: '+('OK' if health['radius'] else 'indisponivel ou nao verificado'),flush=True)
            print('Cron: '+('ativo' if health.get('cron') else 'nao confirmado; monitoramento automatico depende do cron'),flush=True)
            print('Agendamento: /etc/cron.d/mkauth-guardian-normal-recovery (a cada 30 segundos)',flush=True)
            print('Somente FreeRADIUS reiniciado para aplicar alteração autorizada de configuração/módulo; MariaDB, Docker e cron preservados.' if enhanced_restart else 'Sem reinicio de MariaDB, FreeRADIUS, Docker ou cron durante a instalacao.',flush=True)
            print('Log: /var/log/mkauth-guardian-normal-recovery.log',flush=True)
            print('Acompanhar: tail -F /var/log/mkauth-guardian-normal-recovery.log',flush=True)
            print('LIMITACAO: restauracao completa do .maz e falha historica de segmentacao ainda nao certificadas.',flush=True)
            message={'event':'installation','version':VERSION,'status':status,'health':health,'allow_sigkill':False,'allow_radius_sigkill':plan.get('automatic_radius_sigkill') is True,'backup_supervision':plan.get('backup_supervision'),'backup_status':plan.get('backup_status'),'radius_restarted':bool(enhanced_restart)}
            def repair_telegram():
                print('Confira o grupo; responda n para alterar token/chat. Entradas de token sao ocultas.',flush=True)
                retry_command=list(command)
                if '--local-config-file' in retry_command:
                    index=retry_command.index('--local-config-file');del retry_command[index:index+2]
                with prepared_config(provider,args) as prepared:
                    candidate,new_label=prepared
                    retry_command+=['--local-config-file',candidate]
                    result=subprocess.run(retry_command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,close_fds=True)
                if result.returncode:return False
                print('Configuracao atualizada com validacao e rollback; sem reinicio de servicos.',flush=True)
                return True
            telegram_followup(message,not args.non_interactive and sys.stdin.isatty(),repair_telegram)
            return 0
    except Exception as error:
        print('INSTALACAO RECUSADA: '+str(error),flush=True)
        return 2

if __name__=='__main__':raise SystemExit(main())

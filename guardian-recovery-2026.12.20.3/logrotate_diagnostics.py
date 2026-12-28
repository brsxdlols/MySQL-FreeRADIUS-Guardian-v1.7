"""Read-only rotation diagnostics. Never rotate, truncate, move or delete logs."""
import argparse,glob,json,re,shlex
from pathlib import Path

BACKUP_NAME=re.compile(r'(?:\.bak|\.old|\.save|\.dpkg-|~)',re.I)
HEADER=re.compile(r'(?m)^\s*((?:"/[^"\n]+"|/[^\s{}]+)(?:\s+(?:"/[^"\n]+"|/[^\s{}]+))*)\s*\{')

def diagnose(directory=Path('/etc/logrotate.d'),state=Path('/var/lib/logrotate/status'),
             logs=(Path('/var/log/freeradius/radius.log'),),periodic=(Path('/etc/cron.daily/logrotate'),)):
    findings=[];owners={};files=[]
    for file in sorted(directory.iterdir()) if directory.is_dir() else []:
        if not file.is_file():continue
        if file.is_symlink():
            findings.append({'kind':'config_symlink_requires_review','file':str(file)});continue
        if file.stat().st_size>1048576:
            findings.append({'kind':'config_too_large','file':str(file)});continue
        files.append(file.name)
        if BACKUP_NAME.search(file.name):findings.append({'kind':'backup_in_config_directory','file':str(file)})
        text='\n'.join(row for row in file.read_text(errors='replace').splitlines() if not row.lstrip().startswith('#'))
        for match in HEADER.finditer(text):
            try:patterns=shlex.split(match[1])
            except ValueError:
                findings.append({'kind':'unparsed_config_header','file':str(file)});continue
            for pattern in patterns:
                for target in set([pattern]+glob.glob(pattern)):
                    owners.setdefault(target,[]).append(str(file))
    for target,definitions in owners.items():
        if len(definitions)>1:findings.append({'kind':'duplicate_log_definition','log':target,'files':definitions})
    tracked=set()
    if state.is_file() and not state.is_symlink() and state.stat().st_size<=4194304:
        with state.open() as stream:
            for row in stream:
                match=re.match(r'^"([^"\n]+)"\s+\d',row)
                if match:tracked.add(match[1])
    else:findings.append({'kind':'rotation_state_missing_or_unreadable','file':str(state)})
    for log in logs:
        if not log.is_file() or log.is_symlink():continue
        size=log.stat().st_size
        if size>104857600:findings.append({'kind':'large_log','log':str(log),'bytes':size})
        if str(log) not in tracked:findings.append({'kind':'log_not_yet_in_state','log':str(log)})
    if not any(p.is_file() for p in periodic):findings.append({'kind':'periodic_rotation_not_found'})
    return {'read_only':True,'configuration_files':files,'findings':findings,
            'warning':'Missing state entries do not prove why rotation failed. Validate complete syntax with logrotate -d; no automatic cleanup is performed.'}

def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    report=diagnose()
    print('Diagnóstico de rotação: somente leitura; nenhum arquivo alterado.')
    names={'backup_in_config_directory':'Backup dentro da pasta de configurações; revisar se está sendo interpretado como ativo',
           'duplicate_log_definition':'Mais de uma regra encontrada para o mesmo log',
           'large_log':'Log grande; avaliar retenção, espaço e rotação controlada',
           'log_not_yet_in_state':'Log ainda não consta no estado de rotação',
           'rotation_state_missing_or_unreadable':'Estado de rotação ausente ou não legível',
           'periodic_rotation_not_found':'Agendamento diário padrão não encontrado; conferir cron/anacron/timers'}
    for finding in report['findings']:
        print('- '+names.get(finding['kind'],finding['kind'])+': '+finding.get('log',finding.get('file','')))
    if not report['findings']:print('Nenhum alerta encontrado nesta verificação básica.')
    print('Regras com includes ou formatos não analisados exigem logrotate -d. Não foi executada rotação global.')
    return 0

if __name__=='__main__':raise SystemExit(main())

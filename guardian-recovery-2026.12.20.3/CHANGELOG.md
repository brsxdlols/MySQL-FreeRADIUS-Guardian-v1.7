# 2026.12.20.3 — candidato

- Reconhece a linha exata /opt/mk-auth/scripts/backup_telegram.php como agendamento auxiliar preservado, ao lado de USB/FTP/e-mail/Mega/OneDrive.
- Mantem recusa de rotas multiplas, comandos misturados e wrappers desconhecidos.
- Testes do layout DIGITAL com cron preservado e sem executar scripts de transferencia.

# Protecao adicional na 2026.12.20.2

- Bloqueio de repeticao quando a fila persiste apos recuperar o RADIUS; libera apos quatro amostras saudaveis.
- Sinais RADIUS adiados se banco deixar de responder ou houver bloqueio SQL/manutencao.
- Retomada segura de pre-requisito SQL sem repetir sinal nem iniciar instancia duplicada.

# 2026.12.20.2 — candidato

- Mesmo comando habilita por padrao TERM seguido de uma tentativa de SIGKILL exato somente do FreeRADIUS apos 90 segundos, sem flag adicional.
- Atualiza configuracoes antigas/desabilitadas do RADIUS; MySQL ativo continua sem sinais ou parada automatica.
- Excecao administrativa opcional --radius-term-only, com conflitos recusados.
- Testes de atualizacao padrao, idempotencia e excecao sem acoes no banco.

# 2026.12.20.1 — candidato

- Autorizacao local explicita habilita uma tentativa de SIGKILL exato somente do FreeRADIUS apos TERM e 90 segundos.
- Padrao continua desabilitado; flags antigas nao ativam a politica automaticamente.
- Atualizacao preserva autorizacao local; MySQL ativo continua sem parada ou sinais.
- Revalidacao da autorizacao antes do sinal e testes de revogacao/retomada do timeout conhecido.

# 2026.12.14.3 — candidato

- Revalidacao de tentativa conhecida utiliza pausa legada autorizada antes de obter locks; restaura ao sair sem aplicar o pacote.
- Falhas de revalidacao mostram causa concreta; diario anterior preservado.
- Testes de pausa/restauracao e falha sem instalacao.

# 2026.12.14.2 — candidato

- Mesmo comando preserva automaticamente backup personalizado simples, sem alegar limite aplicado.
- Tentativa recusada somente no core passa por nova simulacao obrigatoria antes de substituicao automatica.
- Entrada de nome com teclas de controle solicita nova resposta, com tentativas limitadas.

# 2026.12.14.1 — candidato

- Preservacao explicita de backup personalizado, sem alegar limite de dez minutos.
- Nova simulacao obrigatoria e historico preservado ao substituir falha conhecida somente no nucleo.
- Simulacao LALMEIDA sem alterar configuracoes nem reiniciar servicos.

# 2026.12.11.1 — candidata de compatibilidade

Reconhecimento conservador de layouts revisados; modelo protegido para o watchdog CONECTA NET; gramatica estrita dos wrappers cron; verificacao de metadata e revalidacao antes de substituir fontes; fingerprint do pacote inclui os registros de compatibilidade. Sem alteracao de politicas de recuperacao, backup ou CGNAT.

# 2026.12.10.1 — candidato de instalacao

Compatibilidade SPEEDIFY revisada, cron nativo estrito com preservacao de pausas, conciliacao CGNAT sem alterar o padrao, diagnostico de locks somente leitura, diario persistente de instalacao, retomada explicitamente revalidada e verificacao final antes de sucesso. Nao inclui novos otimizadores automaticos.

# 2026.12.05.3

Reconhece o hash exato do auxiliar MariaDB distribuido ate 2026.11.20.1 para migracao ao auxiliar atual, mantendo backup, locks e ausencia de reinicio. Variantes modificadas continuam recusadas; recusa inclui hash.

# 2026.12.05.3

Corrige a revisao de sites para reconhecer freerad:freerad com modo 600/640, preservando metadados. Recusas mostram caminho, UID/GID, modo e tamanho. Outros proprietarios e permissoes de escrita por grupo/outros continuam recusados.

# Changelog

## 2026.12.05.3 — candidata

- Opção explícita --disable-run-cgnat, revisão restrita de chamadas, preservação de módulos e ações adjacentes, validação e rollback privado.
- Reinício somente do RADIUS quando necessário, com TERM exato e sem partida duplicada. Reaplicação sem mudança não reinicia.
- Avisos e Telegram identificam corretamente o reinício autorizado por configuração.

## 2026.12.03.1 — candidata

- Política automática deixa de parar/sinalizar banco ativo; fila saudável recupera apenas RADIUS fora de manutenção. Banco ausente pode ser iniciado com verificações adicionais.
- Flags históricas aceitas sem reabilitar restart de banco por fila ou SIGKILL automático de serviços.
- Checagem nativa coordenada passa a usar apenas início controlado; não executa rotina PHP antiga que poderia reiniciar banco ativo.
- Lock compartilhado com RADACCT Integrity, descritores não herdados, verificações somente leitura durante manutenção e reconhecimento de backups/rotação.
- Migração opcional com pausa transacional de crons revisados, espera natural limitada, hashes, rollback e detecção de cron já despachado em sleep.
- Perfis exatos revisados do monitor e wrappers homologados e dos Guardians security, sem copiar suas ações amplas de pkill.
- Revisa também o auxiliar de saúde antes de sobrescrevê-lo.
- Offset incremental com limite de 1 MiB e detecção de truncamento/recrescimento no mesmo inode.
- Protector mantém o lease existente e preserva patch de collation, permissões e proprietário; não altera UNIQUE.
- Cooldown local validado e preservado, proteção contra atualização durante recuperação ativa e falha de início encerrada para revisão.
- Diagnóstico de logrotate somente leitura. Sem configuração de rotação/exclusão automática nesta versão.
- Rollback da coordenação nativa com hashes; ordem documentada antes da reversão principal.

## Versões anteriores

Preserva instalador único, Telegram com recuperação de configuração local, detector de filas completas/unfinished, evidências, limites por hora, configuração local, backup nativo sem dump alternativo e compatibilidade por revisão exata. Esta candidata muda deliberadamente a política de intervenção de serviços, conforme a revisão de segurança solicitada.

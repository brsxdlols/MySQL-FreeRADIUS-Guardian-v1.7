# Guardian preventivo — desenvolvimento iniciado em 10/12/2026

Branch: dev/guardian-preventive-20261210. Base: 188d209b29b4c8d3fdb0e157c91024e6be4e8634 (2026.12.05.3). Esta pasta nao e um instalador universal novo nem uma versao homologada. Nao executar install_frontend.py deste desenvolvimento em producao.

## Auditoria inicial confirmada

- main permanece em 6edbb0e779ee2f5f7bd20999faf3a4958e3d5d51 (agosto); nao representa o Guardian Recovery usado em producao.
- A branch fix/guardian-recovery-20261020-2 permanece na base de dezembro. Existe trabalho posterior divergente em fix/guardian-cgnat-autodetect-2026.12.07.1, commit 5a320bf34ef139b36265ae4aeb81a2d9dee11355, alterando exclusivamente o cgnat_patch.py e os testes da pasta 2026.12.05.1. Preservado; integrar o principio de detectar antes de exigir permissao de mutacao, conciliando com freerad:freerad 600/640 e validacao de diretorios. Nao substituir cegamente pelo arquivo de uma base antiga.
- maintenance_guard.action_handle ja usa os.set_inheritable(False). Production.launch ja usa close_fds=True e start_new_session=True. Isto contradiz atribuir genericamente uma heranca a esses caminhos sem evidencias do processo e inode. Outros locks/paths ainda exigem inventario completo e testes reais.
- O controlador conserva estado manual, salvo retomada especifica de timeout do RADIUS. Falta encerramento administrativo seguro, com accounting, evidencia e historico; nao basta apagar state.json.
- install_frontend aplica o nucleo antes de enhancements/cgnat. Uma falha complementar deixa instalacao parcial explicitamente reportada, mas sem diario transacional global retomavel. Corrigir antes de acoplar otimizadores.
- native_backup_timeout ja limita tempo, reserva de espaco, bytes do log, concorrencia e artefatos .maz, sem dump alternativo ou reinicio de servicos. O grupo proprio pode receber SIGKILL hoje: isso nao atinge intencionalmente os daemons, mas o caso de filhos escapando de sessao ainda exige homologacao e politica explicita. Nao chamar validacao estrutural de teste de restauracao.
- Coleta somente leitura SPEEDIFY realizada: scripts ativos ja sao shims e os dois originais foram localizados no backup da migracao. Hashes conferem com o pedido; fontes antigas revisadas exclusivamente para permitir migracao/desativacao. A correcao local adicionava dois hashes de fontes e dois wrappers exatos. Fonte antiga possui FD 9 sem fechamento explicito antes de service e pkill amplo; comportamento nao e reaproveitado. Cron coordenado atual confere com o hash 2a701986...4204c. Origem historica no Git ainda nao comprovada; evidencia e copia preservada no servidor, nao alegacao de proveniencia Git.
- Os resultados operacionais de 07/12 sao relato externo, nao medições deste chat. Nao provam causa de OOM/segfault nem estabilidade prolongada.

## Plano tecnico e criterios de passagem

1. Segurança e migracao: inventariar subprocessos/FDs/locks, diagnostico somente leitura, testes reais de heranca; recolher SPEEDIFY, revisar comandos/cron sem avaliacao shell, transacao persistente do instalador, encerramento administrativo de incidentes. Passagem: suite antiga + regressões e falhas injetadas, nenhum serviço de producao alterado.
2. Coordenacao e backup: conciliar init/cron por conteudo revisado, preservar pausas/horarios, estado de retomada e rollback, partida unica, validar processos escapados e limites de armazenamento. Passagem: testes de integracao descartaveis e backup/restauracao de laboratorio separados de validacao estrutural.
3. Memory Optimizer: iniciar AUDIT/RECOMMEND, coletar versao/engines/cgroups/RAM/demanda/picos reais, gerar somente candidato com explicacao e reservas. Validar precedencia, TokuDB/jemalloc e AppArmor sem desativar protecoes. Nao copiar perfis CONECTNET/ENETWEB como defaults universais. Nenhuma alteracao SET GLOBAL ou cnf antes da validacao.
4. Hardware adaptativo: inventario persistente no boot e 00h local, capacidade vs uso, cgroups reais, histerese/cooldown, downgrade com guarda anterior ao start. Rollback nao pode restaurar perfil maior que a memoria atual. Nao agendar ainda em producao.
5. Performance: coleta integrada de 60s com deltas/reset/boot-id, contadores agregados sem dados de clientes, retencao limitada 24h/7d/30d. Correlacao nao implica causalidade. Sem ampliar filas, pool SQL ou conexoes indiscriminadamente.
6. CLI/integração: comandos locais status/audit/doctor/recover/optimize/hardware/performance/backup-status/update/rollback, fases duraveis, notificacoes sem segredos e sem sucesso parcial. Ultima versao funcional disponivel offline.
7. Laboratorio e piloto: validar 5/15/30/60 minutos e 24h com accounting/novas autenticacoes reais quando existirem. Nao simular validacao positiva sem trafego. AUTO permanece desativado ate homologacao; janela de reinicio explicita, banco ativo preservado por padrao.
8. Distribuicao: candidato assinado por hash, documentos e testes; publicar estavel somente depois de revisao/homologacao. Nao atualizar main ou servidores automaticamente nesta fase.

## Limites permanentes

Sem SIGKILL em MariaDB/FreeRADIUS, sem parada nativa com fallback inseguro, sem reboot/swapoff/limpeza kernel, sem exclusao de dados/backups/locks, sem OPTIMIZE TABLE, sem AppArmor off, sem mudancas de CGNAT por padrao, sem alterar rotinas financeiras ou desconectar PPPoE. mysqladmin shutdown somente em manutencao explicitamente autorizada e com validacao de identidade; nao e nova politica automatica para banco ativo.

## Primeira implementacao

lock_diagnostics.py e read-only, sem adquirir/remover locks ou sinalizar processos. Diferencia locks confirmados em /proc/locks, descritores abertos e suspeita de heranca. PID, executavel e inicio de processo sao evidencias; um FD aberto sozinho nao prova que o processo possui a trava. Limites de leitura e de varredura sao reportados; erros/permissoes negadas nao viram resultado saudavel.


## Progresso desta branch

- Fontes SPEEDIFY antigas e correcao local coletadas somente leitura; nao executadas. Hashes exatos adicionados apenas a migracao. Os scripts antigos preservados privadamente nao entram na publicacao.
- Wrappers Backup Guardian v1.3 reconhecidos por hash exato; comando alterado continua recusado.
- Cron nativo reconhecido por tokens estritos (um unico job conhecido), aceitando espacos/tabulacoes e o prefixo de pausa SPEEDIFY revisado. Pausa e comentarios permanecem; nenhuma restauracao implicita de job pausado. Novos testes recusam comandos extras, shell e duplicacao.
- Trabalho CGNAT posterior conciliado com a compatibilidade freerad da base: site sem chamada ativa nao exige permissao para mutacao; arquivo grande continua recusado. Se alterar, proprietario/modo/diretorios sao verificados. Recurso continua opt-in.
- Diagnostico de locks implementado e testes reais de subprocesso/FD. Inventario estatico de 40 chamadas relevantes do baseline capturado; nem toda chamada sem close_fds explicito e defeito (Python tem defaults), entao revisao contextual continua necessaria.
- Ainda pendentes: transacao global retomavel, encerramento administrativo de incidente, auditoria completa das demais branches/paths de inicializacao, Memory Optimizer, Hardware Optimizer, Performance Monitor, CLI integrada, rollback conforme hardware e homologacao prolongada. Nao ha modo AUTO novo nem instalador estavel novo.

## Segundo marco: instalacao por etapas

Diario persistente e serializacao do frontend implementados. Retomada explicita somente apos falha conhecida, com mesmo pacote/provedor/opcoes e revalidacao idempotente. Interrupcao de resultado incerto nao e repetida cegamente. Consulta offline e ausencia de sucesso/Telegram em instalacao parcial testadas. Ainda nao representa rollback global automatico; veja INSTALLATION-PHASES.md.

A candidata de instalacao 2026.12.10.1 e empacotada separadamente. Inclui reparo estrito de init coordenado/cron nativo, revalidacao de dependencias antes de gravacao, backups atomicos e rollback que preserva destinos modificados por outro administrador. Continua sem novos otimizadores AUTO; nao ha homologacao universal nem instalacao aplicada em producao.

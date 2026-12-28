# Guardian Recovery 2026.12.05.3 — candidata

Instalador único para instalação inicial e migração de monitores revisados. Preserva nome, Telegram, configurações locais, agendamentos e backups. Não executar em centenas de servidores simultaneamente: validar primeiro no laboratório e em um grupo pequeno.

## Política de recuperação

- MySQL respondendo: nunca é parado ou reiniciado por fila RADIUS, erro SQL ou metadata lock.
- MySQL com processo/launcher ativo, sem resposta: diagnóstico e alerta; não há shutdown, TERM ou SIGKILL automático do banco.
- MySQL realmente ausente: início controlado após confirmação em três amostras, identidade/processos e listeners. Processo ou socket ambíguo impede a partida.
- FreeRADIUS: recuperação independente após quatro amostras de requisições pendentes (10 ou mais avisos por amostra), duas de fila esgotada, ou três falhas de disponibilidade. MySQL precisa responder. Usa TERM no PID reconfirmado e só inicia quando não houver instância anterior/listener conflitante. No comando habitual, aguarda 90 segundos apos TERM e permite uma tentativa de SIGKILL no processo exato se ele continuar vivo, reconfirmando identidade e pre-requisitos SQL. Nao inicia instancia duplicada. Se a fila persistir apos recuperar o RADIUS, bloqueia repeticao ate quatro amostras saudaveis; banco sem resposta ou bloqueado adia sinais e partida. Veja RADIUS-ESCALATION.md. A excecao administrativa --radius-term-only desabilita essa tentativa forcada.
- Fila transitória não é corrupção nem autorização para reiniciar banco. Evidências são capturadas antes de atingir o limiar de recuperação, com intervalo limitado.
- Cooldown efetivo entre 180 e 3600 segundos. Uma atribuição literal válida COOLDOWN_SECONDS no arquivo local prevalece durante a instalação; senão mantém o valor JSON existente, ou 300 segundos. Não executa configuração como shell. Mudanças posteriores no arquivo local exigem nova validação pelo instalador.
- Mantém limites por hora, recuperação persistida, alertas detalhados, idempotência e rollback de arquivos. Exceção/recusa de uma ação interrompe a recuperação e notifica, sem repetir partidas indefinidamente.

## Manutenção e outros projetos

Todos os caminhos de ação usam /run/mkauth-guardian-action.lock, mantendo também os locks individuais/globais. O RADACCT Integrity e outros projetos devem usar o mesmo flock exclusivo durante a manutenção. Filhos de serviço não herdam os descritores do Guardian. Enquanto o lock está ocupado, continuam amostras somente leitura, sem intervenções.

Antes de iniciar recuperação RADIUS, identifica ALTER/OPTIMIZE/REPAIR/CREATE INDEX em execução, scripts nativos de backup/upgrade, mysqldump e logrotate. Rotinas personalizadas precisam aderir ao lock compartilhado; não é possível reconhecer toda manutenção arbitrária pelo nome do processo. Não mistura limpeza RADACCT, recriação de UNIQUE, reconcile PPPoE ou Dashboard neste instalador.

O protector preserva collations já comentadas nos formatos históricos, valida a collation real e comenta somente ALTER redundante exato. Preserva proprietário/permissões, cria backup e recusa alteração concorrente. Cancelamento de DDL em espera é opcional, apenas collation comprovadamente redundante, com identidade QUERY_ID reconfirmada e evidência anterior ao cancelamento. Não cancela ALTER legítimo de índice/engine nem recria UNIQUE.

## Compatibilidade e opções

Requer root, Python 3.7+, Linux x86_64 com pidfd_open/pidfd_send_signal, ferramentas de serviços e ss. MariaDB, datadir /var/lib/mysql e scripts/versões reconhecidos são validados; não há garantia para toda versão MK-AUTH. SysVinit usa service; não depende exclusivamente de systemctl/journalctl. PHP não é substituído.

Sem argumentos, instala/habilita o monitor. --dry-run simula sem Telegram ou alterações. --non-interactive preserva os valores sem perguntas. Para migração, pode combinar:

```
--quiesce-reviewed-legacy --coordinate-native-mariadb --cancel-redundant-radius-ddl
```

--quiesce-reviewed-legacy é opcional e só pausa entradas cron já revisadas. Guarda originais e hashes antes da pausa, aguarda até 120 segundos pelo término natural dos processos, inclusive shells de cron ainda em sleep, e mantém a pausa durante a transação. Não restaura cron entre a espera e a aquisição dos locks. Timeout/falha restaura o original se ninguém o alterou; divergência exige revisão. Não mata processos nem exclui locks. Rollback principal guarda o cron original, não o temporariamente pausado. Recuperação já em andamento adia a instalação.

--coordinate-native-mariadb coordena apenas init/cron revisados, incluindo atualização do helper antigo reconhecido. O cron coordenado usa caminho somente de início: não executa a antiga checagem PHP capaz de reiniciar serviços e não inicia se já houver daemon, launcher ou listener. --upgrade-reviewed-sqlippool permanece opcional e pode reiniciar apenas o RADIUS; exige revisão binária exata e respeita manutenção. Falha de TERM impede a troca sem SIGKILL automático.

As opções antigas --restart-database-on-persistent-queue e --allow-sigkill-exact-* são aceitas para compatibilidade, mas não reativam a política antiga no caminho automático. O instalador informa a mudança. Não usar opções antigas como evidência de autorização para parar um banco saudável.

## Backup e logs

Sem --limit-native-backup-10m, preserva configuração/geradores de backup existentes. A opção explícita conserva o orçamento de 600 segundos para a tarefa nativa iniciada pelo wrapper revisado; timeout não prova travamento. Nunca inicia segundo dump ou fallback, não altera horários/pausas e não reinicia banco para resolver backup. Somente o grupo da tarefa criada pode ser encerrado conforme esse orçamento. Rotinas personalizadas ou atualizações externas não são encerradas pelo Guardian. Não há certificação universal de restauração .maz.

Leitura incremental de radius.log limitada a 1 MiB por amostra, com impressão digital curta do ponto anterior para detectar copytruncate no mesmo inode, inclusive se o arquivo já cresceu novamente. Não publica linhas de clientes.

mkauth-guardian-diagnose-logs realiza diagnóstico somente leitura de regras duplicadas, backups na pasta de configurações, logs grandes, estado incompleto e ausência do agendamento diário padrão. Ausência de uma entrada de estado não prova a causa da falha. Validar sintaxe completa com logrotate -d. O Guardian não instala rotação horária global, não faz copytruncate e não remove logs antigos; retenção/rotação ficaram no projeto separado solicitado pelo operador.

## Atualização gradual e validação

1. Conferir SHA256 do instalador imutável e executar bash -n.
2. Simular no laboratório, depois aplicar sem reinício de serviços pelo caminho normal. A opção de troca SQLIPPool é uma exceção explícita.
3. Usar um servidor piloto com perfil revisado. Conferir versão, Telegram, cron, estado, SELECT 1 e processo/portas RADIUS.
4. Observar manutenção autorizada, próximo backup e comportamento real; liberar pequenos lotes somente após essa observação.
5. Testes automatizados não certificam corrupção, armazenamento, accounting fim a fim nem recuperação universal. Não provocar falhas destrutivas em produção para testar.

Nenhuma atualização desta candidata foi aplicada automaticamente à INFOSEG ou ao DIGITAL durante a consolidação. Fontes privadas foram utilizadas apenas para revisão de hashes; não acompanham o pacote público.

## Rollback

O instalador informa /root/mkauth-normal-recovery-backups/DATA-PID. Se houver ajuste nativo, também informa /root/mkauth-native-coordination-*. Copiar o pacote extraído informado na instalação antes de reverter módulos.

Primeiro simular a reversão da coordenação nativa, caso aplicada por esta versão:

```
python3 /usr/local/lib/mkauth-guardian-recovery/native_rollback.py /root/mkauth-native-coordination-EXEMPLO --expected-provider 'NOME EXATO'
```

Revisar a simulação e repetir com --apply se autorizado. Não reinicia serviços; recusa hashes divergentes, destinos fora da lista, manutenção ou recuperação ativa. Backups nativos antigos sem novos hashes exigem revisão manual.

Depois usar rollback.py do pacote extraído para o backup principal, primeiro sem --apply, com --expected-provider. Ele recusa remover módulos ainda necessários à coordenação nativa. --apply é uma decisão explícita: restaura também comportamento e agendamentos antigos, que podem voltar a reiniciar o banco. Não reverte automaticamente comentários SQL nem operações anteriores de dados. Não excluir locks para contornar uma recusa.

## Desativação opcional de run_cgnat

Use --disable-run-cgnat apenas em instalações que não utilizam essa integração. O padrão preserva CGNAT. A opção comenta chamadas isoladas e, no formato nativo reconhecido, um bloco de início de accounting cujo único efeito é chamar run_cgnat. Preserva SQL, SQLIPPool, filtros e outras ações. Não edita a definição em mods-available/exec. Expansões/condições complexas são recusadas para revisão, sem apagar blocos genericamente.

Revisa sites-available e sites-enabled dentro da base detectada, deduplica symlinks, recusa destinos fora da base e arquivos inseguros. Backup privado e manifesto em /root/mkauth-run-cgnat-*/backup, com hashes, proprietário e permissões. Valida com o binário FreeRADIUS -d BASE -XC (log privado e execução limitada). Somente se os arquivos mudaram e a validação passou, faz parada TERM no PID reconfirmado e início único do RADIUS. MySQL não é reiniciado. Não utiliza pkill ou SIGKILL; se o processo não encerrar ou a partida ficar pendente, exige revisão.

Falha de validação restaura os arquivos sem reiniciar. Falha de ativação restaura a configuração e tenta restabelecer o RADIUS original sem sobrepor uma partida pendente. Se outro administrador alterar os arquivos, não os sobrescreve no rollback. Nenhuma chamada encontrada ou reaplicação já corrigida não reinicia serviços. O rollback principal do Guardian não reativa automaticamente CGNAT; seus backups são separados. Não combinar esta opção com a troca de SQLIPPool na mesma execução.

Compatibilidade de sites CGNAT: aceita root sem escrita pelo grupo/outros, ou conta local freerad:freerad com modo 600/640. Preserva UID/GID e modo; nao executa chown/chmod geral.

## Instalacao candidata 2026.12.10.1

Veja INSTALLATION-PHASES.md para diario, consulta offline e retomada. Falha parcial nao e revertida globalmente de forma cega; fica registrada e exige revalidacao explicita. Sem novas funcoes AUTO de otimizacao. CGNAT preservado salvo --disable-run-cgnat explicitamente solicitado.

## Compatibilidade 2026.12.11.1

Veja SOURCE-COMPATIBILITY.md. Variacoes inofensivas de layouts revisados sao reconhecidas sem cadastrar cada novo hash. Scripts desconhecidos nao sao executados ou aceitos automaticamente.

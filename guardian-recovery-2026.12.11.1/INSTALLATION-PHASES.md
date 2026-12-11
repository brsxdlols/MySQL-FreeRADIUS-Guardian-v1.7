# Instalacao por etapas com registro duravel

O frontend serializa a execucao pelo lock privado installations/frontend.lock, com FD nao herdavel. Os locks existentes do nucleo, coordenacao e manutencao continuam obrigatorios e nao sao removidos.

Estado: /var/lib/mkauth-guardian-recovery/installations/current.json. Historicos anteriores: installations/history/<id>.json. Arquivos privados de root, modo 600, diretorios 700. Registra pacote, opcoes, hash do provedor, fases, tipo de falha e caminhos de backup. Nao registra token, senha, conteudo de configuracao ou texto bruto de excecoes.

Fases: core, enhancements (se solicitado), cgnat (se solicitado), verification. Antes de cada efeito, persiste running; apos conclusao, complete. Falha conhecida fica incomplete/failed. Nao ha sucesso global nem Telegram de sucesso antes da confirmacao final de banco, RADIUS e cron. Disponibilidade nao e comprovacao funcional de accounting ou de novas autenticacoes.

Consulta offline: bash /root/instalador-guardian-recovery.sh --show-install-state. Nao consulta banco nem servicos, mas o extrator executa autotestes locais antes da interface. Para consultar diretamente sem extrator: python3 <diretorio-do-pacote>/install_frontend.py --show-install-state.

Retomada: repetir o MESMO pacote e as MESMAS opcoes funcionais com --resume-install. Revalida e repete idempotentemente as fases; nao pula verificacoes so porque uma etapa anterior estava completa. Preserva o diario anterior. Sem pendencia, ou com provedor/pacote/opcoes diferentes, recusa. Etapa running sem resultado, timeout, partida de servico pendente ou interrupcao do operador exige revisao manual; nao se remove o diario para contornar.

O diario nao torna todas as alteracoes globalmente atomicas. Backups e rollback locais de cada etapa permanecem. Nao desfaz automaticamente o nucleo quando uma etapa complementar falha: isso poderia reativar rotinas antigas concorrentes. Arquivos aplicados e pendencias ficam explicitamente registrados.

Simulacao (--dry-run) nao cria diario nem lock do frontend. Telegram falho e tratado separadamente apos a configuracao, sem declarar entrega inexistente.

Sem mudancas em producao nesta entrega; candidato requer piloto. Nao inclui os otimizadores automaticos ainda em desenvolvimento.

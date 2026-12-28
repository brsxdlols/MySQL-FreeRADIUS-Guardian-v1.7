# Mesmo comando, selecao segura do backup

Candidata 2026.12.14.3. Com --limit-native-backup-10m, o instalador limita a rota nativa reconhecida a 600 segundos. Quando encontra exatamente um script personalizado simples, de propriedade root, sem escrita por grupo/outros, ao lado apenas das transferencias nativas conhecidas, preserva a rotina e informa que o limite NAO foi aplicado. Nao executa nem modifica o script personalizado. Rotas multiplas, misturadas ou ambiguas continuam recusadas. Nenhum dump alternativo e criado.

Nao e necessario trocar o comando por --preserve-custom-backup. Essa opcao permanece por compatibilidade.

Uma tentativa anterior com falha conhecida apenas no core, sem backup de aplicacao registrado, pode ser substituida automaticamente somente apos simulacao integral aprovada sob o lock da interface, com o mesmo provedor. O registro anterior e arquivado integralmente. Interrupcoes e resultados incertos continuam exigindo revisao; nenhum lock e removido e nenhum rollback cego e executado. --resume-install continua sujeito a identidade exata.

Entradas de nome com caracteres de controle sao recusadas com ate tres oportunidades para corrigir, mantendo a configuracao anterior intacta.

Validacao LALMEIDA: simulacao com o comando habitual, incluindo --limit-native-backup-10m, sem alteracoes nos arquivos amostrados nem nas identidades dos servicos. Limite do backup personalizado permanece pendente de homologacao. Nenhuma instalacao em producao realizada.

Na retomada automatica durante aplicacao autorizada, --quiesce-reviewed-legacy tambem permite pausar temporariamente os agendamentos legados revisados para a revalidacao. A etapa nao aplica o pacote: espera o termino natural, obtem locks, valida o plano e restaura o cron ao sair. Falha nao substitui o diario anterior. Uma simulacao comum --dry-run continua sem pausar cron. Erros BUSY agora identificam o lock ou motivo concreto.

Compatibilidade 2026.12.20.3: a linha simples e exata /opt/mk-auth/scripts/backup_telegram.php integra os agendamentos auxiliares preservados. O Guardian nao executa nem altera esse script e nao cria outra geracao de backup. O gerador nativo reconhecido continua com limite de 600 segundos; dois geradores ou comandos misturados continuam recusados.

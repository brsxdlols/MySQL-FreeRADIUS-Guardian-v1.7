# Mesmo comando, selecao segura do backup

Candidata 2026.12.14.2. Com --limit-native-backup-10m, o instalador limita a rota nativa reconhecida a 600 segundos. Quando encontra exatamente um script personalizado simples, de propriedade root, sem escrita por grupo/outros, ao lado apenas das transferencias nativas conhecidas, preserva a rotina e informa que o limite NAO foi aplicado. Nao executa nem modifica o script personalizado. Rotas multiplas, misturadas ou ambiguas continuam recusadas. Nenhum dump alternativo e criado.

Nao e necessario trocar o comando por --preserve-custom-backup. Essa opcao permanece por compatibilidade.

Uma tentativa anterior com falha conhecida apenas no core, sem backup de aplicacao registrado, pode ser substituida automaticamente somente apos simulacao integral aprovada sob o lock da interface, com o mesmo provedor. O registro anterior e arquivado integralmente. Interrupcoes e resultados incertos continuam exigindo revisao; nenhum lock e removido e nenhum rollback cego e executado. --resume-install continua sujeito a identidade exata.

Entradas de nome com caracteres de controle sao recusadas com ate tres oportunidades para corrigir, mantendo a configuracao anterior intacta.

Validacao LALMEIDA: simulacao com o comando habitual, incluindo --limit-native-backup-10m, sem alteracoes nos arquivos amostrados nem nas identidades dos servicos. Limite do backup personalizado permanece pendente de homologacao. Nenhuma instalacao em producao realizada.

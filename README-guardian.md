# Endereco fixo do Guardian

URL fixa: https://raw.githubusercontent.com/brsxdlols/MySQL-FreeRADIUS-Guardian-v1.7/main/install.sh

O bootstrap baixa um manifesto pequeno do canal escolhido e resolve um instalador por commit Git imutavel. Verifica SHA256 e sintaxe antes de executar. Preserva o terminal para perguntas do instalador e encaminha opcoes sem eval ou shell concatenado. Falhas de download, manifesto, hash ou sintaxe impedem execucao. Codigo de saida do instalador e preservado.

Canais:

- approved (padrao): somente versao homologada/promovida explicitamente. Atualmente indisponivel; recusa executar em vez de apresentar uma candidata como estavel.
- candidate: uso explicito com --channel candidate. Aponta atualmente para a candidata 2026.12.20.3, com 393 testes e simulacao de laboratorio aprovados. Nao e homologacao geral.

O usuario nao precisa mudar a URL quando o manifesto do canal for promovido. O bootstrap e o manifesto sao controlados pelo repositorio; SHA256 verifica integridade/consistencia do payload e nao substitui a confianca no repositorio.

Nao atualizar manifestos por ordem de commits, data ou descoberta automatica de arquivos. Para promover: revisar testes e homologacao, conferir commit/arquivo/SHA256 reais, atualizar manifesto correspondente em revisao separada, executar os testes de distribuicao e validar simulacao. Nunca promover automaticamente candidate para approved. Manter versoes fixadas anteriores para rollback.

Sem --dry-run, as opcoes sao encaminhadas a instalacao normal do pacote. --dry-run so simula; nao e seguido de instalacao automatica pelo bootstrap. CGNAT preservado por padrao; otimizadores AUTO ainda nao incluidos.

Downloads sao privados em /root/guardian-download.*/. A copia verificada fica preservada para auditoria/reexecucao offline. Somente o pequeno script Python temporario criado por esta execucao e removido ao sair; backups e arquivos preexistentes nao sao apagados.

A entrada canonica e main/install.sh e os manifestos ativos ficam em main/channels/. O endereco antigo distribution/install.sh e mantido como compatibilidade, consultando os mesmos manifestos da main. Arquivos historicos versionados e commits anteriores permanecem preservados. Uma URL fixada em commit antigo nunca recebe codigo novo: troque uma vez para a entrada canonica e mantenha esse comando.

Mesmo comando: --limit-native-backup-10m limita a rota nativa reconhecida e preserva automaticamente um backup personalizado simples, informando que o limite nao foi aplicado. Rotas ambiguas continuam recusadas. Falha anterior conhecida somente no core passa por nova simulacao integral antes da retomada automatica; historico preservado. Resultados incertos continuam exigindo revisao.

Retomada com --quiesce-reviewed-legacy: a revalidacao pode pausar temporariamente apenas cron legado revisado, aguardar termino natural e restaurar o cron antes de sair. O pacote so e aplicado depois da revalidacao aprovada. --dry-run comum permanece sem pausa. Falhas mostram o motivo concreto; diario anterior e locks sao preservados.

FreeRADIUS preso apos TERM: a candidata 2026.12.20.2 habilita a recuperacao controlada no comando habitual, sem flag adicional. Se o processo nao sair apos 90 segundos, permite uma tentativa de SIGKILL exato; MySQL ativo continua sem sinais/parada. A excecao administrativa opcional --radius-term-only desabilita o sinal forcado quando explicitamente solicitada.

Protecao contra repeticao: se a fila persistir apos recuperar o RADIUS, outra recuperacao pela mesma fila fica bloqueada ate quatro amostras saudaveis. Banco sem resposta, bloqueio SQL ou manutencao adiam sinais e partida; a verificacao automatica continua. ALTER redundante revisado e tratado antes de decidir recuperar o RADIUS. Nenhum reinicio de banco ativo e autorizado por essa politica.

Compatibilidade de backup: a linha simples e exata /opt/mk-auth/scripts/backup_telegram.php e preservada ao lado das transferencias USB/FTP/e-mail/Mega/OneDrive. O Guardian nao executa nem altera esse script. Mantem um unico gerador nativo com limite de dez minutos e recusa dois geradores ou comandos misturados.

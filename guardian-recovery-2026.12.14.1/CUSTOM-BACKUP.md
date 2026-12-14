# Backup personalizado e tentativa anterior recusada

Versao candidata 2026.12.14.1. Nao representa homologacao geral.

O cron pode chamar um wrapper que executa o backup nativo e depois integra addons ao arquivo .maz. Substituir essa chamada pelo gerador nativo direto pode perder a integracao. O instalador continua recusando aplicar o limite nativo de 600 segundos a uma rota desconhecida.

`--preserve-custom-backup` preserva scripts e agendamentos de backup e permite atualizar somente o Guardian. E mutuamente exclusivo com `--limit-native-backup-10m`. O backup personalizado fica SEM limite de dez minutos pelo Guardian; a mensagem final e o Telegram informam essa pendencia. Nenhum segundo dump e gerado.

`--supersede-failed-core` permite substituir uma tentativa anterior somente quando ha falha conhecida, com codigo 2 ou 3, apenas na fase core, sem local de rollback registrado, para o mesmo provedor. Antes de criar a nova tentativa, executa simulacao integral do plano atual sob lock da interface. O registro anterior e arquivado integralmente. Etapas interrompidas, resultados incertos e complementos parcialmente aplicados continuam exigindo revisao. A aplicacao repete as verificacoes sob os locks do nucleo; nao ha remocao de lock nem rollback cego.

Validacao LALMEIDA em 14/12/2026: simulacao retornou zero; arquivos amostrados, cron de backup, scripts personalizados, diario anterior e identidades dos servicos permaneceram iguais. Nenhuma instalacao nem reinicio foi realizado nessa validacao. Conteudo de addons, chaves e credenciais nao integra o pacote publico.

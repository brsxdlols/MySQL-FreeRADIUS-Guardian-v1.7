# Validação — 05/12/2026

Mantém a suíte anterior do Guardian e adiciona cenários de run_cgnat: chamada isolada, bloco nativo exclusivo, bloco com outras ações, comentários/literais, formas complexas recusadas, idempotência, symlinks, permissões, validação rejeitada, rollback e falhas de ativação/TERM/partida pendente. A interface é testada em simulação e em falha do instalador principal, sem aplicar configurações.

Os autotestes são executados no pacote embarcado em Linux/Python 3.7, sem executar a interface de instalação nem acionar serviços. Não foi aplicada automaticamente a desativação em produção. Validar perfil real em piloto antes de distribuição; não há garantia de reconhecimento de toda configuração personalizada.

Resultado anterior: 287 testes aprovados em 14,362 segundos no pacote embarcado. O modelo nativo coletado anteriormente também foi validado quanto à transformação e idempotência.

Compatibilidade 2026.12.05.3: 291 testes aprovados em 14,110 segundos, incluindo conta ausente, proprietario/grupo divergente, modos recusados e preservacao real de UID/GID/modo freerad em transacao.

2026.12.05.3: 293 testes aprovados em 14,508 segundos. Migracao do auxiliar exato de novembro validada; variante modificada permanece recusada.

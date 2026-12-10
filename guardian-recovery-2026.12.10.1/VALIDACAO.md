# Validacao — candidata 2026.12.10.1

330 testes do pacote embarcado passaram em Linux/Python 3.7 em 19,257 segundos. Incluem todos os testes anteriores, compatibilidade SPEEDIFY, cron pausado, coordenacao parcialmente aplicada, diario persistente, processo interrompido, retomada, concorrencia, falha complementar, validacao final e rollback que preserva alteracoes externas.

Simulacao completa no Demo com --dry-run --non-interactive --quiesce-reviewed-legacy --coordinate-native-mariadb --limit-native-backup-10m: codigo 0, sem aplicacao de arquivos, sem envio Telegram e sem reinicio de servicos. O primeiro ensaio recusou a combinacao init coordenado/cron nativo; a candidata agora reconhece esse estado exato e os testes cobrem a migracao.

Nao houve instalacao real em producao, homologacao de otimizador automatico, OOM real, downgrade de hardware, restauracao .maz ou acompanhamento de 24h. Candidata requer piloto antes de distribuicao geral.

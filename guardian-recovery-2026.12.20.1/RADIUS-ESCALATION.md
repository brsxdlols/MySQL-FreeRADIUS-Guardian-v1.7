# Autorizacao local para RADIUS preso apos TERM

A candidata 2026.12.20.1 mantem o encerramento forcado automatico desabilitado por padrao. Somente uma configuracao local com enabled=true, automatic_radius_sigkill=true e allow_sigkill_exact_radius=true (booleanos JSON) habilita a tentativa controlada. Flags antigas isoladas e strings nao autorizam a acao. Atualizacoes preservam uma autorizacao local ja existente; nao habilitam outros servidores.

O Guardian envia TERM ao processo exato, aguarda 90 segundos e, se ele continuar vivo e a identidade for reconfirmada, reserva e tenta KILL uma unica vez por incidente. A identidade usa PID, instante de inicio e executavel aprovado, com pidfd e marcador duravel antes do sinal. A autorizacao local e relida antes de KILL. A instancia nova so pode iniciar depois da saida do processo antigo e das verificacoes de processo/portas existentes.

O MySQL ativo nao recebe sinais nem e reiniciado por fila. Falhas de identidade, evidencia ou processo que continua vivo apos KILL bloqueiam partida duplicada e geram alerta. Um timeout conhecido de TERM pode retomar automaticamente depois de autorizacao local; outras falhas manuais continuam exigindo revisao. Limites de manutencao, cooldown e frequencia de recuperacao continuam em vigor.

Essa politica pode descartar requisicoes RADIUS e accounting em andamento. Nao garante recuperacao de falha no kernel, armazenamento ou hardware. Testes usam processos simulados/backend de laboratorio; nao provocam indisponibilidade em clientes para testar KILL.

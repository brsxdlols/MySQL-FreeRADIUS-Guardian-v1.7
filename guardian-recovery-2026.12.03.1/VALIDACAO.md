# Validação — 03/12/2026

A suíte anterior de 255 testes passou em Linux/Python 3.7 no Demo sem instalar o Guardian nem acionar serviços. Esta candidata final acrescenta reconhecimento de manutenção externa, recusa de ações, auxiliar de saúde revisado, drain de cron e rollback nativo; conferir o resultado final do pacote embarcado e do CI no commit publicado.

Cobertura: banco saudável com fila, banco vivo sem resposta, ausência confirmada, manutenção/lock ocupado, não herança de descritores, PID reutilizado, TERM que não encerra, cooldown, falha de início, migração/rollback/idempotência, perfis revisados, picos 85/72/53 sem recuperação prematura, truncamento e recrescimento no mesmo inode, janela de leitura limitada, protector e collation diferente.

Não foram provocadas falhas nem realizadas instalações de produção na INFOSEG ou DIGITAL. Logs e fontes privados não são publicados. Restauração completa .maz, falha histórica de segmentação, próximo backup e homologação operacional em diferentes perfis continuam dependentes de validação própria. Rotação e retenção de logs não foram alteradas.

## Resultado do pacote final

265 testes passaram em Linux/Python 3.7 no Demo. O teste executou extração, checksums e a suíte real embarcada, sem chamar a interface de instalação e sem acionar serviços. O CI do commit publicado repete a validação em contêiner sem rede. Não houve atualização de produção.

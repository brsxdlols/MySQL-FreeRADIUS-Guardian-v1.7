# Testes de desenvolvimento — 10/12/2026

CI inicial identificou normalizacao CRLF/LF na fixture historica; teste corrigido para reconstruir os bytes exatos CRLF, sem flexibilizar hashes. Manifesto usa UTF-8/LF publicado.

330 testes passaram no pacote embarcado final em 19,257 segundos em Linux/Python 3.7 no laboratorio Demo. Executados somente testes em diretorio temporario, sem chamar a interface de instalacao ou servicos reais. Cenarios usam fixtures, mocks e processos descartaveis para validar heranca/nao heranca de descritores e locks reais.

O primeiro empacotamento somente de arquivos .py omitiu fixtures nao Python e falhou em 14 casos por ausencia de arquivos; o pacote de teste foi corrigido para incluir todos os recursos. A suite completa passou depois. Isto foi falha do empacotamento de teste, nao homologacao nem alteracao em producao.

Segunda etapa: diario duravel, retomada explicita, verificacao final, coordenacao parcial e rollback com protecao contra alteracao externa. Simulacao completa no Demo terminou com codigo 0 sem aplicar arquivos ou enviar Telegram. Uma interrupcao real de processo e testada sem servicos de producao.

A coleta na SPEEDIFY foi somente leitura via SFTP. Fontes/credenciais privadas nao sao publicadas. Nao foram testados OOM real, recuperacao destrutiva, otimizacao de memoria, downgrade de hardware, restauracao .maz ou acompanhamento de 24h. Esses criterios continuam pendentes.

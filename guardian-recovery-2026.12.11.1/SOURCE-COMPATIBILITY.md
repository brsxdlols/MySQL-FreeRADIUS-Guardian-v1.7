# Reconhecimento de fontes — 2026.12.11.1

Nao aceita hashes arbitrarios. Reconhece arquivos exatos previamente revisados ou layouts equivalentes revisados para aquele destino. O codigo antigo nunca e executado para identificacao.

A normalizacao shell-format-v1 aceita comentarios fora de literais, linhas vazias, indentacao e CRLF/LF. Preserva comandos, argumentos, literais, redirecionamentos e interpretador. Construcoes complexas nao sao interpretadas genericamente: usam hash exato anterior ou modelo de linhas revisado.

No modelo de linhas, regioes opacas exigem bytes exatos (salvo CRLF/LF): nao se removem comentarios, espacos ou linhas dentro de strings/comandos multilinha. Os intervalos sao definidos durante revisao da fonte, nunca aprendidos de um arquivo desconhecido durante instalacao. Manifesto guarda somente identificadores/digests de modelo, nao codigo com credenciais. Funcoes de matricula sao ferramentas para mantenedores, nao autorizacao automatica.

Perfil health-watchdog-counted-v1 revisado no auxiliar do CONECTA NET; SHA original 415533f646837922435c2b7506b1d1f4741a0a76b3d2f8c0e6ac38b3cf291ac0. Nao foi simplesmente adicionado ao allowlist de hashes brutos: a classificacao reconhece o modelo e variacoes externas de formatacao sem nova versao. Bloco de comando entre aspas e padroes case permanecem exatos. Nao se reutiliza sua logica antiga de restart.

Leitura exige arquivo regular de root, sem escrita por grupo/outros, sem symlink/hardlink inesperado e ate 128 KiB. Faz revisao novamente apos adquirir locks e confere o digest exato imediatamente antes de substituir um script. Alteracoes concorrentes sao preservadas e a instalacao recusa prosseguir.

O cron aceita uma gramatica limitada de logging + timeout 120 + caminho conhecido + redirecionamento a log. Substituicao de comando permitida somente no timestamp date exato revisado; mensagens sao limitadas a caracteres literais e rc=$? opcional. Consome todos os tokens: comandos extras, eval, shells arbitrarios, redirecionamentos diferentes ou scripts desconhecidos nao sao aceitos. Crons sem referencia a Guardians permanecem inalterados. Parser testado em Python 3.7, onde whitespace_split nao pode ignorar pontuacao.

Backups, configuracoes locais, pausas de cron, locks e politicas de recuperacao permanecem. O novo layout nao concede permissoes de kill/restart adicionais. Scripts personalizados com comportamento diferente continuam exigindo revisao; nao ha compatibilidade universal por nome de arquivo.

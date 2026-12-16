# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não lançado]

### Corrigido
- Ícones do menu lateral apareciam como quadrados: a fonte geral do tema substituía a
  fonte de ícones do Windows. A saída de SFC/DISM também volta a usar fonte
  monoespaçada.

### Adicionado
- Entrega 6 (Distribuição): executável compilado com Nuitka (pasta autônoma, sem
  Python), instalador Inno Setup por usuário (sem administrador; a desinstalação mantém
  os dados do usuário) e versão portátil em zip, que guarda os dados ao lado do
  executável quando existe `portable.flag`.
- `--self-test <arquivo.json>`: autoteste do executável, que monta a janela inteira sem
  exibi-la e não altera nada.
- Workflow "Build do executável" no GitHub Actions: compila, roda o autoteste, testa o
  auxiliar elevado compilado (leitura SMART), gera zip e instalador, instala, testa e
  desinstala conferindo que os dados do usuário ficam.
- Entrega 5 (Ferramentas e Configurações): ponto de restauração (pelo auxiliar
  elevado), troca de plano de energia com "voltar ao anterior", limpar cache de DNS e
  atalhos para 10 ferramentas do próprio Windows.
- Discos: leitura dos contadores SMART (temperatura, desgaste, horas ligado, erros não
  corrigidos) pelo auxiliar elevado; campos que o disco não informa aparecem assim.
- Temperatura da placa de vídeo NVIDIA no Início, opcional e desligada por padrão, pelo
  nvidia-smi do driver de vídeo (nenhum driver é instalado). Temperatura do processador
  fica para depois do teste do PawnIO.
- Configurações: histórico de operações a partir da auditoria, com desfazer para
  inicialização e plano de energia.
- Entrega 4 (Diagnóstico e Discos): auxiliar elevado de propósito único, aberto com UAC
  a cada operação, com lista fechada de comandos do próprio Windows (SFC, DISM, defrag,
  CHKDSK), validação da unidade e auditoria.
- Diagnóstico somente leitura: reinicialização pendente, última atualização instalada,
  serviços essenciais, proteção antivírus, saúde dos discos, TRIM e eventos dos últimos
  7 dias (telas azuis, erros de disco, WHEA, desligamentos inesperados). Cada item mostra
  valor, critério e orientação; o que não pôde ser lido aparece como "Não verificado".
- Integridade do Windows: verificar (SFC /VERIFYONLY, DISM /CheckHealth e /ScanHealth)
  separado de reparar (SFC /SCANNOW, DISM /RestoreHealth), sempre com confirmação.
- Discos: discos físicos (SSD/HD, conexão, saúde), unidades, TRIM, análise de
  fragmentação, verificação de erros somente leitura e otimização por tipo: TRIM para
  SSD, desfragmentação só para HD confirmado (verificado de novo pelo auxiliar).
- Entrega 3 (Inicialização e Processos): lista de programas de inicialização (Run do
  usuário e do computador, 32 bits, pastas Inicializar, RunOnce e tarefas agendadas),
  com fabricante, descrição, versão e local da configuração.
- Desativar e reativar pelo mesmo mecanismo do Gerenciador de Tarefas
  (`StartupApproved`), sem apagar a entrada original, com backup do valor anterior e
  auditoria. Windows Security, RunOnce e tarefas agendadas ficam somente leitura.
- Processos: tabela com ordenação, filtro, destaque de consumo alto, detalhes, abrir o
  local do arquivo e encerrar com confirmação. Processos essenciais do Windows
  (incluindo os marcados como críticos pelo próprio Windows), de segurança e o próprio app
  não podem ser encerrados; o processo é verificado de novo antes de encerrar.
- Início: contagem real de programas na inicialização e recomendação acima de 15 ativos.
- Entrega 2 (Limpeza e Privacidade): análise das 8 categorias de limpeza com estimativa
  de espaço, seleção por categoria, lista de arquivos antes da remoção, confirmação com
  o que pode ou não ser desfeito, envio para a Lixeira por padrão e relatório HTML.
- Privacidade: histórico (navegadores Chromium) e cache de navegadores, temporários.
  Cookies, senhas e sessões nunca são removidos; navegadores abertos bloqueiam a categoria.
- Guardião: regras por nome exato, extensão e profundidade; esvaziar a Lixeira com
  aprovação própria; progresso e cancelamento.
- Entrega 1 (Interface e Dashboard): janela principal com menu lateral de 9 seções,
  temas claro, escuro e do sistema, transição discreta entre páginas.
- Serviço de monitoramento em thread própria (CPU, memória, atividade e espaço em disco,
  tempo ligado, processos).
- Dashboard com cards, gráfico de CPU e memória dos últimos 60 s, unidades e indicador
  de saúde com critérios verificáveis e visíveis ao usuário.
- Configurações: tema, intervalo de atualização e acesso à pasta de dados.
- Páginas de módulos futuros identificadas como "em desenvolvimento", sem botões fictícios.
- Entrega 0 (Fundação): estrutura do projeto, configuração de ferramentas e CI no Windows.
- Núcleo de segurança: Plano/Aprovação, política de proteção, Guardião de operações,
  auditoria em SQLite e JSON Lines, detecção de privilégios, configurações e logs.
- Adaptadores do Windows: pastas conhecidas (`SHGetKnownFolderPath`) e envio para a Lixeira.
- Testes de segurança que garantem que arquivos pessoais e do sistema não são removidos.

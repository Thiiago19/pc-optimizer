# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não lançado]

### Adicionado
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

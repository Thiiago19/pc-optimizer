# Arquitetura

O planejamento completo (tecnologias, riscos e roadmap) está no documento da Fase 1,
compartilhado no projeto. Este arquivo resume o que já existe no código.

## Camadas

1. **ui/**: interface PySide6, padrão MVVM leve. Nunca chama APIs do Windows.
2. **modules/**: cada funcionalidade tem `scanner` (só lê e gera um `Plan`) e
   `executor` (entrega o Plano aprovado ao Guardião).
3. **core/**: segurança e infraestrutura.
4. **winsys/**: adaptadores finos para o Windows, cada um com interface (`Protocol`)
   e versão falsa para testes.

## Fluxo de qualquer ação destrutiva

Analisar → `Plan` → revisão do usuário → `Approval` → Guardião revalida cada item →
remove (Lixeira por padrão) → auditoria → relatório.

## Guardião (`core/guardian.py`)

Antes de cada remoção, na ordem:

1. A regra do item existe.
2. O caminho é absoluto.
3. O caminho real (links, junções e nomes 8.3 resolvidos) não está em local protegido
   nem tem extensão pessoal, salvo extensão liberada pela própria regra.
4. O caminho real está dentro de uma pasta permitida pela regra e o nome bate com os
   prefixos da regra, quando houver.
5. O item é um arquivo comum, não um link nem ponto de reanálise.
6. Tamanho e data não mudaram desde a análise.
7. O arquivo tem a idade mínima exigida pela regra.

Qualquer falha resulta em item pulado ou recusado, nunca em remoção. Um Plano sem
aprovação, ou alterado depois de aprovado, é rejeitado por inteiro.

As regras de limpeza também são validadas ao criar o Guardião: nenhuma pode apontar
para dentro de um local protegido nem conter um.

## Auditoria (`core/audit.py`)

Eventos `plan_started`, `item`, `plan_finished`, `plan_rejected`, `startup_changed`,
`startup_change_failed`, `process_terminated` e `process_terminate_failed`, gravados em
`audit.sqlite3` e `audit.jsonl` dentro de `%LOCALAPPDATA%\PCOptimizer\audit`.

## Processos protegidos (`core/protection.py`)

`classify_process` classifica cada processo como crítico, segurança, o próprio app,
aviso (explorer) ou normal. Só os dois últimos podem ser encerrados, com confirmação.

## Monitoramento (`services/monitor.py`)

`MonitorService` roda um `Sampler` em uma `QThread` própria e publica um `SystemSnapshot`
no intervalo configurado (1 s por padrão). Todas as telas usam o mesmo snapshot. Unidades
de CD e de rede são ignoradas para a coleta nunca travar.

## Indicador de saúde (`modules/dashboard/health.py`)

O estado geral é o pior estado entre verificações objetivas. Cada verificação mostra o
valor medido e o critério:

| Verificação | Crítico | Atenção | Recomendação |
| --- | --- | --- | --- |
| Espaço na unidade do sistema | < 5% livre | < 10% livre ou < 15 GB | — |
| Uso de memória | — | > 90% por 5 min seguidos | — |
| Outras unidades | — | < 5% livre | — |
| Tempo ligado | — | — | ≥ 14 dias sem reiniciar |
| Programas na inicialização | — | — | > 15 ativos |

Saúde dos discos, integridade do Windows, atualizações e serviços entram com o
Diagnóstico (Entrega 4).

## Interface (`ui/`)

- `main_window.py`: menu lateral com as 9 seções e `QStackedWidget` de páginas.
- `theme.py`: paletas clara e escura, QSS próprio, ícones das fontes Segoe Fluent Icons
  (Windows 11) ou Segoe MDL2 Assets (Windows 10). O modo "sistema" acompanha o Windows.
- Módulos ainda não implementados usam `PlaceholderPage`, que diz em qual entrega chegam
  e não tem botões.

## Limpeza e Privacidade (`modules/cleaner/`, `modules/privacy/`)

`CleanupEngine.analyze` só lê o disco: percorre as raízes de cada regra sem seguir links
nem junções e passa cada arquivo por `Guardian.validate`. `build_plans` monta os Planos
das categorias escolhidas; a interface pede confirmação e cria as aprovações; `execute`
entrega tudo ao Guardião e o relatório HTML vai para `%LOCALAPPDATA%\PCOptimizer\reports`.

| Categoria | Pasta | Filtro | Idade mínima | Admin |
| --- | --- | --- | --- | --- |
| Temporários do Windows | `Windows\Temp` | — | 24 h | sim |
| Temporários do usuário | `%TEMP%` | — | 24 h | não |
| Cache de aplicações | `D3DSCache`, `INetCache`, `CrashDumps` | só `.dmp` em CrashDumps | 1 h / 24 h | não |
| Cache de navegadores | `Cache`, `Code Cache`, `GPUCache` (Chromium), `cache2` (Firefox) | navegador fechado | — | não |
| Lixeira | todas as unidades | aprovação própria, irreversível | — | não |
| Logs antigos | `Windows\Logs` | só `.log` e `.etl` | 30 dias | sim |
| Miniaturas | `Explorer` | só `thumbcache_*.db`, sem subpastas | — | não |
| Instalação | `SoftwareDistribution\Download` | — | 10 dias | sim |
| Histórico (Privacidade) | pasta do perfil Chromium | só `History`, `Visited Links`, `Top Sites`, `Shortcuts` e diários | — | não |

Lixeira e Histórico vêm desmarcados por padrão. O histórico do Firefox não é removido
porque fica no mesmo arquivo dos favoritos.

## Inicialização (`modules/startup/`, `winsys/registry.py`)

`StartupManager.scan` lê, sem alterar nada: `Run` do usuário (HKCU), do computador
(HKLM, visões 64 e 32 bits), as duas pastas Inicializar, `RunOnce` e tarefas agendadas
com gatilho de logon ou de inicialização. O estado ativo/desativado vem de
`Explorer\StartupApproved\{Run,Run32,StartupFolder}`, o mesmo usado pelo Gerenciador de
Tarefas (primeiro byte par = ativo).

`set_enabled` grava só nesse valor (`03 00 00 00` + FILETIME para desativar,
`02` + zeros para reativar). A entrada em `Run` e o atalho na pasta nunca são apagados.
Antes de cada escrita o valor anterior vai para `backups\startup.json`; o resultado vai
para a auditoria (`startup_changed` ou `startup_change_failed`). Entradas do Windows
Security, `RunOnce` e tarefas agendadas são somente leitura. Entradas do computador
(HKLM e pasta comum) exigem administrador; sem ele o Windows nega e nada muda.

## Processos (`modules/processes/`, `winsys/process_info.py`)

`ProcessManager.snapshot` usa `psutil` com CPU normalizada pelo número de núcleos.
Consumo alto: CPU ≥ 25% do processador inteiro ou memória ≥ 10% da RAM.
`IsProcessCritical` marca como crítico qualquer processo que o Windows protege, além da
lista por nome. `terminate` pede encerramento normal (não força), e antes confere se o
PID ainda é o mesmo processo (hora de criação) e se ele continua encerrável. Acesso
negado vira uma mensagem pedindo o app como administrador.

## Limitações conhecidas

- Tarefas agendadas e `RunOnce` são só consultadas nesta versão.
- Encerrar processo não força o fechamento: um programa que não responde em 5 s
  continua aberto e o app avisa.

- Pastas que exigem administrador são listadas como não analisadas; o auxiliar elevado
  chega na Entrega 4.
- Pastas vazias deixadas pela limpeza não são removidas.

- Envio para a Lixeira usa `SHFileOperationW`. Quando o arquivo não cabe na Lixeira,
  o Windows mostra um aviso antes de apagar definitivamente.
- A atividade de disco (% de tempo ocupado) depende dos contadores de desempenho do
  Windows; se estiverem desativados, o card mostra só as taxas de leitura e gravação.
- Detecção de pastas redirecionadas depende de `SHGetKnownFolderPath`; em caso de falha
  usa as variáveis de ambiente.

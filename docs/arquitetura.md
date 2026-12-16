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

Saúde dos discos, integridade do Windows, atualizações e serviços ficam no módulo
Diagnóstico, que roda sob demanda.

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

## Auxiliar elevado (`core/elevation.py`)

A janela nunca roda como administrador. Cada operação que exige privilégio abre o
próprio app em modo `--helper <operação> [unidade] <resultado>` com o verbo `runas`
(UAC). O auxiliar só aceita a lista fechada abaixo, valida a unidade (`^[A-Z]:$`), só
grava o resultado em `PCOptimizer\helper\result-<hex>.json` sem sobrescrever nada e
termina. Antes de desfragmentar, consulta de novo o tipo da unidade e recusa se não for HD.

| Operação | Comando | Altera o sistema |
| --- | --- | --- |
| Verificar arquivos do sistema | `sfc /VERIFYONLY` | não |
| Reparar arquivos do sistema | `sfc /SCANNOW` | sim |
| Consultar estado da imagem | `DISM /Online /Cleanup-Image /CheckHealth` | não |
| Verificar imagem | `DISM ... /ScanHealth` | não |
| Reparar imagem | `DISM ... /RestoreHealth` | sim |
| Analisar unidade | `defrag X: /A /V` | não |
| Otimizar SSD | `defrag X: /L` (TRIM) | sim |
| Desfragmentar HD | `defrag X: /D /V` | sim |
| Verificar erros | `chkdsk X:` (sem parâmetros: somente leitura) | não |
| Criar ponto de restauração | `powershell -NoProfile -Command Checkpoint-Computer -Description 'PC Optimizer' -RestorePointType MODIFY_SETTINGS` | sim |
| Ler dados SMART | consulta WMI `MSFT_StorageReliabilityCounter` dentro do auxiliar | não |

Eventos de auditoria: `elevated_started`, `elevated_finished`, `elevated_not_started`
(UAC recusado) e `elevated_failed`.

## Diagnóstico (`modules/diagnostics/`)

| Verificação | Fonte | Critério |
| --- | --- | --- |
| Reinicialização pendente | Registro (`RebootRequired`, `RebootPending`, `PendingFileRenameOperations`) | recomendação se houver |
| Última atualização | histórico do Windows Update (COM) | recomendação ≥ 40 dias, atenção ≥ 90 |
| Serviços essenciais | estado dos serviços (psutil) | atenção se parado ou desativado |
| Antivírus | Central de Segurança (`root\SecurityCenter2`) | atenção se nenhum ativo |
| Saúde dos discos | `MSFT_PhysicalDisk.HealthStatus` | alerta = atenção, falha = crítico |
| TRIM | `DisableDeleteNotification` | recomendação se desativado com SSD |
| Eventos (7 dias) | log Sistema | telas azuis e erros de disco: atenção a partir de 1 |

Nenhuma verificação altera o sistema. Uma verificação que falha aparece como
"Não verificado", nunca como "Tudo certo".

## Discos (`modules/disks/`)

Tipo e saúde vêm de `MSFT_PhysicalDisk`; unidades de `MSFT_Volume` ligadas aos discos por
`MSFT_Partition`. Unidade composta por discos de tipos diferentes conta como tipo
desconhecido e não recebe otimização.

## Ferramentas (`modules/tools/`)

- Plano de energia: `powercfg /list` (lido só por GUID, nome entre parênteses e `*`, em
  qualquer idioma) e `powercfg /setactive <GUID>` apenas para planos listados. O plano
  anterior fica guardado para "voltar ao anterior" e no Histórico.
- Cache de DNS: `ipconfig /flushdns`, sem privilégio.
- Atalhos: lista fechada de programas, consoles e páginas de Configurações do Windows.
  Não há atalho para Registro, Serviços ou Política de Grupo.
- Temperatura: opcional, desligada por padrão. NVIDIA via `nvidia-smi` (processo separado,
  vem com o driver de vídeo). Discos via contadores SMART. Processador: pendente (PawnIO).

## Histórico (`modules/history/`)

Montado a partir da auditoria; eventos por arquivo ficam de fora. Desfazer existe para
`startup_changed` (aplica o estado oposto na mesma entrada) e `power_plan_changed`
(reativa o plano anterior). Cada desfazer gera um evento `undo`.

## Distribuição (`packaging/`)

- `build.py` compila `packaging/launcher.py` com Nuitka 4.4.3 em modo standalone
  (pasta autônoma, não onefile: abre mais rápido e não extrai nada em `%TEMP%`), sem
  console, com o plugin do PySide6 e os módulos do pywin32 importados dentro de funções.
- Executável compilado: `is_frozen()` (`sys.frozen` ou `__compiled__` do Nuitka). O
  auxiliar elevado passa a ser o próprio `PCOptimizer.exe --helper ...`.
- Versão portátil: com `portable.flag` ao lado do executável compilado, `app_data_dir()`
  vira `<pasta do exe>\PCOptimizer`. O nome da pasta é o mesmo da instalada, então a
  verificação do auxiliar (`...\PCOptimizer\helper`) continua igual. Rodando como script,
  a marca é ignorada.
- Instalador (`installer.iss`): `PrivilegesRequired=lowest`, x64, Windows 10+, em
  `{autopf}` (por usuário: `%LOCALAPPDATA%\Programs`). Não há exclusão em massa na pasta
  de destino nem nos dados do usuário; a desinstalação remove só os arquivos instalados.
- `--self-test <json>`: monta a janela com dados numa pasta temporária, espera as
  leituras em segundo plano e grava o resultado. O workflow `release.yml` roda o
  autoteste na pasta compilada e na versão instalada, roda `--helper disk_reliability`
  (só leitura) e confere que a desinstalação preserva `%LOCALAPPDATA%\PCOptimizer`.

## Limitações conhecidas

- Contadores SMART dependem do que cada disco informa ao Windows; pendrives e alguns
  adaptadores USB não informam nada.
- Temperatura do processador ainda não existe (aguardando teste do PawnIO).
- A Central de Segurança não existe no Windows Server; lá o antivírus aparece como
  "Não verificado".
- Operações elevadas não podem ser canceladas pelo app depois de iniciadas.
- O executável não é assinado: o SmartScreen pode avisar na primeira execução e
  antivírus às vezes estranham executáveis compilados sem assinatura.
- O caminho com UAC real (pedido de elevação a partir do app) não roda no CI, porque o
  runner já é administrador; lá o auxiliar é testado chamado diretamente.

- Tarefas agendadas e `RunOnce` são só consultadas nesta versão.
- Encerrar processo não força o fechamento: um programa que não responde em 5 s
  continua aberto e o app avisa.

- Pastas que exigem administrador são listadas como não analisadas pela Limpeza.
- Pastas vazias deixadas pela limpeza não são removidas.

- Envio para a Lixeira usa `SHFileOperationW`. Quando o arquivo não cabe na Lixeira,
  o Windows mostra um aviso antes de apagar definitivamente.
- A atividade de disco (% de tempo ocupado) depende dos contadores de desempenho do
  Windows; se estiverem desativados, o card mostra só as taxas de leitura e gravação.
- Detecção de pastas redirecionadas depende de `SHGetKnownFolderPath`; em caso de falha
  usa as variáveis de ambiente.

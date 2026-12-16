# PC Optimizer

Ferramenta local de otimização e manutenção para Windows 10 e 11 (64 bits). Funciona sem
internet, sem conta e sem assinatura. Toda alteração no sistema é analisada, mostrada ao
usuário, confirmada, registrada e, quando possível, reversível.

> Status: **Entrega 6 (Distribuição)**. Todos os 9 módulos funcionam, e o GitHub
> Actions gera o instalador e a versão portátil.
> O plano completo está em [`docs/arquitetura.md`](docs/arquitetura.md).

## Requisitos de desenvolvimento

- Windows 10 ou 11, 64 bits (o núcleo também roda testes no Linux)
- Python 3.13 x64

O usuário final não precisa de Python: o app é distribuído como instalador e versão
portátil (veja abaixo).

## Baixar e instalar (usuário final)

O workflow **Build do executável** (GitHub Actions → Actions → Build do executável →
último run → Artifacts → `PCOptimizer-windows`) gera dois arquivos:

- `PCOptimizer-<versão>-instalador.exe`: instala só para o seu usuário, sem pedir
  administrador, em `%LOCALAPPDATA%\Programs\PC Optimizer`, com atalho no menu Iniciar.
  A desinstalação (Configurações do Windows → Aplicativos) remove o programa e mantém
  seus dados em `%LOCALAPPDATA%\PCOptimizer` (histórico e backups para desfazer).
- `PCOptimizer-<versão>-portatil.zip`: extraia a pasta `PCOptimizer` para onde quiser e
  abra `PCOptimizer.exe`. Por causa do `portable.flag`, os dados ficam numa pasta
  `PCOptimizer` ao lado do executável e nada vai para o perfil do usuário.

O executável não tem assinatura digital. Na primeira execução o SmartScreen pode mostrar
"O Windows protegeu o computador": use "Mais informações" → "Executar assim mesmo".

Para gerar localmente no Windows (precisa do Inno Setup 6.3+ ou 7 para o instalador):

```powershell
python -m pip install . nuitka==4.4.3
python packaging/build.py            # exe, autoteste, portátil e instalador
python packaging/build.py exe selftest
```

O resultado fica em `dist\`. `PCOptimizer.exe --self-test saida.json` confere, sem
alterar nada, que o executável carrega todos os módulos e monta a janela.

## Instalação para desenvolvimento

```powershell
py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install -e ".[dev]"
```

## Execução

```powershell
python -m pc_optimizer
```

Dados do app (configurações, auditoria, logs) ficam em `%LOCALAPPDATA%\PCOptimizer`
(na versão portátil, ao lado do executável).

## Testes e qualidade

```powershell
ruff check .            # lint
ruff format --check .   # formatação
mypy                    # tipos (modo estrito)
pytest tests/safety     # testes de segurança (bloqueiam o merge)
pytest --cov            # todos os testes com cobertura
```

Fora de uma sessão gráfica, use `QT_QPA_PLATFORM=offscreen` para os testes de interface. Testes marcados como `windows` são pulados fora do Windows.

O CI (GitHub Actions, `windows-latest`) roda tudo isso a cada push e pull request.

## Estrutura

```
src/pc_optimizer/
├── core/       Plano, Guardião, proteção, auditoria, privilégios, configurações, logs
├── winsys/     adaptadores do Windows (pastas conhecidas, Lixeira)
├── services/   monitoramento do sistema (amostragem em thread própria)
├── modules/    funcionalidades: dashboard, limpeza, inicialização, processos...
├── ui/         interface PySide6: janela, menu, temas, páginas
└── main.py     ponto de entrada (também --helper e --self-test)
packaging/      build com Nuitka, instalador Inno Setup e arquivos da versão portátil
tests/
├── safety/      garantias de que nada pessoal ou essencial é removido
├── unit/        regras de negócio
└── integration/ testes contra o Windows real (só rodam no Windows)
```

## Princípios de segurança

- O app nunca remove nada fora de uma lista de pastas permitidas por regra.
- Documentos, Imagens, Vídeos, Músicas, Downloads, Área de Trabalho, OneDrive, System32,
  WinSxS e Arquivos de Programas são protegidos sempre, mesmo por meio de links.
- Arquivos vão para a Lixeira por padrão.
- Sem limpeza de Registro, sem desativar serviços, Defender ou Windows Update.

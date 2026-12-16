# PC Optimizer

Ferramenta local de otimização e manutenção para Windows 10 e 11 (64 bits). Funciona sem
internet, sem conta e sem assinatura. Toda alteração no sistema é analisada, mostrada ao
usuário, confirmada, registrada e, quando possível, reversível.

> Status: **Entrega 4 (Diagnóstico e Discos)**. Início, Limpeza, Inicialização,
> Processos, Diagnóstico, Discos, Privacidade e Configurações funcionam; os demais módulos aparecem como "em desenvolvimento".
> O plano completo está em [`docs/arquitetura.md`](docs/arquitetura.md).

## Requisitos de desenvolvimento

- Windows 10 ou 11, 64 bits (o núcleo também roda testes no Linux)
- Python 3.13 x64

O usuário final não precisa de Python: o app será distribuído como instalador e versão
portátil (Entrega 6).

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

Dados do app (configurações, auditoria, logs) ficam em `%LOCALAPPDATA%\PCOptimizer`.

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
└── main.py     ponto de entrada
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

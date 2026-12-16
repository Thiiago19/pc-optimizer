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

Eventos `plan_started`, `item`, `plan_finished` e `plan_rejected`, gravados em
`audit.sqlite3` e `audit.jsonl` dentro de `%LOCALAPPDATA%\PCOptimizer\audit`.

## Processos protegidos (`core/protection.py`)

`classify_process` classifica cada processo como crítico, segurança, o próprio app,
aviso (explorer) ou normal. Só os dois últimos podem ser encerrados, com confirmação.

## Limitações conhecidas

- Envio para a Lixeira usa `SHFileOperationW`. Quando o arquivo não cabe na Lixeira,
  o Windows mostra um aviso antes de apagar definitivamente.
- Detecção de pastas redirecionadas depende de `SHGetKnownFolderPath`; em caso de falha
  usa as variáveis de ambiente.

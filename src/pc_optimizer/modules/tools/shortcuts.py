"""Atalhos para ferramentas do próprio Windows (lista fechada; nada é executado além)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WindowsTool:
    key: str
    label: str
    target: str  # programa do System32, console .msc ou URI do Windows
    description: str


WINDOWS_TOOLS: tuple[WindowsTool, ...] = (
    WindowsTool("taskmgr", "Gerenciador de Tarefas", "taskmgr.exe",
                "Processos, desempenho e inicialização, pelo próprio Windows."),
    WindowsTool("resmon", "Monitor de Recursos", "resmon.exe",
                "Uso detalhado de CPU, memória, disco e rede por processo."),
    WindowsTool("eventvwr", "Visualizador de Eventos", "eventvwr.msc",
                "Registros de erros e avisos do Windows."),
    WindowsTool("msinfo32", "Informações do Sistema", "msinfo32.exe",
                "Hardware, drivers e componentes instalados."),
    WindowsTool("diskmgmt", "Gerenciamento de Disco", "diskmgmt.msc",
                "Partições e volumes."),
    WindowsTool("rstrui", "Restauração do Sistema", "rstrui.exe",
                "Voltar o Windows para um ponto de restauração."),
    WindowsTool("security", "Segurança do Windows", "windowsdefender:",
                "Antivírus, firewall e proteção do dispositivo."),
    WindowsTool("update", "Windows Update", "ms-settings:windowsupdate",
                "Procurar e instalar atualizações."),
    WindowsTool("storage", "Armazenamento", "ms-settings:storagesense",
                "Uso do disco e Sensor de Armazenamento do Windows."),
    WindowsTool("apps", "Aplicativos instalados", "ms-settings:appsfeatures",
                "Desinstalar programas pelo próprio Windows."),
)  # fmt: skip

TOOLS_BY_KEY = {t.key: t for t in WINDOWS_TOOLS}


def open_tool(key: str) -> None:
    """Abre uma ferramenta da lista. KeyError para qualquer outra chave."""
    tool = TOOLS_BY_KEY[key]
    if sys.platform != "win32":
        raise OSError("Disponível apenas no Windows")
    os.startfile(tool.target)  # noqa: S606 (alvo fixo da lista acima)

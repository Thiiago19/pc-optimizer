"""Operações que exigem administrador, executadas por um auxiliar elevado.

A janela principal nunca roda elevada. Quando o usuário pede uma destas operações, o
app abre ``pc_optimizer --helper <operação> [unidade] <arquivo de resultado>`` com o
verbo ``runas`` (o Windows mostra o UAC). O auxiliar:

- só aceita operações desta lista fechada, com linhas de comando fixas;
- valida a unidade (``C:``) e o arquivo de resultado (pasta do app, nome fixo);
- antes de desfragmentar, confere de novo que a unidade é HD: SSD nunca é
  desfragmentado, mesmo que o pedido diga o contrário;
- grava saída e código de retorno e termina.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path

log = logging.getLogger(__name__)

VOLUME_RE = re.compile(r"^[A-Za-z]:$")
RESULT_NAME_RE = re.compile(r"^result-[0-9a-f]{32}\.json$")
ERROR_CANCELLED = 1223  # usuário recusou o UAC


class Operation(StrEnum):
    SFC_VERIFY = "sfc_verify"
    SFC_REPAIR = "sfc_repair"
    DISM_CHECK = "dism_check"
    DISM_SCAN = "dism_scan"
    DISM_REPAIR = "dism_repair"
    DISK_ANALYZE = "disk_analyze"
    DISK_RETRIM = "disk_retrim"
    DISK_DEFRAG_HDD = "disk_defrag_hdd"
    CHKDSK_READONLY = "chkdsk_readonly"
    RESTORE_POINT = "restore_point"
    DISK_RELIABILITY = "disk_reliability"


@dataclass(frozen=True, slots=True)
class OperationSpec:
    label: str
    description: str
    changes_system: bool  # True = altera algo (exige confirmação explícita)
    needs_volume: bool
    timeout_s: int


SPECS: dict[Operation, OperationSpec] = {
    Operation.SFC_VERIFY: OperationSpec(
        "Verificar arquivos do sistema",
        "SFC /VERIFYONLY: compara os arquivos protegidos do Windows com as versões "
        "originais. Só verifica, não corrige nada.",
        False, False, 3600,
    ),
    Operation.SFC_REPAIR: OperationSpec(
        "Reparar arquivos do sistema",
        "SFC /SCANNOW: verifica e substitui arquivos protegidos do Windows corrompidos "
        "pelas cópias originais guardadas pelo próprio Windows.",
        True, False, 3600,
    ),
    Operation.DISM_CHECK: OperationSpec(
        "Consultar estado da imagem do Windows",
        "DISM /CheckHealth: consulta rápida se a imagem do Windows já foi marcada como "
        "corrompida. Só leitura.",
        False, False, 600,
    ),
    Operation.DISM_SCAN: OperationSpec(
        "Verificar imagem do Windows",
        "DISM /ScanHealth: verificação completa do repositório de componentes. Só "
        "leitura; pode levar vários minutos.",
        False, False, 3600,
    ),
    Operation.DISM_REPAIR: OperationSpec(
        "Reparar imagem do Windows",
        "DISM /RestoreHealth: corrige o repositório de componentes baixando arquivos "
        "do Windows Update. Use quando a verificação apontar problema.",
        True, False, 7200,
    ),
    Operation.DISK_ANALYZE: OperationSpec(
        "Analisar unidade",
        "defrag /A: mede a fragmentação. Só leitura.",
        False, True, 1800,
    ),
    Operation.DISK_RETRIM: OperationSpec(
        "Otimizar SSD (TRIM)",
        "defrag /L: informa ao SSD os blocos livres (TRIM). Não move arquivos e não "
        "desgasta o SSD como a desfragmentação.",
        True, True, 1800,
    ),
    Operation.DISK_DEFRAG_HDD: OperationSpec(
        "Desfragmentar HD",
        "defrag /D: reorganiza arquivos fragmentados em discos rígidos (HD). Nunca é "
        "executado em SSD.",
        True, True, 14400,
    ),
    Operation.CHKDSK_READONLY: OperationSpec(
        "Verificar erros na unidade",
        "CHKDSK sem parâmetros: verifica o sistema de arquivos em modo somente leitura. "
        "Não corrige nada.",
        False, True, 3600,
    ),
    Operation.RESTORE_POINT: OperationSpec(
        "Criar ponto de restauração",
        "Cria um ponto de restauração do sistema chamado 'PC Optimizer'. O Windows "
        "cria no máximo um por dia; se já existir um recente, ele avisa e não cria outro.",
        True, False, 900,
    ),
    Operation.DISK_RELIABILITY: OperationSpec(
        "Ler dados SMART dos discos",
        "Lê os contadores de confiabilidade (temperatura, desgaste, horas ligado, erros) "
        "informados pelos discos ao Windows. Só leitura.",
        False, False, 120,
    ),
}  # fmt: skip

# Operações feitas dentro do próprio auxiliar (sem programa externo).
IN_PROCESS = frozenset({Operation.DISK_RELIABILITY})

# Códigos de saída documentados do CHKDSK.
CHKDSK_EXIT = {
    0: "Nenhum erro encontrado.",
    1: "Erros encontrados e corrigidos.",
    2: "Limpeza de disco realizada ou não realizada por estar em modo somente leitura.",
    3: "Não foi possível verificar o disco, ou há erros que só seriam corrigidos com reparo.",
}


class ElevationError(Exception):
    """Falha ao iniciar o auxiliar elevado."""


class ElevationCancelled(ElevationError):
    """O usuário recusou a confirmação do Windows (UAC)."""


class RefusedOperation(ValueError):
    """Pedido fora das regras: nada é executado."""


@dataclass(frozen=True, slots=True)
class OperationResult:
    operation: str
    volume: str | None
    returncode: int
    output: str
    started: float
    finished: float
    refused: str | None = None

    @property
    def ok(self) -> bool:
        return self.refused is None and self.returncode == 0

    def summary(self) -> str:
        if self.refused:
            return f"Não executado: {self.refused}"
        if self.operation == Operation.CHKDSK_READONLY:
            return CHKDSK_EXIT.get(self.returncode, f"Código de saída {self.returncode}.")
        if self.returncode == 0:
            return "Concluído. Veja abaixo o resultado informado pelo Windows."
        return f"O Windows informou falha (código {self.returncode}). Veja os detalhes abaixo."


def validate_volume(volume: str | None, needed: bool) -> str | None:
    if not needed:
        if volume is not None:
            raise RefusedOperation("esta operação não recebe unidade")
        return None
    if volume is None or not VOLUME_RE.match(volume):
        raise RefusedOperation(f"unidade inválida: {volume!r}")
    return volume.upper()


def build_command(op: Operation, volume: str | None, system32: Path) -> list[str]:
    """Linha de comando fixa de cada operação. Unidade já validada."""
    vol = validate_volume(volume, SPECS[op].needs_volume)
    sfc = str(system32 / "sfc.exe")
    dism = str(system32 / "Dism.exe")
    defrag = str(system32 / "defrag.exe")
    chkdsk = str(system32 / "chkdsk.exe")
    image = [dism, "/Online", "/Cleanup-Image"]
    if op in IN_PROCESS:
        raise RefusedOperation("operação executada dentro do auxiliar")
    powershell = str(system32 / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    commands: dict[Operation, list[str]] = {
        Operation.SFC_VERIFY: [sfc, "/VERIFYONLY"],
        Operation.SFC_REPAIR: [sfc, "/SCANNOW"],
        Operation.DISM_CHECK: [*image, "/CheckHealth"],
        Operation.DISM_SCAN: [*image, "/ScanHealth"],
        Operation.DISM_REPAIR: [*image, "/RestoreHealth"],
        Operation.DISK_ANALYZE: [defrag, str(vol), "/A", "/V"],
        Operation.DISK_RETRIM: [defrag, str(vol), "/L"],
        Operation.DISK_DEFRAG_HDD: [defrag, str(vol), "/D", "/V"],
        Operation.CHKDSK_READONLY: [chkdsk, str(vol)],
        Operation.RESTORE_POINT: [
            powershell, "-NoProfile", "-NonInteractive", "-Command",
            "Checkpoint-Computer -Description 'PC Optimizer' "
            "-RestorePointType MODIFY_SETTINGS",
        ],
    }  # fmt: skip
    return commands[op]


def decode_output(raw: bytes, oem_codepage: int | None = None) -> str:
    """SFC escreve UTF-16; os demais usam a página de código OEM do console."""
    if not raw:
        return ""
    if raw.count(b"\x00") > len(raw) // 4:
        text = raw.decode("utf-16-le", errors="replace")
    else:
        encoding = f"cp{oem_codepage}" if oem_codepage else "utf-8"
        try:
            text = raw.decode(encoding, errors="replace")
        except LookupError:
            text = raw.decode("utf-8", errors="replace")
    lines = []
    for line in text.replace("\r\n", "\n").split("\n"):
        # Barras de progresso reescrevem a linha com \r: fica só o último estado.
        lines.append(line.rsplit("\r", 1)[-1].rstrip())
    compact: list[str] = []
    for line in lines:
        if line or (compact and compact[-1]):
            compact.append(line)
    return "\n".join(compact).strip()


# --- Lado elevado (auxiliar) -------------------------------------------------------------


def helper_main(
    args: list[str],
    allowed_dir: Path,
    media_type_of: Callable[[str], str | None],
    run: Callable[[list[str], int], tuple[int, bytes]] | None = None,
    system32: Path | None = None,
    in_process: Mapping[Operation, Callable[[], str]] | None = None,
) -> int:
    """Executa um pedido e grava o resultado. Retorna o código de saída do auxiliar."""
    if len(args) not in (2, 3):
        return 2
    try:
        op = Operation(args[0])
    except ValueError:
        return 2
    volume = args[1] if len(args) == 3 else None
    result_path = Path(args[-1])
    if not _valid_result_path(result_path, allowed_dir):
        return 2
    started = time.time()
    refused: str | None = None
    returncode = -1
    output = ""
    try:
        if op is Operation.DISK_DEFRAG_HDD:
            vol = validate_volume(volume, True)
            media = media_type_of(str(vol))
            if media != "hdd":
                raise RefusedOperation(
                    "a unidade não foi confirmada como HD; desfragmentação não é feita em "
                    "SSD nem em unidade de tipo desconhecido"
                )
        if op in IN_PROCESS:
            validate_volume(volume, SPECS[op].needs_volume)
            handler = (in_process or {}).get(op)
            if handler is None:
                raise RefusedOperation("operação indisponível neste auxiliar")
            output = handler()
            returncode = 0
        else:
            command = build_command(op, volume, system32 or _system32())
            returncode, raw = (run or _run)(command, SPECS[op].timeout_s)
            output = decode_output(raw, _oem_codepage())
    except RefusedOperation as exc:
        refused = str(exc)
    except subprocess.TimeoutExpired:
        refused = "tempo limite excedido"
    except OSError as exc:
        refused = f"falha ao executar: {exc}"
    result = OperationResult(op.value, volume, returncode, output, started, time.time(), refused)
    with result_path.open("x", encoding="utf-8") as fh:  # "x": nunca sobrescreve
        json.dump(asdict(result), fh, ensure_ascii=False)
    return 0


def _valid_result_path(path: Path, allowed_dir: Path) -> bool:
    try:
        parent = path.parent.resolve(strict=True)
        allowed = allowed_dir.resolve(strict=True)
    except OSError:
        return False
    return parent == allowed and bool(RESULT_NAME_RE.match(path.name)) and not path.exists()


def _system32() -> Path:
    return Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32"  # noqa: SIM112


def _oem_codepage() -> int | None:
    if sys.platform != "win32":
        return None
    return int(ctypes.windll.kernel32.GetOEMCP())


def _run(command: list[str], timeout: int) -> tuple[int, bytes]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(  # noqa: S603 (lista fixa, sem shell)
        command, capture_output=True, timeout=timeout, creationflags=flags, check=False
    )
    return proc.returncode, proc.stdout + proc.stderr


# --- Lado do app (sem privilégios) -------------------------------------------------------


def helper_launch_command(op: Operation, volume: str | None, result: Path) -> tuple[str, str]:
    """(executável, parâmetros) para abrir o auxiliar."""
    params = ["--helper", op.value]
    if volume is not None:
        params.append(volume)
    params.append(str(result))
    from pc_optimizer.core.settings import current_executable, is_frozen

    if is_frozen():
        return current_executable(), subprocess.list2cmdline(params)
    return sys.executable, subprocess.list2cmdline(["-m", "pc_optimizer", *params])


Launcher = Callable[[str, str], int]  # (executável, parâmetros) -> código de saída


def shell_runas(executable: str, params: str) -> int:
    """Abre o processo com UAC e espera terminar."""
    if sys.platform != "win32":
        raise ElevationError("Disponível apenas no Windows")
    import pywintypes
    import win32con
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    try:
        info = shell.ShellExecuteEx(
            fMask=shellcon.SEE_MASK_NOCLOSEPROCESS,
            lpVerb="runas",
            lpFile=executable,
            lpParameters=params,
            nShow=win32con.SW_HIDE,
        )
    except pywintypes.error as exc:
        if exc.winerror == ERROR_CANCELLED:
            raise ElevationCancelled("A confirmação do Windows foi recusada.") from exc
        raise ElevationError(str(exc)) from exc
    handle = info["hProcess"]
    try:
        win32event.WaitForSingleObject(handle, win32event.INFINITE)
        return int(win32process.GetExitCodeProcess(handle))
    finally:
        handle.Close()


class ElevatedRunner:
    """Roda operações pelo auxiliar elevado e registra tudo na auditoria."""

    def __init__(self, work_dir: Path, audit: object, launcher: Launcher = shell_runas) -> None:
        self._dir = work_dir
        self._audit = audit
        self._launch = launcher

    @property
    def work_dir(self) -> Path:
        return self._dir

    def run(self, op: Operation, volume: str | None = None) -> OperationResult:
        validate_volume(volume, SPECS[op].needs_volume)  # recusa antes de pedir o UAC
        self._dir.mkdir(parents=True, exist_ok=True)
        result_path = self._dir / f"result-{uuid.uuid4().hex}.json"
        executable, params = helper_launch_command(op, volume, result_path)
        record = getattr(self._audit, "record", None)
        if record:
            record("elevated_started", operation=op.value, volume=volume)
        try:
            code = self._launch(executable, params)
        except ElevationError as exc:
            if record:
                record("elevated_not_started", operation=op.value, volume=volume,
                       error=str(exc))  # fmt: skip
            raise
        try:
            data = json.loads(result_path.read_text(encoding="utf-8"))
            result = OperationResult(**data)
        except (OSError, ValueError, TypeError) as exc:
            if record:
                record("elevated_failed", operation=op.value, volume=volume, helper_exit=code)
            raise ElevationError(f"O auxiliar terminou sem resultado (código {code}).") from exc
        finally:
            result_path.unlink(missing_ok=True)
        if record:
            record(
                "elevated_finished",
                operation=op.value,
                volume=volume,
                returncode=result.returncode,
                refused=result.refused,
                changes_system=SPECS[op].changes_system,
            )
        return result

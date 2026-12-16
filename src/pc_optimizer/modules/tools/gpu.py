"""Temperatura de placas NVIDIA pelo nvidia-smi, que vem com o driver de vídeo.

Recurso opcional e desligado por padrão. Roda em processo separado (o próprio
nvidia-smi) e não instala nenhum driver.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

QUERY = ["--query-gpu=name,temperature.gpu", "--format=csv,noheader,nounits"]


@dataclass(frozen=True, slots=True)
class GpuTemperature:
    name: str
    celsius: int


def parse_nvidia_smi(text: str) -> list[GpuTemperature]:
    result = []
    for line in text.splitlines():
        if "," not in line:
            continue
        name, _, temp = line.rpartition(",")
        try:
            result.append(GpuTemperature(name.strip(), int(temp.strip())))
        except ValueError:
            continue
    return result


def find_nvidia_smi() -> Path | None:
    if sys.platform != "win32":
        return None
    found = shutil.which("nvidia-smi")
    return Path(found) if found else None


def read_gpu_temperatures(
    locate: Callable[[], Path | None] = find_nvidia_smi, timeout: float = 5.0
) -> list[GpuTemperature] | None:
    """Lista de leituras; None se não houver placa NVIDIA (sem nvidia-smi)."""
    exe = locate()
    if exe is None:
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(  # noqa: S603 (programa e argumentos fixos)
        [str(exe), *QUERY], capture_output=True, text=True, timeout=timeout,
        creationflags=flags, check=False,
    )  # fmt: skip
    if proc.returncode != 0:
        raise OSError(proc.stderr.strip() or f"nvidia-smi retornou {proc.returncode}")
    return parse_nvidia_smi(proc.stdout)

"""Gera a versão distribuível do PC Optimizer no Windows.

Etapas (cada uma pode ser pedida sozinha):
  exe        compila com Nuitka numa pasta autônoma (não precisa de Python instalado)
  selftest   roda o executável em modo de autoteste e confere o resultado
  portable   monta o zip da versão portátil (com portable.flag)
  installer  gera o instalador com o Inno Setup (ISCC.exe)

Uso: python packaging/build.py [exe] [selftest] [portable] [installer]
Sem argumentos, faz todas as etapas.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"
BUILD = ROOT / "build" / "nuitka"
DIST = ROOT / "dist"
APP_FOLDER = "PCOptimizer"  # nome da pasta do programa dentro do zip
EXE_NAME = "PCOptimizer.exe"
STEPS = ("exe", "selftest", "portable", "installer")

# Módulos do pywin32 importados dentro de funções: incluídos explicitamente para
# não depender da análise de imports.
PYWIN32_MODULES = (
    "pythoncom",
    "pywintypes",
    "win32api",
    "win32con",
    "win32event",
    "win32evtlog",
    "win32process",
    "win32com.client",
    "win32com.shell.shell",
    "win32com.shell.shellcon",
)


def version() -> str:
    """Versão do pacote (pc_optimizer.__version__)."""
    text = (ROOT / "src" / "pc_optimizer" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not match:
        raise SystemExit("__version__ não encontrado")
    return match.group(1)


def numeric_version(ver: str) -> str:
    """Versão no formato X.Y.Z.W exigido pelos metadados do executável."""
    parts = [int(p) for p in re.findall(r"\d+", ver)[:3]]
    while len(parts) < 3:
        parts.append(0)
    return ".".join(str(p) for p in parts) + ".0"


def standalone_dir() -> Path:
    return BUILD / "launcher.dist"


def build_exe() -> Path:
    ver = version()
    num = numeric_version(ver)
    cmd = [
        sys.executable,
        "-m",
        "nuitka",
        "--mode=standalone",
        "--assume-yes-for-downloads",
        "--enable-plugins=pyside6",
        "--include-qt-plugins=platforms,styles,imageformats,iconengines",
        "--include-package=pc_optimizer",
        *[f"--include-module={m}" for m in PYWIN32_MODULES],
        "--nofollow-import-to=pytest,_pytest,hypothesis,tests",
        "--windows-console-mode=disable",
        f"--windows-icon-from-ico={PACKAGING / 'app.ico'}",
        f"--include-data-files={PACKAGING / 'app.png'}=resources/app.png",
        f"--output-filename={EXE_NAME}",
        f"--output-dir={BUILD}",
        "--company-name=PC Optimizer",
        "--product-name=PC Optimizer",
        f"--file-version={num}",
        f"--product-version={num}",
        "--file-description=PC Optimizer - manutenção local do Windows",
        "--copyright=Uso pessoal",
        f"--report={BUILD / 'nuitka-report.xml'}",
        str(PACKAGING / "launcher.py"),
    ]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)
    exe = standalone_dir() / EXE_NAME
    if not exe.is_file():
        raise SystemExit(f"executável não gerado: {exe}")
    return exe


def run_self_test() -> None:
    exe = standalone_dir() / EXE_NAME
    out = BUILD / "self-test.json"
    out.unlink(missing_ok=True)
    started = time.monotonic()
    # O executável não tem console: o resultado vem pelo arquivo.
    proc = subprocess.run([str(exe), "--self-test", str(out)], timeout=300, check=False)
    print(f"autoteste: código {proc.returncode} em {time.monotonic() - started:.1f} s")
    if not out.is_file():
        raise SystemExit("autoteste não gerou o relatório")
    report = json.loads(out.read_text(encoding="utf-8"))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if (
        proc.returncode != 0
        or not report.get("ok")
        or not report.get("frozen")
        or not report.get("helper_exe_exists")
    ):
        raise SystemExit("autoteste falhou")


def build_portable() -> Path:
    """Zip com a pasta do programa e o portable.flag (dados ficam ao lado do .exe)."""
    DIST.mkdir(exist_ok=True)
    target = DIST / f"PCOptimizer-{version()}-portatil.zip"
    target.unlink(missing_ok=True)
    src = standalone_dir()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(src.rglob("*")):
            if path.is_file():
                zf.write(path, f"{APP_FOLDER}/{path.relative_to(src).as_posix()}")
        zf.write(PACKAGING / "portable.flag", f"{APP_FOLDER}/portable.flag")
        zf.write(PACKAGING / "LEIA-ME-portatil.txt", f"{APP_FOLDER}/LEIA-ME.txt")
    print(f"portátil: {target} ({target.stat().st_size / 2**20:.1f} MB)")
    return target


def find_iscc() -> str:
    found = shutil.which("ISCC") or shutil.which("iscc")
    if found:
        return found
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")):
        for folder in ("Inno Setup 7", "Inno Setup 6"):
            if base and (Path(base) / folder / "ISCC.exe").is_file():
                return str(Path(base) / folder / "ISCC.exe")
    raise SystemExit("Inno Setup (ISCC.exe) não encontrado")


def build_installer() -> Path:
    DIST.mkdir(exist_ok=True)
    ver = version()
    cmd = [
        find_iscc(),
        f"/DAppVersion={ver}",
        f"/DAppNumericVersion={numeric_version(ver)}",
        f"/DSourceDir={standalone_dir()}",
        f"/DOutputDir={DIST}",
        str(PACKAGING / "installer.iss"),
    ]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=PACKAGING)
    target = DIST / f"PCOptimizer-{ver}-instalador.exe"
    if not target.is_file():
        raise SystemExit(f"instalador não gerado: {target}")
    print(f"instalador: {target} ({target.stat().st_size / 2**20:.1f} MB)")
    return target


def main(argv: list[str]) -> int:
    if sys.platform != "win32":
        print("O build do executável é feito no Windows.", file=sys.stderr)
        return 1
    steps = argv or list(STEPS)
    unknown = [s for s in steps if s not in STEPS]
    if unknown:
        print(f"etapas desconhecidas: {unknown}; use {STEPS}", file=sys.stderr)
        return 2
    if "exe" in steps:
        build_exe()
    if "selftest" in steps:
        run_self_test()
    if "portable" in steps:
        build_portable()
    if "installer" in steps:
        build_installer()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

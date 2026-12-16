"""Ponto de entrada do PC Optimizer."""

from __future__ import annotations

import logging
import platform
import struct
import sys
from pathlib import Path

from pc_optimizer import APP_NAME, __version__
from pc_optimizer.core.logging_setup import configure_logging
from pc_optimizer.core.privileges import is_admin
from pc_optimizer.core.settings import app_data_dir

log = logging.getLogger(__name__)


def check_environment() -> str | None:
    """Motivo pelo qual o app não pode rodar aqui, ou None."""
    if sys.platform != "win32":
        return f"{APP_NAME} funciona apenas no Windows."
    if struct.calcsize("P") * 8 != 64:
        return f"{APP_NAME} requer Windows 64 bits."
    build = sys.getwindowsversion().build
    if build < 10240:
        return f"{APP_NAME} requer Windows 10 ou 11."
    return None


def run_helper(args: list[str]) -> int:
    """Modo auxiliar elevado: executa uma única operação da lista fechada e sai."""
    from pc_optimizer.core.elevation import helper_main
    from pc_optimizer.core.settings import APP_DIR_NAME
    from pc_optimizer.modules.disks.info import StorageReader
    from pc_optimizer.winsys.registry import WindowsRegistry
    from pc_optimizer.winsys.wmi import query

    configure_logging(app_data_dir() / "logs")
    # O arquivo de resultado fica em <pasta do app>\helper. Quando o administrador é
    # outra conta, a pasta do app é a do usuário que pediu; por isso o nome é conferido
    # em vez de comparar com a pasta da conta elevada.
    result_dir = Path(args[-1]).parent if args else Path()
    if result_dir.name != "helper" or result_dir.parent.name != APP_DIR_NAME:
        return 2
    from pc_optimizer.core.elevation import Operation
    from pc_optimizer.modules.disks.reliability import collect_json

    reader = StorageReader(query, WindowsRegistry())
    return helper_main(
        args,
        result_dir,
        reader.media_type_of,
        in_process={Operation.DISK_RELIABILITY: lambda: collect_json(query)},
    )


def self_test(out: Path, data_dir: Path | None = None) -> bool:
    """Autoteste do executável: carrega todos os módulos e monta a janela sem exibi-la.

    Serve para conferir, no build, que o pacote compilado tem tudo de que precisa
    (Qt, plugins, pywin32, psutil). Não altera nada no sistema; os dados ficam numa
    pasta temporária. O resultado vai para um arquivo JSON porque o executável não
    tem console.
    """
    import json
    import tempfile
    import traceback

    from pc_optimizer.core.elevation import Operation, helper_launch_command
    from pc_optimizer.core.settings import is_frozen, portable_data_dir

    # O auxiliar elevado é aberto com este mesmo executável: o autoteste confere que
    # o caminho montado aponta para um arquivo que existe.
    helper_exe, _params = helper_launch_command(Operation.CHKDSK_READONLY, "C:", out)
    report: dict[str, object] = {
        "version": __version__,
        "frozen": is_frozen(),
        "portable": portable_data_dir() is not None,
        "helper_exe": helper_exe,
        "helper_exe_exists": Path(helper_exe).is_file(),
        "python": sys.version,
    }
    try:
        problem = check_environment()
        if problem:
            raise RuntimeError(problem)
        import os

        # Sem tela: a janela é montada, mas não aparece.
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QThreadPool

        from pc_optimizer.app import build

        # ignore_cleanup_errors: no Windows, o banco da auditoria pode continuar aberto.
        with tempfile.TemporaryDirectory(
            prefix="pcopt-selftest-", ignore_cleanup_errors=True
        ) as tmp:
            app = build(["pc_optimizer"], False, data_dir or Path(tmp))
            report["pages"] = sorted(app.window.pages)
            # Leituras em segundo plano disparadas na montagem (ex.: Inicialização).
            QThreadPool.globalInstance().waitForDone(60_000)
            app.qt.processEvents()
            app.window.close()
            app.shutdown()
        report["ok"] = True
    except Exception as exc:  # o autoteste relata qualquer falha
        report["ok"] = False
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return bool(report["ok"])


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["--helper"]:
        return run_helper(args[1:])
    if args[:1] == ["--self-test"]:
        if len(args) != 2:
            return 2
        return 0 if self_test(Path(args[1])) else 1
    data_dir = app_data_dir()
    configure_logging(data_dir / "logs")
    log.info("%s %s em %s (admin=%s)", APP_NAME, __version__, platform.platform(), is_admin())
    problem = check_environment()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    from pc_optimizer.app import run

    return run()


if __name__ == "__main__":
    raise SystemExit(main())

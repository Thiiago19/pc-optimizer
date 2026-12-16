"""Telas de Diagnóstico e Discos."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from pc_optimizer.core.elevation import Operation
from pc_optimizer.ui.pages.diagnostics import DiagnosticsPage
from pc_optimizer.ui.pages.disks import DisksPage
from tests.diag_env import FakeRunner, diagnostics, snapshot


def make_disks(qtbot: QtBot) -> tuple[DisksPage, FakeRunner, list[str]]:
    runner = FakeRunner()
    page = DisksPage(snapshot, runner)
    qtbot.addWidget(page)
    confirms: list[str] = []
    page.elevated.synchronous = True
    page.elevated.show_result = lambda _r: None
    page.elevated.confirm = lambda text, _c: confirms.append(text) or True  # type: ignore[func-returns-value]
    page.load_now()
    return page, runner, confirms


def test_disks_tables(qtbot: QtBot) -> None:
    page, _runner, _c = make_disks(qtbot)
    assert page.disks.rowCount() == 3
    assert page.volumes.rowCount() == 3
    assert "TRIM: ativado" in page.status.text()


def test_ssd_offers_only_trim(qtbot: QtBot) -> None:
    page, runner, confirms = make_disks(qtbot)
    page.select_letter("C:")
    assert page.optimize_btn.text() == "Otimizar SSD (TRIM)"
    page.optimize_btn.click()
    assert runner.calls == [(Operation.DISK_RETRIM, "C:")]
    assert "TRIM" in confirms[0]


def test_hdd_offers_defrag(qtbot: QtBot) -> None:
    page, runner, _c = make_disks(qtbot)
    page.select_letter("D:")
    assert page.optimize_btn.text() == "Desfragmentar HD"
    page.optimize_btn.click()
    assert runner.calls == [(Operation.DISK_DEFRAG_HDD, "D:")]


def test_unknown_media_offers_nothing(qtbot: QtBot) -> None:
    page, runner, _c = make_disks(qtbot)
    page.select_letter("E:")
    assert not page.optimize_btn.isEnabled()
    page.optimize_selected()
    assert runner.calls == []
    assert page.check_btn.isEnabled()


def test_cancel_confirmation_runs_nothing(qtbot: QtBot) -> None:
    page, runner, _c = make_disks(qtbot)
    page.elevated.confirm = lambda _t, _c: False
    page.select_letter("C:")
    page.check_btn.click()
    assert runner.calls == []


def test_chkdsk_is_read_only_request(qtbot: QtBot) -> None:
    page, runner, confirms = make_disks(qtbot)
    page.select_letter("C:")
    page.check_btn.click()
    assert runner.calls == [(Operation.CHKDSK_READONLY, "C:")]
    assert "só verifica" in confirms[0]


def test_diagnostics_page_lists_findings(qtbot: QtBot) -> None:
    page = DiagnosticsPage(diagnostics(), FakeRunner())
    qtbot.addWidget(page)
    page.run_now()
    titles = [page.tree.topLevelItem(i).text(0) for i in range(page.tree.topLevelItemCount())]
    # O HD com alerta aparece primeiro (pior estado).
    assert titles[0].startswith("Saúde do disco WDC")
    assert "1 ponto(s) para revisar" in page.status.text()
    page.tree.setCurrentItem(page.tree.topLevelItem(0))
    assert "backup" in page.details.text()


def test_diagnostics_verify_runs_after_confirmation(qtbot: QtBot) -> None:
    runner = FakeRunner()
    page = DiagnosticsPage(diagnostics(), runner)
    qtbot.addWidget(page)
    shown: list[object] = []
    page.elevated.synchronous = True
    page.elevated.show_result = shown.append
    page.elevated.confirm = lambda _t, changes: not changes
    page.op_buttons[Operation.SFC_VERIFY].click()
    assert runner.calls == [(Operation.SFC_VERIFY, None)]
    assert len(shown) == 1


def test_result_dialog_shows_summary_and_output(qtbot: QtBot) -> None:
    from pc_optimizer.core.elevation import OperationResult
    from pc_optimizer.ui.elevated import ResultDialog

    result = OperationResult("chkdsk_readonly", "C:", 3, "detalhes", 0.0, 1.0)
    dialog = ResultDialog(result)
    qtbot.addWidget(dialog)
    assert "Verificar erros na unidade (C:)" in dialog.windowTitle()
    assert dialog.output.toPlainText() == "detalhes"


def test_elevated_failure_is_reported(qtbot: QtBot) -> None:
    from pc_optimizer.core.elevation import ElevationCancelled

    class Cancelling:
        def run(self, op: Operation, volume: str | None = None) -> object:
            raise ElevationCancelled("A confirmação do Windows foi recusada.")

    page = DiagnosticsPage(diagnostics(), Cancelling())  # type: ignore[arg-type]
    qtbot.addWidget(page)
    messages: list[str] = []
    page.elevated.synchronous = True
    page.elevated.notify = messages.append
    page.elevated.confirm = lambda _t, _c: True
    page.op_buttons[Operation.DISM_CHECK].click()
    assert "recusada" in messages[0]
    assert all(b.isEnabled() for b in page.op_buttons.values())

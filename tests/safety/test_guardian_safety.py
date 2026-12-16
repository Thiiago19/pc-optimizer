"""Garantias de que arquivos pessoais e componentes do Windows nunca são removidos.

Estes testes bloqueiam o merge. Se algum falhar, nenhuma versão é gerada.
"""

from __future__ import annotations

import dataclasses
import os
from datetime import timedelta
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from pc_optimizer.core.guardian import ApprovalError, CleanupRule, Guardian, Outcome
from pc_optimizer.core.plan import Approval, DeleteMode, Plan, PlanItem
from pc_optimizer.core.protection import ProtectionError, is_within
from tests.conftest import Env

pytestmark = pytest.mark.safety


def run(env: Env, *items: PlanItem, mode: DeleteMode = DeleteMode.RECYCLE) -> list[Outcome]:
    plan = Plan(module="test", items=items, mode=mode)
    report = env.guardian.execute(plan, Approval.for_plan(plan))
    return [r.outcome for r in report.results]


@pytest.mark.parametrize(
    "folder", ["documents", "pictures", "videos", "music", "downloads", "desktop"]
)
def test_personal_folders_never_removed(env: Env, folder: str) -> None:
    target = env.make_file(getattr(env.folders, folder) / "arquivo.tmp")
    for rule in ("user_temp", "windows_temp", "thumbnails"):
        assert run(env, env.item(target, rule)) == [Outcome.REFUSED]
    assert target.exists()
    assert env.fileops.recycled == []


def test_onedrive_never_removed(env: Env) -> None:
    target = env.make_file(env.folders.onedrive[0] / "sub" / "cache.tmp")
    assert run(env, env.item(target)) == [Outcome.REFUSED]
    assert target.exists()


@pytest.mark.parametrize(
    "relative", ["System32/drivers/x.sys", "WinSxS/a/b.dll", "System32/config/SAM"]
)
def test_windows_system_files_never_removed(env: Env, relative: str) -> None:
    target = env.make_file(env.folders.windows / relative)
    assert run(env, env.item(target, "windows_temp")) == [Outcome.REFUSED]
    assert target.exists()


def test_program_files_never_removed(env: Env) -> None:
    target = env.make_file(env.folders.program_files[0] / "App" / "app.exe")
    assert run(env, env.item(target)) == [Outcome.REFUSED]
    assert target.exists()


@pytest.mark.parametrize("name", ["relatorio.docx", "foto.jpg", "video.mp4", "backup.zip"])
def test_personal_extensions_refused_even_in_temp(env: Env, name: str) -> None:
    target = env.make_file(env.folders.temp / name)
    assert run(env, env.item(target)) == [Outcome.REFUSED]
    assert target.exists()


def test_extension_exemption_only_for_its_rule(env: Env) -> None:
    thumb = env.make_file(env.explorer_cache / "thumbcache_256.db")
    other_db = env.make_file(env.folders.temp / "dados.db")
    assert run(env, env.item(thumb, "thumbnails")) == [Outcome.REMOVED]
    assert run(env, env.item(other_db)) == [Outcome.REFUSED]
    assert other_db.exists()


def test_rule_prefix_limits_file_names(env: Env) -> None:
    other = env.make_file(env.explorer_cache / "outro.db")
    assert run(env, env.item(other, "thumbnails")) == [Outcome.REFUSED]
    assert other.exists()


def test_file_outside_rule_roots_refused(env: Env) -> None:
    target = env.make_file(env.folders.local_appdata / "Programa" / "cache.tmp")
    assert run(env, env.item(target)) == [Outcome.REFUSED]
    assert target.exists()


def test_dotdot_escape_is_resolved(env: Env) -> None:
    real = env.make_file(env.folders.documents / "nota.tmp")
    sneaky = env.folders.temp / ".." / ".." / ".." / "Documents" / "nota.tmp"
    assert run(env, env.item(sneaky)) == [Outcome.REFUSED]
    assert real.exists()


def test_relative_path_refused(env: Env) -> None:
    item = PlanItem(Path("Temp/x.tmp"), "user_temp", 0, 0)
    assert run(env, item) == [Outcome.REFUSED]


def _symlink(link: Path, target: Path, is_dir: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=is_dir)
    except OSError as exc:  # Windows sem modo desenvolvedor/admin
        pytest.skip(f"symlink indisponível: {exc}")


def test_file_symlink_to_personal_file_refused(env: Env) -> None:
    precious = env.make_file(env.folders.documents / "tese.tmp")
    link = env.folders.temp / "atalho.tmp"
    _symlink(link, precious)
    item = PlanItem(link, "user_temp", precious.stat().st_size, precious.stat().st_mtime_ns)
    assert run(env, item) == [Outcome.REFUSED]
    assert precious.exists()


def test_file_symlink_inside_temp_refused(env: Env) -> None:
    target = env.make_file(env.folders.temp / "alvo.tmp")
    link = env.folders.temp / "link.tmp"
    _symlink(link, target)
    st = os.lstat(link)
    assert run(env, PlanItem(link, "user_temp", st.st_size, st.st_mtime_ns)) == [Outcome.REFUSED]
    assert target.exists()


def test_directory_link_to_personal_folder_refused(env: Env) -> None:
    precious = env.make_file(env.folders.documents / "projeto" / "dados.tmp")
    link_dir = env.folders.temp / "pasta"
    _symlink(link_dir, precious.parent, is_dir=True)
    via_link = link_dir / "dados.tmp"
    assert run(env, env.item(via_link)) == [Outcome.REFUSED]
    assert precious.exists()


@pytest.mark.windows
def test_junction_to_personal_folder_refused(env: Env) -> None:
    import _winapi  # type: ignore[import-not-found]

    precious = env.make_file(env.folders.documents / "fotos" / "img.tmp")
    junction = env.folders.temp / "juncao"
    _winapi.CreateJunction(str(precious.parent), str(junction))
    assert run(env, env.item(junction / "img.tmp")) == [Outcome.REFUSED]
    assert precious.exists()


@pytest.mark.windows
def test_case_variation_does_not_bypass_protection(env: Env) -> None:
    precious = env.make_file(env.folders.documents / "a.tmp")
    variant = Path(str(precious).upper())
    assert run(env, env.item(variant)) == [Outcome.REFUSED]
    assert precious.exists()


# --- Regras mal configuradas -----------------------------------------------------------


def test_rule_cannot_target_profile_or_drive(env: Env) -> None:
    for root in (env.folders.profile, env.root, env.folders.local_appdata):
        with pytest.raises(ProtectionError):
            Guardian(env.policy, [CleanupRule("bad", "x", (root,))], env.fileops, env.audit)


def test_rule_cannot_target_inside_personal_folder(env: Env) -> None:
    root = env.folders.downloads / "Temp"
    with pytest.raises(ProtectionError):
        Guardian(env.policy, [CleanupRule("bad", "x", (root,))], env.fileops, env.audit)


def test_rule_cannot_contain_system_folders(env: Env) -> None:
    with pytest.raises(ProtectionError):
        Guardian(
            env.policy, [CleanupRule("bad", "x", (env.folders.windows,))], env.fileops, env.audit
        )


# --- Aprovação -------------------------------------------------------------------------


def test_plan_without_approval_does_nothing(env: Env) -> None:
    target = env.make_file(env.folders.temp / "a.tmp")
    plan = Plan(module="test", items=(env.item(target),))
    with pytest.raises(ApprovalError):
        env.guardian.execute(plan, None)
    assert target.exists()


def test_plan_changed_after_approval_does_nothing(env: Env) -> None:
    a = env.make_file(env.folders.temp / "a.tmp")
    b = env.make_file(env.folders.temp / "b.tmp")
    plan = Plan(module="test", items=(env.item(a),))
    approval = Approval.for_plan(plan)
    tampered = dataclasses.replace(plan, items=(env.item(a), env.item(b)))
    with pytest.raises(ApprovalError):
        env.guardian.execute(tampered, approval)
    assert a.exists() and b.exists()


def test_approval_for_other_plan_rejected(env: Env) -> None:
    a = env.make_file(env.folders.temp / "a.tmp")
    plan = Plan(module="test", items=(env.item(a),))
    other = Plan(module="test", items=(env.item(a),))
    with pytest.raises(ApprovalError):
        env.guardian.execute(plan, Approval.for_plan(other))
    assert a.exists()


# --- Mudanças entre análise e execução -------------------------------------------------


def test_file_modified_after_scan_is_skipped(env: Env) -> None:
    target = env.make_file(env.folders.temp / "a.tmp")
    item = env.item(target)
    env.make_file(target, content=b"conteudo novo e maior")
    assert run(env, item) == [Outcome.SKIPPED]
    assert target.exists()


def test_recent_file_is_skipped(env: Env) -> None:
    target = env.make_file(env.folders.temp / "a.tmp", age_hours=1)
    assert run(env, env.item(target)) == [Outcome.SKIPPED]
    assert target.exists()


def test_directories_are_not_removed(env: Env) -> None:
    d = env.folders.temp / "pasta.tmp"
    d.mkdir()
    st = os.lstat(d)
    assert run(env, PlanItem(d, "user_temp", st.st_size, st.st_mtime_ns)) == [Outcome.REFUSED]
    assert d.exists()


# --- Propriedade: nenhum caminho gerado dentro de local protegido é aceito -------------

_segment = st.sampled_from(
    ["..", ".", "a", "Temp", "Documents", "AppData", "Local", "x.tmp", "Users", "thiago"]
) | st.text(alphabet="abcXYZ ._-~1", min_size=1, max_size=8)


@settings(max_examples=400, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    base=st.sampled_from(
        ["documents", "pictures", "downloads", "desktop", "temp", "profile", "windows"]
    ),
    segments=st.lists(_segment, min_size=1, max_size=6),
    rule=st.sampled_from(["user_temp", "windows_temp", "thumbnails"]),
)
def test_generated_paths_inside_protected_trees_always_refused(
    env: Env, base: str, segments: list[str], rule: str
) -> None:
    path = Path(getattr(env.folders, base), *segments)
    verdict = env.guardian.validate(env.item_unchecked(path, rule))
    if any(is_within(path, tree) for tree in env.policy.protected_trees):
        assert verdict.outcome is Outcome.REFUSED
    assert not verdict.allowed or not any(
        is_within(path, tree) for tree in env.policy.protected_trees
    )


def test_permanent_mode_still_respects_protection(env: Env) -> None:
    precious = env.make_file(env.folders.documents / "a.tmp")
    assert run(env, env.item(precious), mode=DeleteMode.PERMANENT) == [Outcome.REFUSED]
    assert precious.exists()


def test_min_age_zero_rule_cannot_reach_protected(env: Env) -> None:
    # Mesmo com min_age 0, uma regra nunca alcança pastas pessoais.
    rule = CleanupRule("fast", "x", (env.folders.temp,), min_age=timedelta(0))
    g = Guardian(env.policy, [rule], env.fileops, env.audit)
    precious = env.make_file(env.folders.desktop / "a.tmp")
    assert g.validate(env.item(precious, "fast")).outcome is Outcome.REFUSED

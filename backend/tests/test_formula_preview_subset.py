from pathlib import Path
from unittest.mock import MagicMock, patch

from paper_splitter.services.formula_preview import (
    ensure_previews_for_paper,
    ensure_previews_for_wmfs,
)


def test_ensure_previews_for_wmfs_empty_subset_returns_zero_without_soffice(tmp_path):
    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    assert ensure_previews_for_wmfs(formulas_dir, []) == 0


def test_ensure_previews_for_wmfs_calls_soffice_with_subset_only(tmp_path):
    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    for n in ("a.wmf", "b.wmf", "c.wmf"):
        (formulas_dir / n).write_bytes(b"wmf")

    captured: list[list[str]] = []

    def fake_run(cmd, *a, **kw):
        wmf_args = [c for c in cmd if c.endswith(".wmf")]
        captured.append(wmf_args)
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        for wmf_arg in wmf_args:
            wmf = Path(wmf_arg)
            (outdir / f"{wmf.stem}.png").write_bytes(b"png")
        return MagicMock(returncode=0)

    with (
        patch("paper_splitter.services.formula_preview._SOFFICE", "soffice"),
        patch("paper_splitter.services.formula_preview.subprocess.run", side_effect=fake_run),
        patch(
            "paper_splitter.services.formula_preview._trim_white",
            side_effect=lambda src, dst: dst.write_bytes(src.read_bytes()),
        ),
    ):
        ensure_previews_for_wmfs(
            formulas_dir,
            [formulas_dir / "a.wmf", formulas_dir / "b.wmf"],
        )

    assert len(captured) == 1
    assert set(captured[0]) == {str(formulas_dir / "a.wmf"), str(formulas_dir / "b.wmf")}


def test_ensure_previews_for_wmfs_batches_and_retries_missing_outputs(tmp_path, monkeypatch):
    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    wmfs = []
    for n in ("a.wmf", "b.wmf", "c.wmf"):
        wmf = formulas_dir / n
        wmf.write_bytes(b"wmf")
        wmfs.append(wmf)

    calls: list[list[str]] = []

    def fake_run(cmd, *a, **kw):
        wmf_args = [c for c in cmd if c.endswith(".wmf")]
        calls.append([Path(c).name for c in wmf_args])
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        for wmf_arg in wmf_args:
            wmf = Path(wmf_arg)
            if len(wmf_args) == 1 or wmf.name != "b.wmf":
                (outdir / f"{wmf.stem}.png").write_bytes(b"png")
        return MagicMock(returncode=0)

    def fake_trim(src, dst):
        dst.write_bytes(src.read_bytes())

    monkeypatch.setattr("paper_splitter.services.formula_preview._SOFFICE_BATCH_SIZE", 3)
    with (
        patch("paper_splitter.services.formula_preview._SOFFICE", "soffice"),
        patch("paper_splitter.services.formula_preview.subprocess.run", side_effect=fake_run),
        patch("paper_splitter.services.formula_preview._trim_white", side_effect=fake_trim),
    ):
        converted = ensure_previews_for_wmfs(formulas_dir, wmfs)

    assert converted == 3
    assert calls == [["a.wmf", "b.wmf", "c.wmf"], ["b.wmf"]]
    assert sorted(p.name for p in (formulas_dir / "preview").glob("*.png")) == [
        "a.png",
        "b.png",
        "c.png",
    ]


def test_ensure_previews_for_wmfs_uses_headless_safe_profile_and_runtime(tmp_path):
    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    wmf = formulas_dir / "a.wmf"
    wmf.write_bytes(b"wmf")

    captured = {}

    def fake_run(cmd, *a, **kw):
        captured["cmd"] = cmd
        captured["env"] = kw["env"]
        return MagicMock(returncode=0)

    with (
        patch("paper_splitter.services.formula_preview._SOFFICE", "soffice"),
        patch("paper_splitter.services.formula_preview.subprocess.run", side_effect=fake_run),
        patch(
            "paper_splitter.services.formula_preview._trim_white",
            side_effect=lambda src, dst: dst.write_bytes(src.read_bytes()),
        ),
    ):
        ensure_previews_for_wmfs(formulas_dir, [wmf])

    ui_arg = next(
        str(arg)
        for arg in captured["cmd"]
        if str(arg).startswith("-env:UserInstallation=")
    )
    url = ui_arg.split("=", 1)[1]
    # 必须是合法 file URI（Path.as_uri() 形式）：file:/// 开头、不含反斜杠。
    # 否则 Windows 上 profile 路径 C:\... 会拼成畸形的 file://C:\...，LibreOffice
    # 解析失败并弹「配置文件 bootstrap.ini 已损坏」（POSIX 下绝对路径以 / 开头，
    # 凑巧得到合法 file:///...，故该缺陷只在 Windows 暴露）。
    assert url.startswith("file:///"), url
    assert "\\" not in url, url
    assert captured["env"]["SAL_USE_VCLPLUGIN"] == "svp"
    assert captured["env"]["XDG_RUNTIME_DIR"]
    assert "DISPLAY" not in captured["env"]


def test_ensure_previews_for_paper_delegates_to_subset(tmp_path):
    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    (formulas_dir / "a.wmf").write_bytes(b"wmf")
    (formulas_dir / "b.wmf").write_bytes(b"wmf")

    with (
        patch("paper_splitter.services.formula_preview._SOFFICE", "soffice"),
        patch("paper_splitter.services.formula_preview.subprocess.run") as run,
        patch(
            "paper_splitter.services.formula_preview._trim_white",
            side_effect=lambda src, dst: dst.write_bytes(src.read_bytes()),
        ),
    ):
        def fake_run(cmd, *a, **kw):
            outdir = Path(cmd[cmd.index("--outdir") + 1])
            for wmf_arg in [c for c in cmd if c.endswith(".wmf")]:
                wmf = Path(wmf_arg)
                (outdir / f"{wmf.stem}.png").write_bytes(b"png")
            return MagicMock(returncode=0)

        run.side_effect = fake_run
        ensure_previews_for_paper(formulas_dir)

    assert run.call_count == 1
    cmd = run.call_args[0][0]
    wmf_args = [c for c in cmd if c.endswith(".wmf")]
    assert set(wmf_args) == {str(formulas_dir / "a.wmf"), str(formulas_dir / "b.wmf")}

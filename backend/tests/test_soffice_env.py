import subprocess
from pathlib import Path

import paper_splitter.services.formula_preview as fp


def test_env_soffice_takes_precedence(monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_SOFFICE", "/bundled/soffice")
    assert fp._resolve_soffice() == "/bundled/soffice"


def test_falls_back_to_which(monkeypatch):
    monkeypatch.delenv("PAPER_SPLITTER_SOFFICE", raising=False)
    monkeypatch.setattr(fp.shutil, "which", lambda name: "/usr/bin/soffice")
    assert fp._resolve_soffice() == "/usr/bin/soffice"


def test_import_converts_metafile_using_bundled_writer(tmp_path, monkeypatch):
    from PIL import Image
    from paper_splitter.parsers.word import ParsedBlock, _batch_wmf_to_png

    src = tmp_path / "diagram.emf"
    src.write_bytes(b"placeholder")
    bundled = str(tmp_path / "bundled Writer" / "soffice.exe")
    monkeypatch.setenv("PAPER_SPLITTER_SOFFICE", bundled)
    monkeypatch.setenv("PATH", "")

    def convert(args, **kwargs):
        assert args[0] == bundled
        assert any(arg.startswith("-env:UserInstallation=file:") for arg in args)
        outdir = Path(args[args.index("--outdir") + 1])
        Image.new("RGB", (8, 8), "black").save(outdir / "diagram.png")

    monkeypatch.setattr(subprocess, "run", convert)
    block = ParsedBlock("question", "image", 1, 1, image_path=str(src))
    _batch_wmf_to_png([block])
    assert Path(block.image_path) == src.with_suffix(".png")
    assert Path(block.image_path).is_file()

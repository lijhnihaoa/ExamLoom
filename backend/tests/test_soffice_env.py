import importlib

import paper_splitter.services.formula_preview as fp


def test_env_soffice_takes_precedence(monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_SOFFICE", "/bundled/soffice")
    assert fp._resolve_soffice() == "/bundled/soffice"


def test_falls_back_to_which(monkeypatch):
    monkeypatch.delenv("PAPER_SPLITTER_SOFFICE", raising=False)
    monkeypatch.setattr(fp.shutil, "which", lambda name: "/usr/bin/soffice")
    assert fp._resolve_soffice() == "/usr/bin/soffice"

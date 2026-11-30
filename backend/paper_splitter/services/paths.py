import os
from pathlib import Path


def data_home() -> Path:
    env = os.environ.get("PAPER_SPLITTER_HOME")
    if env:
        return Path(env)
    return Path.home() / ".paper_splitter"


def papers_dir() -> Path:
    d = data_home() / "papers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def paper_dir(paper_id: str):
    d = papers_dir() / paper_id
    d.mkdir(parents=True, exist_ok=True)
    return d

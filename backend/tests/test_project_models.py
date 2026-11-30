import pytest
from sqlalchemy import select
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.models.project import Project
from paper_splitter.models.project_block import ProjectBlock


@pytest.fixture
def db(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path/'t.db'}")
    Base.metadata.create_all(engine)
    return engine


def test_create_project(db):
    pid = str(ULID())
    with session_scope(db) as s:
        s.add(Project(id=pid, name="期中复习"))
    with session_scope(db) as s:
        p = s.execute(select(Project).where(Project.id == pid)).scalar_one()
        assert p.name == "期中复习"
        assert p.drag_with_answer == 1
        assert p.answer_display_mode == "per_question"
        assert p.paper_size == "A4"


def test_project_block_reference(db):
    paper_id = str(ULID())
    block_id = str(ULID())
    project_id = str(ULID())
    pb_id = str(ULID())
    with session_scope(db) as s:
        s.add(Paper(id=paper_id, filename="x.docx", file_path="x.docx",
                    file_type="docx", status="done"))
        s.add(Block(id=block_id, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1))
        s.add(Project(id=project_id, name="p1"))
        s.add(ProjectBlock(id=pb_id, project_id=project_id, block_id=block_id,
                           slot="question", sort_order=100))
    with session_scope(db) as s:
        pb = s.get(ProjectBlock, pb_id)
        assert pb.slot == "question"
        assert pb.sort_order == 100


def test_delete_project_cascades_project_blocks(db):
    paper_id = str(ULID())
    block_id = str(ULID())
    project_id = str(ULID())
    pb_id = str(ULID())
    with session_scope(db) as s:
        s.add(Paper(id=paper_id, filename="x", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=block_id, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1))
        s.add(Project(id=project_id, name="p1"))
        s.add(ProjectBlock(id=pb_id, project_id=project_id, block_id=block_id,
                           slot="question", sort_order=100))
    with session_scope(db) as s:
        s.delete(s.get(Project, project_id))
    with session_scope(db) as s:
        # 项目块引用应被级联删除
        assert s.get(ProjectBlock, pb_id) is None
        # 原始块不应被删
        assert s.get(Block, block_id) is not None

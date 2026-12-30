import asyncio
import json
import shutil
import time
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Request, Response
from pydantic import BaseModel, Field
from ulid import ULID
from sqlalchemy import select, func
from sse_starlette.sse import EventSourceResponse
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.models.project_block import ProjectBlock
from paper_splitter.services.paths import (
    UnsafePathError,
    data_home,
    paper_dir,
    paper_dir_path,
)
from paper_splitter.services.progress import bus
from paper_splitter.services.hashing import sha256_file
from paper_splitter.services.image_sizing import inline_img_height_em


def _one_formula_meta(i: dict) -> dict:
    """单个公式的前端最小字段。inline_img 额外带 height_em（按原始尺寸算的显示高度），
    前端据此覆盖写死的 2.6em，避免单字符小图被拉大。"""
    m = {'kind': i.get('kind'), 'mathml': i.get('mathml')}
    if i.get('kind') == 'inline_img':
        m['height_em'] = round(inline_img_height_em(i), 3)
    return m


def _formulas_meta(raw: str | None) -> list[dict]:
    """从 block.formulas (JSON) 抽出前端需要的最小字段。"""
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [_one_formula_meta(i) for i in items if isinstance(i, dict)]


def _tables_meta(raw: str | None) -> list[dict]:
    """从 block.tables (JSON) 抽出前端需要的字段(去掉 xml 节省载荷)。"""
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [{
        'rows': i.get('rows', 0),
        'cols': i.get('cols', 0),
        'cells': i.get('cells', []),
        'cell_spans': i.get('cell_spans', []),
    } for i in items if isinstance(i, dict)]


def _image_meta(raw: str | None) -> list[dict]:
    """从 block.image_meta (JSON) 解析图片展示元数据。"""
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [i for i in items if isinstance(i, dict)]


def _answer_items(raw: str | None) -> list[dict]:
    """从 block.answer_items (JSON) 解析成 [{num, content_text, formulas?}, ...]。"""
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [i for i in items if isinstance(i, dict) and 'num' in i]


router = APIRouter(prefix="/api/papers")

# 上传接口仅接受 DOCX。PDF 的版面分块可能把一道题拆开，因此在入队前提示转换格式。
ALLOWED = {".docx"}


def get_engine():
    db_path = data_home() / "paper_splitter.db"
    engine = make_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    return engine


@router.post("")
async def upload(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    engine=Depends(get_engine),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext == ".pdf":
        raise HTTPException(
            400, "PDF 暂不支持，请在 Word 中打开后「另存为 .docx」再上传。"
        )
    if ext not in ALLOWED:
        raise HTTPException(400, "仅支持 .docx 文件")

    # 1. 写入临时目录（其 ULID 在未命中时直接复用为正式 pid）
    pid = str(ULID())
    d = paper_dir(pid)
    dst = d / f"original{ext}"
    with dst.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    # 2. 算 hash
    h = sha256_file(dst)

    # 3. 查重
    cleanup_dirs: list[Path] = []
    reused_body: dict | None = None
    file_type = "docx"  # PDF 已在入口收口,此处必为 docx

    with session_scope(engine) as s:
        old = s.execute(
            select(Paper).where(Paper.content_hash == h)
                          .order_by(Paper.created_at.desc())
                          .limit(1)
        ).scalar_one_or_none()

        if old is not None and old.status != "failed":
            # 4a. 复用：旧条目置顶；本次上传的临时目录待清理
            cleanup_dirs.append(d)
            old.created_at = int(time.time())
            reused_body = {**_to_dict(old), "reused": True}
        else:
            if old is not None and old.status == "failed":
                # 4b. 删旧 failed 行；其目录留到 session 提交后再清理
                cleanup_dirs.append(paper_dir_path(old.id))
                s.delete(old)

            # 4c. 新建
            p = Paper(
                id=pid,
                filename=file.filename or "unnamed",
                file_path=str(dst.relative_to(data_home().resolve())),
                file_type=file_type,
                status="queued",
                content_hash=h,
            )
            s.add(p)

    # session 已 commit，安全地清理待删目录
    for path in cleanup_dirs:
        shutil.rmtree(path, ignore_errors=True)

    if reused_body is not None:
        response.status_code = 200
        return reused_body

    # 5. 入队（仅新建路径触发）
    queue = getattr(request.app.state, "parse_queue", None)
    if queue is not None:
        await queue.enqueue(pid, dst)

    response.status_code = 201
    return {
        "id": pid, "filename": file.filename, "file_type": file_type,
        "status": "queued", "progress": 0, "reused": False,
    }


@router.get("")
def list_papers(archived: bool = False, engine=Depends(get_engine)):
    """默认只返回活跃试卷;?archived=true 返回已归档。散题集不参与归档,始终算活跃。"""
    flag = 1 if archived else 0
    with session_scope(engine) as s:
        rows = s.execute(
            select(Paper).where(Paper.archived == flag).order_by(Paper.created_at.desc())
        ).scalars().all()
        return [_to_dict(p) for p in rows]


@router.get("/{pid}")
def get_paper(pid: str, engine=Depends(get_engine)):
    with session_scope(engine) as s:
        p = s.get(Paper, pid)
        if not p:
            raise HTTPException(404)
        return _to_dict(p)


@router.delete("/{pid}", status_code=204)
def delete_paper(pid: str, engine=Depends(get_engine)):
    if pid == "scratchpad":
        raise HTTPException(400, "散题集不能删除")
    try:
        d = paper_dir_path(pid)
    except UnsafePathError:
        raise HTTPException(400, "非法试卷 ID")
    with session_scope(engine) as s:
        p = s.get(Paper, pid)
        if not p:
            raise HTTPException(404)
        s.delete(p)
    # 删除文件目录
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    return Response(status_code=204)


class ArchiveBody(BaseModel):
    archived: bool


@router.patch("/{pid}/archive")
def set_archived(pid: str, body: ArchiveBody, engine=Depends(get_engine)):
    """归档/恢复试卷。归档只从试卷栏收起,不删块,成品仍可重复导出。"""
    if pid == "scratchpad":
        raise HTTPException(400, "散题集不能归档")
    with session_scope(engine) as s:
        p = s.get(Paper, pid)
        if not p:
            raise HTTPException(404)
        p.archived = 1 if body.archived else 0
        p.updated_at = int(time.time())
        return _to_dict(p)


@router.get("/{pid}/usage")
def paper_usage(pid: str, engine=Depends(get_engine)):
    """删除护栏:统计该卷题块被多少个(去重)成品引用。删除会级联毁掉这些成品里的题。"""
    with session_scope(engine) as s:
        if not s.get(Paper, pid):
            raise HTTPException(404)
        count = s.execute(
            select(func.count(func.distinct(ProjectBlock.project_id)))
            .select_from(ProjectBlock)
            .join(Block, ProjectBlock.block_id == Block.id)
            .where(Block.paper_id == pid)
        ).scalar_one()
        return {"project_count": int(count)}


def _to_dict(p: Paper) -> dict:
    return {
        "id": p.id, "filename": p.filename, "file_type": p.file_type,
        "status": p.status, "progress": p.progress,
        "stage_message": p.stage_message, "error_message": p.error_message,
        "archived": bool(p.archived), "created_at": p.created_at,
    }


READY_STATES = ("structure_ready", "preview_ready", "partial_ready", "media_ready")


def ready_replay_event(p: Paper) -> dict | None:
    if p.status not in READY_STATES:
        return None
    event_name = "preview_ready" if p.status == "partial_ready" else p.status
    return {
        "event": event_name,
        "data": json.dumps({
            "event": event_name,
            "stage": p.status,
            "progress": p.progress or 0,
            "warning": "media_failure" if p.status == "partial_ready" else None,
        }),
    }


@router.get("/{pid}/blocks")
def list_blocks(pid: str, region: str | None = None, engine=Depends(get_engine)):
    # 散题集不分 region，前端切 region tab 也始终返回全部
    if pid == "scratchpad":
        region = None
    with session_scope(engine) as s:
        q = (
            select(Block)
            .where(Block.paper_id == pid)
            .order_by(Block.region, Block.order_in_region)
        )
        if region:
            q = q.where(Block.region == region)
        rows = s.execute(q).scalars().all()
        return [
            {
                "id": b.id,
                "paper_id": b.paper_id,
                "region": b.region,
                "type": b.type,
                "original_number": b.original_number,
                "order_in_region": b.order_in_region,
                "content_text": b.content_json,
                "image_path": b.image_path,
                "image_meta": _image_meta(b.image_meta),
                "confidence": b.confidence,
                "fallback_reason": b.fallback_reason,
                "formulas_meta": _formulas_meta(b.formulas),
                "tables_meta": _tables_meta(b.tables),
                "answer_items": _answer_items(b.answer_items),
                "media_status": b.media_status,
                "missing_media_count": b.missing_media_count,
                "media_error": b.media_error,
            }
            for b in rows
        ]


@router.get("/{pid}/progress")
async def progress(pid: str, engine=Depends(get_engine)):
    q = bus.subscribe(pid)

    async def gen():
        try:
            # 先订阅再查 DB，避免 worker 在查询期间完成导致事件丢失
            with session_scope(engine) as s:
                p = s.get(Paper, pid)
                if p is None:
                    return
                if p.status == "done":
                    yield {"event": "done", "data": json.dumps({"event": "done"})}
                    return
                if p.status == "failed":
                    yield {"event": "failed", "data": json.dumps({"event": "failed", "error": p.error_message or ""})}
                    return
                replay = ready_replay_event(p)
                if replay is not None:
                    yield replay
                # 中间态（extracting / splitting / scoring / formula_preview）：
                # 立即把 DB 里的当前 stage 当首个 progress event yield 给客户端，
                # 让 late subscribers 即使错过 worker 已发布的 events，也能看到正确进度。
                # 'queued' 不重复 push —— 前端 placeholder 替换后默认就显示 '待解析'。
                elif p.status not in ("queued",):
                    yield {
                        "event": "progress",
                        "data": json.dumps({"stage": p.status, "progress": p.progress or 0}),
                    }
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=30)
                    yield {"event": ev.get("event", "progress"), "data": json.dumps(ev)}
                    if ev.get("event") in ("done", "failed"):
                        break
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
        finally:
            bus.unsubscribe(pid, q)

    return EventSourceResponse(gen())


class ManualAnswerBody(BaseModel):
    content_text: str = Field(min_length=1, max_length=10000)


@router.put("/{pid}/manual_answers/{num}", status_code=204)
def put_manual_answer(
    pid: str,
    num: int,
    body: ManualAnswerBody,
    engine=Depends(get_engine),
):
    from paper_splitter.models.paper_manual_answer import PaperManualAnswer
    with session_scope(engine) as s:
        if s.get(Paper, pid) is None:
            raise HTTPException(404, "paper not found")
        now = int(time.time())
        row = s.get(PaperManualAnswer, (pid, num))
        if row is None:
            s.add(PaperManualAnswer(
                paper_id=pid, num=num, content_text=body.content_text,
                created_at=now, updated_at=now,
            ))
        else:
            row.content_text = body.content_text
            row.updated_at = now
    return Response(status_code=204)


@router.delete("/{pid}/manual_answers/{num}", status_code=204)
def delete_manual_answer(
    pid: str,
    num: int,
    engine=Depends(get_engine),
):
    from paper_splitter.models.paper_manual_answer import PaperManualAnswer
    with session_scope(engine) as s:
        row = s.get(PaperManualAnswer, (pid, num))
        if row is not None:
            s.delete(row)
    return Response(status_code=204)

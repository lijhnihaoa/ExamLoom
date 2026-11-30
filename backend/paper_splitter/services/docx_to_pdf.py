"""docx → pdf 高保真导出。

普通 PDF 导出走 WeasyPrint，公式是位图、字号与正文对不齐；这里用 LibreOffice
headless 把带 OMML 矢量公式的 docx 直接转成 PDF，排版与「Word 另存为 PDF」一致。
复用 formula_preview 里的 soffice 封装（二进制探测、env、全局并发信号量）。
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from paper_splitter.services.formula_preview import (
    _SOFFICE,
    _soffice_env,
    soffice_global_lock,
)


class DocxToPdfError(RuntimeError):
    """soffice 缺失或转换失败时抛出，供端点转成友好的 HTTP 响应。"""


def docx_to_pdf(docx_bytes: bytes, timeout: int = 120) -> bytes:
    """把 docx 字节转成 pdf 字节。

    soffice 不可用、超时或输出缺失时抛 DocxToPdfError。
    """
    if _SOFFICE is None:
        raise DocxToPdfError("未找到 LibreOffice(soffice)，无法生成高保真 PDF。")

    work = Path(tempfile.mkdtemp(prefix="_d2p_"))
    profile_dir = work / "profile"
    runtime_dir = work / "runtime"
    profile_dir.mkdir()
    runtime_dir.mkdir()
    src = work / "input.docx"
    src.write_bytes(docx_bytes)
    try:
        env = _soffice_env(runtime_dir)
        with soffice_global_lock:
            try:
                subprocess.run(
                    [_SOFFICE, f"-env:UserInstallation={profile_dir.as_uri()}",
                     "--headless", "--convert-to", "pdf",
                     "--outdir", str(work), str(src)],
                    check=True, capture_output=True, timeout=timeout, env=env,
                )
            except subprocess.TimeoutExpired as e:
                raise DocxToPdfError(f"LibreOffice 转换超时（{timeout}s）。") from e
            except subprocess.CalledProcessError as e:
                detail = (e.stderr or b"").decode("utf-8", "replace").strip()
                raise DocxToPdfError(f"LibreOffice 转换失败：{detail}") from e
        out = work / "input.pdf"
        if not out.exists():
            raise DocxToPdfError("LibreOffice 未产出 PDF 文件。")
        return out.read_bytes()
    finally:
        shutil.rmtree(work, ignore_errors=True)

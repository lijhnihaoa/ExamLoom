"""docx → pdf 高保真导出。

普通 PDF 导出走 WeasyPrint，公式是位图、字号与正文对不齐；这里用 LibreOffice
headless 把带 OMML 矢量公式的 docx 直接转成 PDF，排版与「Word 另存为 PDF」一致。
统一委托 soffice_runner 执行（无头 env、进程树超时回收、系统临时目录容错清理）。
"""
import subprocess
from pathlib import Path

from paper_splitter.services.formula_preview import (
    _SOFFICE,
    _soffice_env,
    soffice_global_lock,
)
from paper_splitter.services.soffice_runner import run_soffice, temp_soffice_dir


class DocxToPdfError(RuntimeError):
    """soffice 缺失或转换失败时抛出，供端点转成友好的 HTTP 响应。"""


def docx_to_pdf(docx_bytes: bytes, timeout: int = 120) -> bytes:
    """把 docx 字节转成 pdf 字节。

    soffice 不可用、超时或输出缺失时抛 DocxToPdfError。
    """
    if _SOFFICE is None:
        raise DocxToPdfError("未找到 LibreOffice(soffice)，无法生成高保真 PDF。")

    with temp_soffice_dir(prefix="_d2p_") as work:
        src = work / "input.docx"
        src.write_bytes(docx_bytes)
        try:
            run_soffice(
                _SOFFICE,
                "pdf",
                [src],
                outdir=work,
                timeout=timeout,
                lock=soffice_global_lock,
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

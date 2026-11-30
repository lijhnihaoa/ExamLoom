"""docx_to_pdf 的 UserInstallation 必须是合法 file URI。

与 formula_preview 同源缺陷：Windows 上 profile 路径 C:\\... 若用
f"file://{profile_dir}" 拼接会得到畸形的 file://C:\\...，LibreOffice 解析失败
（「配置文件 bootstrap.ini 已损坏」），高保真链路崩→回退 WeasyPrint，打包版
Windows 缺 libpango/libcairo→503。故必须走 Path.as_uri()（file:///...）。
POSIX 下绝对路径以 / 开头，凑巧合法，该缺陷只在 Windows 暴露。
"""
from unittest.mock import MagicMock, patch


def test_docx_to_pdf_userinstall_is_valid_file_uri(tmp_path):
    captured = {}

    def fake_run(cmd, *a, **kw):
        captured["cmd"] = cmd
        # 让 out = work/"input.pdf" 存在，避免 DocxToPdfError("未产出")
        outdir = cmd[cmd.index("--outdir") + 1]
        from pathlib import Path
        (Path(outdir) / "input.pdf").write_bytes(b"%PDF-1.4\n")
        return MagicMock(returncode=0)

    with (
        patch("paper_splitter.services.docx_to_pdf._SOFFICE", "soffice"),
        patch("paper_splitter.services.docx_to_pdf.subprocess.run", side_effect=fake_run),
    ):
        from paper_splitter.services.docx_to_pdf import docx_to_pdf
        docx_to_pdf(b"fake docx bytes")

    ui_arg = next(
        str(arg)
        for arg in captured["cmd"]
        if str(arg).startswith("-env:UserInstallation=")
    )
    url = ui_arg.split("=", 1)[1]
    assert url.startswith("file:///"), url
    assert "\\" not in url, url

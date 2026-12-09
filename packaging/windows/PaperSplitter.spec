# PyInstaller spec —— 在 Windows 构建机上：
#   cd backend && pyinstaller ../packaging/windows/PaperSplitter.spec
# 由 packaging/windows/build-online.py 在 CI 中调用；需设置 GTK3_RUNTIME_BIN 并先构建前端。
import os
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

# spec 在 backend/ 下执行，SPECPATH 指向 packaging/windows
REPO = Path(os.path.abspath(SPECPATH)).parents[1]
BACKEND = REPO / "backend"

datas = [
    (str(REPO / "frontend" / "dist"), "frontend/dist"),
    (str(BACKEND / "alembic.ini"), "."),
    (str(BACKEND / "migrations"), "migrations"),
]
# 收全 paper_splitter 包内所有非 .py 数据文件（题号规则 yaml、OMML/MTEF→MathML 的
# xsl、导出模板 j2/css 等）。逐个手写易漏（曾漏 parsers/rules、services/xsl，
# 导致解析时 FileNotFoundError）；collect_data_files 一次性收齐，新增文件也不漏。
datas += collect_data_files("paper_splitter")

# weasyprint 的 GTK 动态库 + 解析/导出依赖的 native 资源
binaries = []
for pkg in ("weasyprint",):
    binaries += collect_dynamic_libs(pkg)

# GTK3 运行库：weasyprint 回退路径依赖（libgobject/pango/cairo 等），不在 weasyprint 包内，
# 需从 GTK3 Runtime 的 bin 目录收集进冻结包，才能在未装 GTK 的干净机器上跑回退。
gtk_bin = Path(os.environ["GTK3_RUNTIME_BIN"])
fonts = gtk_bin.parent / "etc" / "fonts"
for required in ("libgobject-2.0-0.dll", "libpango-1.0-0.dll", "libpangoft2-1.0-0.dll",
                 "libharfbuzz-0.dll", "libfontconfig-1.dll"):
    if not (gtk_bin / required).is_file():
        raise FileNotFoundError(gtk_bin / required)
if not (fonts / "fonts.conf").is_file():
    raise FileNotFoundError(fonts / "fonts.conf")
binaries += [(str(dll), ".") for dll in sorted(gtk_bin.glob("*.dll"))]
datas.append((str(fonts), "etc/fonts"))

hiddenimports = []
for pkg in ("uvicorn", "weasyprint", "pymupdf", "fitz", "pdfplumber",
            "paper_splitter"):
    hiddenimports += collect_submodules(pkg)

a = Analysis(
    [str(REPO / "packaging" / "windows" / "launcher.py")],
    pathex=[str(BACKEND)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PaperSplitter",
    console=False,            # 无终端窗口；排错时临时改 True
    icon=str(Path(SPECPATH) / "app.ico"),
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False,
    name="PaperSplitter",
)

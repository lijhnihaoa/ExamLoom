# PaperMaker / PaperSplitter 第三方声明

本项目原创代码采用 [GNU Affero General Public License 第 3 版](LICENSE)（SPDX：`AGPL-3.0-only`）。第三方作品仍保留其原版权和许可；本项目的授权不涉及使用者导入的试卷、图片或字体。Windows 安装目录顶层有 `LICENSE` 和本文件，第三方声明在 `licenses\` 和 `libreoffice\`。

## 源码仓库中的第三方作品

| 作品 | 使用位置与适用条款 |
| --- | --- |
| Jure Triglav 的 [mathtype](https://github.com/jure/mathtype/tree/80413caa2b57d957a3c4ec20c2a681606a937c92) 和 [mathtype_to_mathml](https://github.com/jure/mathtype_to_mathml/tree/db2030b16be7e429340b1b53eb615471441ed3d4) | MTEF 解析移植、XSL 和上游测试样本。Copyright (c) 2015 Jure Triglav；两份 MIT 声明见 [LICENSE_jure.md](backend/paper_splitter/services/mtef_to_mathml/LICENSE_jure.md)，安装后为 `licenses\LICENSE_jure.md`。 |
| [plurimath/omml2mathml](https://github.com/plurimath/omml2mathml/tree/324d0581ee3f51850052507ca07a16eb55b0458d) | `backend/paper_splitter/services/xsl/omml2mml.xsl` 对应上游同名样式表。[上游说明](https://github.com/plurimath/omml2mathml/blob/324d0581ee3f51850052507ca07a16eb55b0458d/README.adoc) 追溯到 TEI Stylesheets 所分发的 Microsoft 预发布样式表；这里选择 [TEI 双许可中的 BSD 2-Clause](packaging/windows/licenses/TEI-LICENCE.txt)，并保留 [Ribose 的 BSD 声明](packaging/windows/licenses/omml2mathml-BSD.txt)。 |
| [Vite create-vite 模板](https://github.com/vitejs/vite/tree/v8.0.9/packages/create-vite/template-vue-ts/public) | `frontend/public/favicon.svg`、`icons.svg` 来自模板。保留 [Vite MIT 声明](packaging/windows/licenses/Vite-MIT.txt)。相关标志和商标属于各自权利人。 |

## 构建时加入的组件

| 组件 | 条款、声明与源码 |
| --- | --- |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) 和 [MuPDF](https://github.com/ArtifexSoftware/mupdf) | PDF 渲染及文本提取。Artifex 提供 AGPLv3 或商业许可；本项目选择 AGPLv3。随包保留 PyMuPDF 的声明及完整 AGPL 文本。版本和底层 MuPDF 版本分别见 `licenses/inventory.json` 的 `python_packages` 和 `mupdf_version`；提供源码时包括对应版本的 MuPDF、PyMuPDF 及编译所用的第三方代码、补丁和脚本。 |
| [LibreOffice](https://www.libreoffice.org/about-us/licenses/) | 作为独立程序随 Windows 版分发。保留原发行目录中的 `libreoffice/license.txt`、`LICENSE.html`、`NOTICE`、版权和其他声明。其本体按 MPL 2.0 分发；其中的库、扩展、词典和字体分别适用发行版列出的条款。构建号见 `libreoffice/program/version.ini`；用该构建号配对[源码归档](https://downloadarchive.documentfoundation.org/libreoffice/old/)。 |
| [KaTeX](https://github.com/KaTeX/KaTeX) 及其字体 | JavaScript 代码为 MIT。若构建包含 KaTeX 字体，字体文件另按 [SIL Open Font License 1.1](packaging/windows/licenses/OFL-1.1.txt) 分发。字体内嵌声明：Copyright (c) 2009–2010 Design Science, Inc.; Copyright (c) 2014–2018 Khan Academy。保留各内嵌 Reserved Font Name（KaTeX_AMS、KaTeX_Caligraphic、KaTeX_Fraktur、KaTeX_Main、KaTeX_Math、KaTeX_SansSerif、KaTeX_Script、KaTeX_Size1 至 Size4、KaTeX_Typewriter）。 |
| Python、JavaScript 和原生运行库 | `licenses/python/` 保存 CPython、PyInstaller 引导程序许可（含 bootloader 例外）、可匹配的 Python 发行包及其 wheel 内声明；例如 pdfplumber 的依赖 pypdfium2 带有 PDFium 和第三方组件的多份声明。`licenses/npm/` 保存前端依赖声明。对未附正文的特定版本，另保留 [webencodings 0.5.1 原文](packaging/windows/licenses/webencodings-0.5.1.txt)（[对应源码](https://github.com/SimonSapin/python-webencodings/tree/fa2cb5d75ab41e63ace691bc0825d3432ba7d694)）、[Vue Devtools API 6.6.4 原文](packaging/windows/licenses/@vue+devtools-api-6.6.4.txt)（[对应源码](https://github.com/vuejs/vue-devtools/tree/df6ab6bb7791a7a525a97990de73b3ea5e9a1941)）。 |
| greenlet 3.5.6 | SQLAlchemy 在 Windows x64 使用的扩展。greenlet 声明 `MIT AND PSF-2.0`。主体保留 Armin Rigo、Christian Tismer 和贡献者的 MIT 声明，来自 Stackless Python 的平台切换代码采用 PSF 许可。安装后的 `licenses/` 目录提供两份原文。[MIT 声明](packaging/windows/licenses/greenlet-3.5.6.txt) · [PSF 声明](packaging/windows/licenses/greenlet-3.5.6-PSF.txt) |
| [GTK for Windows Runtime](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer) | WeasyPrint 可使用随 Windows 包提供的 GLib、Pango、Cairo 等 DLL；各组件许可不同。`licenses/gtk/runtime-notice.txt` 是运行库打包者的说明，不能代替各 DLL 的完整许可、版权声明和需要提供的源码。 |

界面和导出样式中列出的 Microsoft YaHei、Calibri、宋体、Noto 等字体名称是对本机字体的引用。不要因配置中出现这些名称就从操作系统复制字体分发；LibreOffice 自带字体按它的发行说明处理。

本次核对的 GTK 运行库来自[打包者 2022-01-04 发行版](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer/releases/tag/2022-01-04)，GTK 核心为 3.24.31，附其[原版 COPYING](packaging/windows/licenses/GTK-3.24.31-COPYING.txt)。这份文本只针对 GTK 核心。Windows 安装器另附构建所用 CPython 的 `LICENSE.txt`，位于 `licenses/python/CPython-LICENSE.txt`。

本产品的字体渲染使用了 [FreeType 项目](https://freetype.org/)的成果。安装器选用的 30 个 GTK 运行库 DLL 均与该发行版中的文件逐字节一致。第三方附件的 `gtk/DLL-SOURCES.md` 按 22 个组件说明各自的源码、配方、补丁和许可。其中 18 个组件有签名的 MSYS2 原包可独立比对，另外 4 个组件的证据分别记录了 DLL 版本、构建路径、历史配方或对应源码目录的 Git tree。

## 发布二进制时如何提供源码

在 Windows Release 下载页并列提供 Tag 对应的项目源码、安装后的组件清单、SPDX SBOM、构建清单，以及该安装器需要随附的第三方源码和声明 ZIP。MIT、BSD、ISC 和 Apache 等组件按各自条款保留许可、版权及适用的 NOTICE。对与 AGPL 程序一起构成覆盖作品的代码，另提供可供修改的源码和构建脚本。微软运行库按微软的再分发条款处理。

源码与声明附件由 `PAPERMAKER_THIRD_PARTY_SOURCES_URL` 和 `PAPERMAKER_THIRD_PARTY_SOURCES_SHA256` 指定。发布时使用安装后取出的 `licenses/inventory.json`，先比对构建依赖与 Tag 锁文件，再按仓库审核记录逐个计算 ZIP 内所需文件的 SHA-256。组件变化、材料不符或仍有待核事项都会中止二进制发布。使用相同依赖的后续应用版本可复用已核实的附件。[第三方材料审核记录](packaging/windows/offline/source-review.json)

greenlet 3.5.6 的完整 PyPI 源码包 SHA-256 为 `8e67c43bdfc88d5fee6db0d3e40175b362fc95fb85f0412d233b9b203c53a575`。Tag 中的两份声明也按各自的 SHA-256 核验，并随 Windows 安装器分发。[greenlet 官方源码包](https://files.pythonhosted.org/packages/3e/6e/0091f175ccd02b02bc8811bbcbcc6ac2e980be116e3b2f7a736ca322bf84/greenlet-3.5.6.tar.gz)

维护者可在本地运行以下命令复核。第一条按实际 Python、npm、原生组件及构建待核记录输出指纹，供更新依赖时定位变化。确认来源和交付条件后，在审核记录中填写依据、所需材料及其 SHA-256，并关闭已解决的 `open_items`。第二条检查实际要上传的 ZIP。

```console
python tools/check_release_sources.py --root . --version 1.2.0 --inventory inventory.json --print-inputs
python tools/check_release_sources.py --root . --version 1.2.0 --inventory inventory.json --archive third-party-sources.zip
```

1.2.0 的源码材料包括匹配构建 ID 的 LibreOffice 四份官方源码包、Windows 构建配置及同一提交列出的 149 个外部归档。OpenSymbol 可编辑字体在核心源码的 `extras/source/truetype/symbol/` 中。pypdfium2 5.10.1 所带的 PDFium 151.0.7891.0 与上游 Windows x64 发行文件逐字节一致，其原始许可与 GN 构建参数在 `evidence/pdfium-notices.zip` 中。[LibreOffice 构建输入](https://github.com/LibreOffice/core/blob/0229ac93fcf0d7cbc6376066c6f35021cef002dc/download.lst) · [PDFium Windows 发行材料](https://github.com/bblanchon/pdfium-binaries/releases/tag/chromium%2F7891)

Windows x64 安装包还使用 Microsoft Visual C++ x64 运行库 14.50.35719，DLL 随应用和 LibreOffice 放在各自的程序目录。12 个 DLL 的 SHA-256 与原始 VC++ CAB 对应，指纹见安装后的 `licenses/inventory.json`。材料附件中保留该版本微软原版运行库所指的许可及再分发清单。[微软运行库条款](https://aka.ms/VCRedistLicense) · [Visual Studio 2026 再分发清单](https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution)

本版使用 CPython 3.11.18，安装后可在 `licenses/python/CPython-LICENSE.txt` 查看许可。构建工具的版本、许可与源码入口见 [CPython 发行来源](https://github.com/astral-sh/python-build-standalone/releases/tag/20261124) 和 [Node.js、npm、Lightning CSS 与 Inno Setup 声明](packaging/windows/offline/node-inno.md)。

1. 在同一下载页把该安装包与其完整 Corresponding Source 并列提供，供接收者免费取得（AGPLv3 第 6(d) 条）。标明准确的项目提交、发行包版本和校验值；包括构建、安装及控制这些过程所需的脚本、补丁，以及构成覆盖作品的依赖源码。只附 GitHub 主页、当前主分支或一份依赖清单不能说明该二进制对应的源码。
2. 同时说明如何取得所捆绑 LibreOffice 的确切源码（MPL 2.0 第 3.2 条）以及按各自条款需要提供的原生库源码。核对 PyMuPDF 内含的 MuPDF、字体/编解码库，GTK 及其 DLL、CPython 和 wheel 内原生组件；必要时补齐各发行版的许可和通知，保留 LGPL 等条款要求的替换、重新链接和源码获取条件。不要从安装器供应商的一页链接推断所有组件都已满足分发条件。
3. Windows 构建生成的 `licenses/inventory.json` 记录这次构建的版本、部分二进制指纹及待复核项。`python_packages` 来自冻结记录和同一环境的 wheel 记录；`npm_packages` 是安装过的生产依赖，包含可能被前端构建移除的代码。它不覆盖每个静态链接的组件，也不证明旧安装包对应当前工作树。发布者应对照实际文件和来源消除这些待复核项，并保存完整来源材料。
4. 如果在网络上运行修改版，并让用户通过网络与其交互，还应按 AGPLv3 第 13 条向这些用户显著提供免费取得所运行修改版 Corresponding Source 的方式。

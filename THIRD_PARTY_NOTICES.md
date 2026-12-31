# 织卷 ExamLoom 第三方声明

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
| Python、JavaScript 和原生运行库 | `licenses/python/` 保存 CPython、PyInstaller 引导程序许可（含 bootloader 例外）、可匹配的 Python 发行包及其 wheel 内声明。`licenses/npm/` 保存前端生产依赖声明。对未附正文的特定依赖，另保留 [webencodings 0.5.1 原文](packaging/windows/licenses/webencodings-0.5.1.txt)（[对应源码](https://github.com/SimonSapin/python-webencodings/tree/fa2cb5d75ab41e63ace691bc0825d3432ba7d694)）、[Vue Devtools API 6.6.4 原文](packaging/windows/licenses/@vue+devtools-api-6.6.4.txt)（[对应源码](https://github.com/vuejs/vue-devtools/tree/df6ab6bb7791a7a525a97990de73b3ea5e9a1941)，打包脚本支持按包名前缀回退匹配小/主版本补丁）。 |
| greenlet | SQLAlchemy 在 Windows x64 使用的扩展。greenlet 声明 `MIT AND PSF-2.0`。主体保留 Armin Rigo、Christian Tismer 和贡献者的 MIT 声明，来自 Stackless Python 的平台切换代码采用 PSF 许可。安装后的 `licenses/` 目录提供对应声明与补丁原文。[MIT 声明](packaging/windows/licenses/greenlet-3.5.6.txt) · [PSF 声明](packaging/windows/licenses/greenlet-3.5.6-PSF.txt) |
| [GTK for Windows Runtime](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer) | WeasyPrint 使用随 Windows 包提供的 GLib、Pango、Cairo 等 DLL；各组件许可不同。`licenses/gtk/runtime-notice.txt` 是运行库打包者的说明，各 DLL 文件指纹记录在 `licenses/inventory.json` 与 SPDX 2.3 SBOM 中。 |

界面和导出样式中列出的 Microsoft YaHei、Calibri、宋体、Noto 等字体名称是对本机字体的引用。不要因配置中出现这些名称就从操作系统复制字体分发；LibreOffice 自带字体按它的发行说明处理。

当前构建工作流使用的 GTK 运行库来自[打包者 2022-01-04 发行版](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer/releases/tag/2022-01-04)，GTK 核心为 3.24.31，附其[原版 COPYING](packaging/windows/licenses/GTK-3.24.31-COPYING.txt)。这份文本只针对 GTK 核心。Windows 安装器另附构建所用 CPython 的 `LICENSE.txt`，位于 `licenses/python/CPython-LICENSE.txt`。

本产品的字体渲染使用了 [FreeType 项目](https://freetype.org/)的成果。安装器收集的 GTK 运行库 DLL 实际文件名与 SHA-256 指纹以当次构建导出的 `licenses/inventory.json` 与 Release 附件 SPDX 2.3 SBOM 为准。

## 发布二进制时如何追溯与提供源码

在 Windows Release 下载页并列提供 Tag 对应的项目源码归档、安装后导出的 `inventory.json`、SPDX 2.3 SBOM 和构建清单（`build-manifest.json`）。MIT、BSD、ISC 和 Apache 等组件按各自条款保留许可、版权及适用的 NOTICE。对与 AGPL 程序一起构成覆盖作品的代码，另按相应条款说明源码取得方式与构建脚本。微软运行库按微软的再分发条款处理。

发布工作流由 GitHub Actions 在线执行并自动生成组件清单和 SPDX 2.3 SBOM。构建前按 `packaging/windows/collect_notices.py` 收集当次构建的实际许可文件，安装验收阶段读回 `licenses/inventory.json` 并与 `frontend/package-lock.json` 交叉校验后发布。

Windows x64 安装包使用构建机（GitHub Actions `windows-latest`）随附的 Microsoft Visual C++ x64 运行库 DLL，并同步放入 `{app}` 与 `{app}\libreoffice\program` 目录。实际随包 DLL 列表与 SHA-256 指纹见当次构建导出的 `licenses/inventory.json` 与 SPDX 2.3 SBOM。[微软运行库条款](https://aka.ms/VCRedistLicense)

本版构建工作流使用 GitHub Actions `setup-python` 安装的 CPython 3.11 环境，具体补丁版本号记录在 `licenses/inventory.json` 的 `python` 字段中，许可文本位于安装后的 `licenses/python/CPython-LICENSE.txt`。

1. 在同一下载页把该安装包与其对应提交的项目源码归档并列提供，供接收者免费取得（AGPLv3 第 6(d) 条）。标明准确的项目提交、发行包版本和 SHA-256 校验值。
2. 说明所捆绑 LibreOffice 的官方归档地址与构建号（MPL 2.0 第 3.2 条），以及 PyMuPDF/MuPDF、GTK、CPython 和其他原生组件的实际版本与指纹。这些信息由 `licenses/inventory.json` 与 SPDX 2.3 SBOM 自动记录；发布者应对照实际文件和来源复核待办项（`review` 字段）。
3. Windows 构建生成的 `licenses/inventory.json` 记录这次构建的实际 Python、npm、原生运行库版本、DLL 指纹及待复核项。`python_packages` 来自冻结记录和同一环境的 wheel 记录；`npm_packages` 是安装过的生产依赖，包含可能被前端构建移除的代码。
4. 如果在网络上运行修改版，并让用户通过网络与其交互，还应按 AGPLv3 第 13 条向这些用户显著提供免费取得所运行修改版 Corresponding Source 的方式。

# 贡献指南

报告问题、改进试卷解析、完善界面或补充文档，都可以从这里开始。只想安装并使用软件，请看[项目首页](README.md)。

## 报告问题

先查已有的 [Issues](../../issues)。新建问题时，请写明版本、系统、操作步骤、预期和实际结果。解析问题请注明哪道题被错分，导出问题请注明是 DOCX 还是 PDF，以及使用的答案显示方式。

一份只保留出错题型的自编 `.docx`，往往比整份原卷更容易定位问题。请只上传有权公开的样本，移除姓名、学号、批注和文档属性中的个人信息。无法分享文件时，描述题号、公式或表格的排列方式也有帮助。

## 从源码运行

准备 Git、Python 3.11 或更新版本，以及带 npm 的 Node.js。推荐 Node.js 22.x（至少 22.13）或 24.x。下面两个终端都从仓库根目录开始。

**终端一：后端。** 首次运行先创建独立的数据目录，再执行数据库迁移。后续拉取包含迁移的更新时，在同一数据目录上重新执行 `alembic upgrade head`。

Windows PowerShell（示例使用 Python 3.11）：

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:PAPER_SPLITTER_HOME = (New-Item -ItemType Directory -Force ..\.run\data).FullName
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\paper-splitter.exe --reload
```

macOS / Linux：

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
export PAPER_SPLITTER_HOME="$(cd .. && pwd)/.run/data"
mkdir -p "$PAPER_SPLITTER_HOME"
alembic upgrade head
paper-splitter --reload
```

这组命令把数据库和试卷写入仓库的 `.run/data/`，Git 会忽略它。重新开终端时，也要设置同一个 `PAPER_SPLITTER_HOME`；不设置时源码版会使用用户目录下的 `.paper_splitter/`。打开 <http://127.0.0.1:4100/api/health>，看到 `"status":"ok"` 表示后端已启动。

**终端二：前端。**

```sh
cd frontend
npm ci
npm run dev -- --port 5173 --strictPort
```

打开 <http://localhost:5173>。开发模式下前端访问 `localhost:4100`，后端只允许来自 `http://localhost:5173` 的跨域请求。要查看构建后的界面，在 `frontend/` 执行 `npm run build`，然后重启后端并打开 <http://127.0.0.1:4100>。

要验证公式预览或高保真 PDF 导出，请安装含 Writer 的 LibreOffice，让 `soffice` 在 PATH 中可用，或在启动后端前把 `PAPER_SPLITTER_SOFFICE` 设为该可执行文件的绝对路径。PDF 导出的备用引擎 WeasyPrint 还需要 Pango 等系统库；安装方法见 [WeasyPrint 平台说明](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation)。

## 验证改动

| 位置 | 要运行的检查 |
| --- | --- |
| 仓库根目录 | Windows：`py -3.11 tools/check_public_repo.py`；macOS/Linux：`python tools/check_public_repo.py`，检查公开文件、设计文档链接和设计索引。 |
| `backend/` | Windows：`.\.venv\Scripts\python.exe -m pytest`；macOS/Linux：在已激活的虚拟环境中运行 `python -m pytest`。沿用上面的开发数据目录。 |
| `frontend/` | `npm test -- --run` 运行 Vitest；`npm run build` 检查 TypeScript 类型并生成前端静态文件。 |

回归测试可以使用[仓库内的自制样本](backend/tests/fixtures/papers/)。有授权的原卷可放在本地 `test_paper/`。在仓库根目录运行 `python tools/update_snapshots.py --list` 查看状态。原卷未变而解析规则改变时，先用 `--force --dry-run` 查看摘要，再按文件名生成并检查新基线。原卷和对应的 `backend/tests/snapshots/` 均由本机保管。[快照比较规则](docs/design/parser-snapshots.md)

在使用 `backend/.venv/bin/activate` 的 Bash 环境，可从仓库根目录运行 `python tools/install_git_hooks.py` 安装可选的 pre-push 钩子。它会覆盖同名钩子，推送前运行后端 pytest；检测到 pytest-xdist 时会并行执行。Windows 原生虚拟环境请使用表中的测试命令。

## 提交 Pull Request

一次 PR 集中解决一个问题。请使用仓库的 PR 模板，用简体中文写清楚修改前后的行为、问题触发条件和实际运行过的检查。修复解析问题时，尽量增加能复现问题的自编小样本或测试；改动界面时，写出可复现路径并附上使用自制样本的前后截图。修改数据库结构时，请一并提交 [Alembic 迁移](backend/migrations/versions/)。

提交前依次运行 `py -3.11 tools/check_public_repo.py`、后端 pytest、前端 Vitest 和前端构建。GitHub Actions 会重复运行这些检查，最后由名为 `ci passed` 的聚合任务报告结果。分支保护应把 `ci passed` 设为必需状态检查，要求至少一名 Code owner 审核、解决审查对话，并禁止直接推送到 `main`。

涉及设计取舍时，在 `docs/design/` 按主题说明现行行为，链接到相应实现或测试，并更新[设计索引](docs/README.md)。工作计划、试卷观察、评审草稿和交接材料放在本地的 `private/`，不提交到仓库。项目不接收真实试卷、未获授权的截图或包含个人信息的样本，提交前核对 `git diff --cached --name-only`。

### AI 辅助审核

后续可以在管理员配置 API 密钥后手动触发 AI 辅助审核。它只读取 Pull Request diff，并把结果标记为辅助意见。没有 API 密钥、服务不可用或模型超时，都不改变 `ci passed` 的结果，也不能替代维护者审核。正式接入前需要单独确定第三方服务的隐私、费用和数据保留规则。

## 构建 Windows 安装包

用户只需把 `PaperSplitter-Setup-v版本号.exe` 拷到 Windows 10/11 x64 电脑上，双击即可离线安装。

维护者可以在联网的 Windows x64 电脑上从源码构建这个安装程序。准备 Python 3.11 或以上、GTK for Windows 2022-01-04、LibreOffice Writer 26.2.4.2 x64 和 Microsoft VC++ 14.50.35719 x64 Minimum Runtime 的 `cab1.cab`。在仓库根目录运行下列命令，将示例中的路径替换为实际目录。首次构建时运行前三条准备脚本，以后依赖版本相同可直接运行 `build.ps1`。

```powershell
$deps = 'D:\PaperMaker-kit\deps'
.\packaging\windows\offline\prepare-python.ps1 -DepsDir $deps
.\packaging\windows\offline\prepare-node-inno.ps1 -DepsDir $deps
py -3.11 packaging/windows/offline/prepare-native.py --deps $deps --gtk 'D:\upstream\GTK' --libreoffice 'D:\upstream\LibreOffice' --vc-cab 'D:\upstream\vcRuntimeMinimum_amd64\cab1.cab'
.\packaging\windows\build.ps1 -DepsDir $deps -OutputDir .\packaging\windows\Output
```

在 `packaging/windows/Output/` 取得安装程序。公开发行时，在同一下载页提供安装包、SHA-256 校验值和所需的对应源码材料。[第三方声明](THIRD_PARTY_NOTICES.md)

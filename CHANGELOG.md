# 变更记录

本文件记录面向使用者和贡献者的公开变更。完整实现背景和设计取舍见 [`docs/design/`](docs/README.md)。

## 未发布

- 暂无未发布变更。

## 1.2.1

- 加固 Windows 桌面启动器：支持 `runtime.log` 超 5 MB 自动轮转、单实例复用（已运行直接开浏览器）、端口冲突友好弹窗提示、端口就绪后再打开浏览器以及数据库升级异常可见性。
- 支持通过 `~/.paper_splitter/config.yaml` 与环境变量（`PAPER_SPLITTER_HOST`、`PAPER_SPLITTER_PORT`、`PAPER_SPLITTER_AUTO_OPEN_BROWSER`、`PAPER_SPLITTER_MAX_FILE_MB`）自定义监听地址、端口与上传限制。
- 改进 Windows 安装器：补充快捷方式 `WorkingDir` 与主程序目录 VC++ 运行库兜底，并在升级/卸载前静默结束残留 `PaperSplitter.exe` 进程。
- 加固在线构建与发布工作流：切换到官方固定归档源、补充下载体积/SHA-256/签名校验、移除未引用依赖并清理离线构建遗留文档与配置。
- 修复安全防护、数据库生命周期、解析、导出、散题集、运行时恢复与前端组件等多项审计缺陷。

## 1.2.0

- 项目更名为织卷（ExamLoom）。从旧版 PaperSplitter 升级后可继续使用原有试卷与组卷。
- 支持将 Word 试卷拆成题块，选择题目组成练习并导出 DOCX 或 PDF。
- Windows 安装包内置 Python、前端、LibreOffice 和 PDF 运行库，可复制到离线电脑安装。
- 增加公开设计文档、第三方声明和 Tag 自动发布流程。

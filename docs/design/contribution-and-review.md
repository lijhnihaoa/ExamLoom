# 贡献与自动审核

PaperMaker 的 Pull Request 先经过自动检查，再由维护者审核。自动检查验证可以重复判断的事项，维护者负责确认行为、设计取舍和公开资料边界。[Pull Request 模板](../../.github/PULL_REQUEST_TEMPLATE.md) · [贡献指南](../../CONTRIBUTING.md)

## 提交者需要提供什么

一次 Pull Request 集中解决一个问题。正文需要说明变更前后的行为、触发条件和实际运行过的命令。改动界面时，要写出从哪个页面开始、使用什么自制样本和点击步骤可以重现，并注明系统、浏览器和缩放比例。改动解析规则、数据库结构、导出行为或稳定数据格式时，要链接对应设计说明和回归测试。

真实试卷、未获授权的截图、包含个人信息的样本和本地 AI 工具配置不进入公开仓库。解析问题应使用自编的最小 `.docx` 或文字化结构复现。工作计划、试卷观察、评审记录、验收记录和发布交接材料保存在本地 `private/`。

## 自动检查

每个 Pull Request 会运行以下任务。

- `policy` 检查跟踪文件中没有内部资料和本地 AI 配置，检查公开 Markdown 的相对链接，并检查 `docs/README.md` 是否收录全部设计文档，并运行发布工具测试。
- `backend` 在 Python 3.11 环境安装开发依赖并运行后端 pytest。
- `frontend` 在 Node.js 22 环境使用锁定依赖运行 Vitest 和生产构建。
- 在公开仓库或已启用 Code Security 的私库，`dependency-review` 检查 PR 引入的高危及以上依赖漏洞。启用配置见[维护基线](open-source-maintenance.md)。
- `ci passed` 汇总以上结果，是分支保护应要求的唯一必需状态检查。

相同 Pull Request 的旧运行会在新提交到达后取消。工作流权限只读仓库内容。所有检查都可以在本地执行，策略检查使用 `py -3.11 tools/check_public_repo.py`，其他命令见[贡献指南](../../CONTRIBUTING.md)。

## 维护者审核

自动检查通过后，维护者确认改动是否解决了描述的问题、现有调用方依赖的行为是否保留，以及回归测试和设计文档是否需要更新。单人维护期间，外部贡献由维护者评审并合并。维护者自己的修改也走 Pull Request，经过 `ci passed` 并解决评审对话后合并。`.github/CODEOWNERS` 标明负责评审的人。GitHub 禁止作者批准自己的 Pull Request，所以单人模式需要把必需批准数设为 0。增加第二名有写权限的维护者并为相关路径配置两名所有者后，可以要求一名 Code owner 批准。[维护规则与启用步骤](open-source-maintenance.md)

## AI 辅助审核

AI 辅助审核默认关闭。维护者可以在 Pull Request 右侧选择 **Reviewers → Copilot → Request**，按需请求一次评审。Copilot 会读取改动及相关仓库上下文。私有 PR 或含未公开资料的改动，先确认已获准将相关内容交给 GitHub Copilot 处理。授权不明时使用人工评审。[GitHub 的评审操作说明](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-code-review)

此功能由 GitHub 提供，无需设置 API 密钥。请求者需要可在 GitHub.com 使用 PR 评审的 Copilot 权益，组织策略也需允许该功能。Copilot Free 的编辑器选区评审不包含 GitHub.com PR 评审。使用时可能消耗 Copilot 额度及 GitHub Actions 分钟。维护者在仓库规则及个人偏好中保持手动请求，并将 Copilot approvals 保持关闭。组织规则也能触发自动评审，迁入组织时需核对该设置。维护者逐条核实意见并决定是否采纳。缺少权益、评审失败或跳过评审都不改变 `ci passed` 的结果。[Copilot 计划](https://docs.github.com/en/copilot/get-started/plans) · [评审的计费和运行环境](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/code-review)

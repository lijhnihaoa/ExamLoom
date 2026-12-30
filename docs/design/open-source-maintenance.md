# 开源项目维护基线

ExamLoom 面向外部贡献者公开源码、设计文档和 Windows 离线安装包。维护流程需要让贡献者知道如何报告问题，让维护者能在合并前重复验证修改，并让使用者能够追溯发布包对应的源码、依赖和构建输入。

## 维护入口

- 一般问题通过 GitHub Issues 提交，模板要求填写版本、系统、复现步骤、预期结果和实际结果。
- 功能建议使用功能请求模板，先说明使用场景和期望行为。
- 安全漏洞按安全报告指南私下提交。若私密报告入口暂不可用，可以开一个只写“请提供私密安全联系方式”的 Issue，等维护者提供渠道后再发送细节。[安全报告指南](../../SECURITY.md)
- 行为准则约束维护者和贡献者在 Issue、Pull Request、评审和其他公开协作中的交流。
- `CONTRIBUTING.md` 说明本地运行、测试、设计文档、公开资料和发布流程。

## Pull Request 检查

Pull Request 会运行公开仓库策略、后端测试、前端测试和生产构建，GitHub Actions 将结果汇总为 `ci passed`。默认分支规则要求本次改动通过该检查，并解决所有评审对话。维护者按需手动请求 GitHub Copilot 评审。[贡献与审核](contribution-and-review.md)

依赖审查比较 Pull Request 引入的依赖，并报告已知漏洞。Dependabot 每周检查 Python、npm 和 GitHub Actions 更新。CodeQL 工作流对 Python 和 JavaScript/TypeScript 代码运行扫描。维护者在目标仓库中启用依赖图，并检查 Dependabot alerts 和 Dependabot security updates 的开关。在公开仓库中可直接使用依赖审查与 CodeQL 高级设置。有 GitHub Code Security 权益的私库可设置仓库 Actions Variable `PAPERMAKER_CODE_SECURITY=true` 开启两项扫描。公开仓库会自动尝试运行。使用仓库中的 CodeQL 工作流时，请选择 CodeQL 的高级设置。

## Release 可追溯性

版本 Release 由 `vMAJOR.MINOR.PATCH` Tag 触发。Windows 构建在 GitHub Actions Windows runner 上联网拉取依赖并校验下载体积、摘要和签名，直接使用 Tag 提交的源码构建安装器。每次发布提供以下核对材料。

- Windows x64 安装器
- 安装器 SHA-256 文件
- Tag 对应的公开源码归档和源码 SHA-256 文件
- 构建清单，记录构建输入、提交与各附件摘要
- 从安装器读回的组件库存（`inventory.json`）及其 SPDX 2.3 软件物料清单（SBOM）

项目源码归档对应 Tag 提交。PyMuPDF、MuPDF、LibreOffice、GTK、CPython、原生运行库和前端依赖的版本、声明与二进制指纹由安装后导出的 `inventory.json` 与 SPDX 2.3 SBOM 记录，随 Release 一并公开。发布步骤与可选签名变量见[版本发布与 Windows 安装包](release-and-distribution.md)。

## 在 GitHub 启用保护

规则是目标仓库的 GitHub 设置，提交 JSON 文件不会自动启用。GitHub Free 的公开仓库支持分支与 Tag 规则，个人私有仓库需要 GitHub Pro 或更高权益。公开项目从已审阅的公开源码历史创建目标仓库，保留内部资料的仓库继续私有。[GitHub 规则集说明](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets)

1. 在目标仓库确认默认分支是准备接受贡献的分支，并已包含 CI 工作流。打开一个针对该分支的普通 Pull Request，在 **Checks** 确认 GitHub Actions 已实际产生并通过 `ci passed`。[CI 工作流](../../.github/workflows/test.yml)
2. 维护者进入 **Settings → Rules → Rulesets → New ruleset → Import a ruleset**，逐个导入下表的 JSON 并保存。三个模板初始均为 **Disabled**，便于核对目标、检查来源和例外名单。[GitHub 导入规则说明](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/managing-rulesets-for-a-repository#importing-a-ruleset)
3. 默认分支有成功的 `ci passed` 后，把默认分支规则设为 **Active**，并在下一个普通 Pull Request 的合并区核对更新分支、检查和解决对话的要求。首次正式发布标签前，先启用“禁止移动和删除”，再启用“仅仓库管理员可创建”，在两条规则中核对相同的 `v*` 匹配范围。

| 模板 | 启用后执行的规则 |
| --- | --- |
| [默认分支](../../.github/rulesets/default-branch.json) | 跟随仓库默认分支。合并必须经过 PR，与目标分支同步，通过来自 GitHub Actions 的 `ci passed` 并解决对话。禁止强推和删除，例外名单为空。 |
| [发布标签的创建权限](../../.github/rulesets/release-tag-creation.json) | 只有仓库管理员可以创建 `v*` 标签。导入后核对 **Bypass list** 显示 **Repository admin**。 |
| [发布标签禁止移动和删除](../../.github/rulesets/release-tag-immutability.json) | 对所有人的 `v*` 标签更新和删除生效，例外名单为空。需要纠正已发布版本时，使用新版本号。 |

两个标签规则分别控制创建和修改。因此管理员可以创建发布标签，已创建的标签也受保护。标签匹配范围 `v*` 比版本格式宽，发布工作流另行校验三段数字版本。

单人维护时，分支规则的必需批准数为 0。维护者评审外部贡献，也通过 Pull Request 提交自己的修改。增加第二名有写权限的维护者后，先为相关路径配置两名可互审的 Code owner，再启用一次必需批准和 Code owner 审核。[目录所有者](../../.github/CODEOWNERS)

公开仓库还应在 **Settings → Advanced Security → Private vulnerability reporting** 选择 **Enable**，随后从 **Security → Advisories** 核对 **Report a vulnerability** 按钮。此功能只适用于公开仓库。请在提供给报告人的链接所在仓库检查该入口。[GitHub 私密漏洞报告设置](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository)

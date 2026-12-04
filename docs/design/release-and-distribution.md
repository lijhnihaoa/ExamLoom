# 版本发布与 Windows 安装包

维护者把 `vMAJOR.MINOR.PATCH` Tag 推到 GitHub 后，Actions 在 Windows x64 构建 `ExamLoom-Setup-v版本号.exe`。用户可把这一个文件拷到 Windows 10/11 x64 电脑上离线安装。安装包自带 Python、前端、LibreOffice Writer 和 PDF 运行库。

开始菜单和 Windows 已安装应用显示「织卷 ExamLoom」。安装器沿用旧版的 `AppId=PaperSplitter` 和 `PaperSplitter.exe` 启动文件，已有快捷方式可以继续使用。升级时沿用原安装目录，试卷和组卷仍从用户目录的 `.paper_splitter` 读取。

## 初次配置和依赖更新

在仓库 **Settings → Secrets and variables → Actions → Variables** 填写下列四项。URL 可使用 HTTPS 下载地址，或同一仓库的 Release 附件 API 地址（`https://api.github.com/repos/所有者/仓库/releases/assets/附件ID`）。同仓库中已发布的构建材料预发布版可复用工作流自带的只读令牌。私库草稿附件需要写权限，宜放在专用的构建材料预发布版中。如果链接包含临时凭据，请改用受控分发地址，避免把凭据保存在仓库变量中。

| 变量 | 文件或摘要 |
| --- | --- |
| `PAPERMAKER_BUILD_KIT_URL` | 维护者准备的 Windows x64 构建依赖 ZIP |
| `PAPERMAKER_BUILD_KIT_SHA256` | 上述 ZIP 的 SHA-256，64 位十六进制 |
| `PAPERMAKER_THIRD_PARTY_SOURCES_URL` | 与安装组件相符的第三方源码、许可及声明 ZIP |
| `PAPERMAKER_THIRD_PARTY_SOURCES_SHA256` | 上述第三方 ZIP 的 SHA-256 |

在推正式 Tag 前，可将提交推到 `release-candidate/` 开头的分支，实跑同样的 CI、Windows 构建、安装并核对来源。结果在 Actions 查看，产品 Release 由版本 Tag 触发。

可以用 `Get-FileHash -Algorithm SHA256 文件名` 取得摘要。`packaging/windows/offline/create-kit.py` 加 `--deps-only` 可把准备好的依赖单独打成 kit，用作 CI 输入。GitHub 仅提取 `deps/` 和 `KIT-INFO.json`，运行 Tag 中的构建脚本。构建器逐个校验依赖文件，与 Tag 的 Python 锁文件核对，再用 npm 锁文件安装本地缓存中的包。只修改应用可以复用同一套构建输入。

安装验收从实际安装目录读出 `licenses/inventory.json`。`tools/check_release_sources.py` 对照该库存、Tag 中的 `packaging/windows/offline/source-review.json` 和 ZIP 内每项材料的 SHA-256。依赖升级时，维护者需根据新库存复核受影响的组件并更新记录，补齐对应源码或分发声明，再更新变量。现行依赖的材料范围和留待处理的条目见[第三方声明](../../THIRD_PARTY_NOTICES.md)。

## 从 Tag 到 Release

1. 用 `packaging/windows/bump-version.ps1` 同步后端包、Python 模块、前端包、npm 锁文件和 Inno Setup 的版本。在 `CHANGELOG.md` 写好该版本的中文说明，将通过 CI 的改动合并到目标分支。
2. 给该提交打 Tag 并推送。Actions 将完整的 `refs/tags/…` 解析为一个提交，所有测试和 Windows 构建使用同一提交。版本不一致时会在下载依赖前停止。
3. Windows runner 校验依赖包并构建安装器。配置了签名服务时，签名在独立作业中完成。另一台 Windows runner 静默安装最终交付的文件，确认启动的是本次安装的程序、健康接口返回正确版本，并完成卸载。
4. 对照实际安装库存验证第三方材料，生成 SPDX 2.3 SBOM。项目源码由 `git archive` 从该提交导出。构建清单记录提交、工作流运行地址、构建输入和各附件的 SHA-256。
5. 发布作业重新核对附件名称与摘要，在草稿中上传，再核对 GitHub 返回的每项附件摘要和 Tag 指向。全部通过后草稿才对用户可见。

例如发布已合并的 1.2.1，可以在目标提交执行 `git tag -a v1.2.1 -m "发布 1.2.1"` 和 `git push origin refs/tags/v1.2.1`。打开该 Tag 的 Actions 运行即可查看测试、构建和发布结果。使用 **Re-run failed jobs** 可保留前面成功作业的产物。也可以用 `gh workflow run release.yml --ref v1.2.1 -f tag=v1.2.1` 针对已有 Tag 重试。表单中的临时地址和校验值可覆盖仓库变量。重跑会保留已上传的同名文件，已发布附件摘要不同则停止，需发布修订版本。

## 签名与来源证明

公开仓库的工作流使用 GitHub Artifact Attestations 为最终安装器和构建清单签发来源证明。持有相应 Enterprise 权益的私库可设置 `PAPERMAKER_ATTEST_PRIVATE=true`。在 GitHub CLI 上运行 `gh attestation verify 安装器文件 -R lijhnihaoa/ExamLoom` 即可验证构建者，实际源码提交与依赖摘要见同版构建清单。手动运行时请从发布 Tag 发起，使证明中的工作流版本与源码版本一致。[GitHub 来源证明](https://docs.github.com/en/actions/concepts/security/artifact-attestations)

Windows 发布者签名按需配置。默认交付未签名的安装器，Release 说明会列出签名状态。启用前请准备已通过身份验证的 Azure Artifact Signing 帐户和公开信任的证书配置文件。

- 在 GitHub 创建 `windows-signing` environment，限制可部署的发布 Tag。在 Azure 为它建立 OIDC 联合凭据，主题使用 `repo:所有者/仓库:environment:windows-signing`。给该身份在所选证书配置文件上的签名角色。
- 在该 environment 的 Variables 中填写 `AZURE_CLIENT_ID`、`AZURE_TENANT_ID`、`AZURE_SUBSCRIPTION_ID`、`AZURE_SIGNING_ENDPOINT`、`AZURE_SIGNING_ACCOUNT`、`AZURE_CERTIFICATE_PROFILE`，然后在**仓库** Variables 中设置 `PAPERMAKER_WINDOWS_SIGNING=true`。
- 签名作业验证 Authenticode 状态和时间戳。启用签名后，签名失败会中止该次发布。用户可通过 Windows 文件属性中的“数字签名”查看发布者。[Azure Artifact Signing 的 OIDC 配置](https://github.com/Azure/artifact-signing-action/blob/main/docs/OIDC.md)

## Release 附件

| 附件 | 用途 |
| --- | --- |
| `ExamLoom-Setup-v版本号.exe`、同名 `.sha256` | 离线安装并校验下载 |
| `ExamLoom-版本号-source.zip`、同名 `.sha256` | 本次构建的项目源码 |
| `ExamLoom-版本号-third-party-sources.zip`、同名 `.sha256` | 按第三方组件各自条款提供的源码和声明 |
| `ExamLoom-版本号-inventory.json`、`ExamLoom-版本号-sbom.spdx.json` | 安装器内的组件记录及标准格式清单 |
| `ExamLoom-版本号-build-manifest.json` | 提交、构建输入摘要、签名状态及其他八份附件的摘要 |

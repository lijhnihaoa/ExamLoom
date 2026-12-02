<!-- 一次 PR 只解决一个问题。标题、正文和提交信息请使用简体中文。 -->

## 变更内容

<!-- 说明修改了什么，以及用户最终看到的行为。 -->

## 为什么

<!-- 说明问题、触发条件和关联 Issue。没有 Issue 时写出背景。 -->

## 如何验证

<!-- 写出实际运行过的命令和结果。不要只写“已测试”。 -->

- [ ] `py -3.11 tools/check_public_repo.py`
- [ ] `py -3.11 -m pytest -q tools/tests`（仓库策略和发布工具）
- [ ] `py -3.11 -m pytest -q`（在 `backend/` 目录）
- [ ] `npm test -- --run`（在 `frontend/` 目录）
- [ ] `npm run build`（在 `frontend/` 目录）
- [ ] 其他检查：

## 界面证据

<!-- 如果修改了界面，请写出从哪个页面、点击什么、使用什么样本可以复现。 -->

- 页面和状态：
- 复现路径：
- 系统、浏览器和缩放比例：
- 对应测试：

## 设计文档

- [ ] 这次改动不改变设计取舍。
- [ ] 已更新 `docs/design/` 和 `docs/README.md`。
- [ ] 已在正文中链接相关设计文档。

## 公开资料检查

- [ ] 没有提交 `private/`、`.claude/`、`.claude.json`、`.codex/`、`.superpowers/`、`AGENTS.md`、`CLAUDE.md` 或 `CLAUDE.local.md`。
- [ ] 没有提交真实试卷、未获授权的截图或包含个人信息的样本。
- [ ] 提交前已检查 `git diff --cached --name-only`。

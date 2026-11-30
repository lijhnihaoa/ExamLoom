# 解析快照的比较规则

一道题从原卷中漏掉时，程序仍可能成功导出 PDF。为捕捉这种变化，快照记录每次解析出的题号顺序、答案组覆盖的题号、题块数量，以及含图片、表格或公式的题数。例如，答案组原来覆盖第 1 至 4 题，后来只覆盖到第 3 题，即使题目总数相同也会报告差异。[计算与比较实现](../../backend/paper_splitter/services/snapshot_compute.py)

每份基线的元数据记录原文件名和源文件字节的 SHA-256。测试先核对哈希，再比较解析后的结构。原卷有改动时会提示并跳过比较，防止把新版试卷与旧版结果相比。源文件相同而结构变化时，测试列出差异并失败。仅生成日期变化不影响结果。快照不保存完整题干、答案文字或导出页面，因此验证公式显示和排版时仍需相应的导出测试。[回归入口](../../backend/tests/test_paper_snapshots.py) · [比对用例](../../backend/tests/test_snapshot_compute.py)

公开测试使用可随源码分发的自制样本。贡献者可以另用获授权的原卷做本地回归，原卷放入 `test_paper/`，基线存于 `backend/tests/snapshots/`。两处均由 Git 忽略。要确认一次规则修改属于预期改进，可以先运行 `python tools/update_snapshots.py 文件名片段 --force --dry-run` 查看摘要，再重建相应基线。[生成工具](../../tools/update_snapshots.py)

# 本地存储与组卷引用

后端把数据放在用户主目录下的 `.paper_splitter/`，可用环境变量 `PAPER_SPLITTER_HOME` 指定其他目录。根目录下的 `paper_splitter.db` 是 SQLite 数据库。上传的 Word 原件保存在 `papers/<原卷 ID>/original.docx`，解析产生的图片和公式预览也随卷保存。备份时应先停止服务，再复制整个数据目录，才能同时保留数据库记录和导出所需的文件。[目录规则](../../backend/paper_splitter/services/paths.py) · [上传实现](../../backend/paper_splitter/routers/papers.py)

一份原卷对应一条 `papers` 记录。解析出的题目和答案各自成为 `blocks` 记录，保存所属原卷、顺序、正文、配对关系和媒体路径。组卷的名称与版式存在 `projects` 表中。向画布加入一题时，`project_blocks` 记录题块 ID、所在组卷、题目或答案栏位以及排序。同一题可以出现在多份组卷里，每次放入画布都有自己的排列位置。[题块模型](../../backend/paper_splitter/models/block.py) · [画布引用模型](../../backend/paper_splitter/models/project_block.py)

归档原卷或组卷只修改归档标记和更新时间。默认列表隐藏已归档项，恢复后重新显示。题块、文件和画布引用在归档期间都保留，原有组卷仍可导出。永久删除则随对象而异。

| 操作 | 对题块和组卷的影响 |
| --- | --- |
| 从画布移除一项，或删除整份组卷 | 只删除相应的画布引用。原卷中的题和其他组卷仍可使用。 |
| 删除原卷 | 删除原卷目录。SQLite 级联删除该卷题块及其在各组卷中的引用，组卷本身保留。界面批量删除前会按卷查询有多少份组卷引用它，同一组卷只计一次。用户确认后可继续删除，后端删除接口不要求引用数为零。 |

[原卷归档与引用计数测试](../../backend/tests/test_paper_archive.py) · [组卷归档测试](../../backend/tests/test_project_archive.py) · [级联删除测试](../../backend/tests/test_project_models.py)

散题集是固定 ID 为 `scratchpad` 的虚拟原卷，始终列为活跃，不能整卷归档或删除。粘贴内容先生成预览，确认时，选中的题块才写入数据库，保留的图片移入 `papers/scratchpad/blocks/<题块 ID>/`。只有散题可以逐块删除。删除一条散题也会清理该块目录，以及所有画布对它的引用。[粘贴接口](../../backend/paper_splitter/routers/paste.py) · [题块删除接口](../../backend/paper_splitter/routers/blocks.py)

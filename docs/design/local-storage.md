# 本地存储与组卷引用

后端把数据放在用户主目录下的 `.paper_splitter/`，可用环境变量 `PAPER_SPLITTER_HOME` 指定其他目录。根目录下的 `paper_splitter.db` 是 SQLite 数据库。上传的 Word 原件保存在 `papers/<原卷 ID>/original.docx`，解析产生的图片和公式预览也随卷保存。[目录规则](../../backend/paper_splitter/services/paths.py) · [上传实现](../../backend/paper_splitter/routers/papers.py) · [备份范围](local-first.md)

一份原卷对应一条 `papers` 记录。解析出的题目和答案各自成为 `blocks` 记录，保存所属原卷、顺序、正文、配对关系和媒体路径。组卷的名称与版式存在 `projects` 表中。向画布加入一题时，`project_blocks` 记录题块 ID、所在组卷、题目或答案栏位以及排序。同一题可以出现在多份组卷里，每次放入画布都有自己的排列位置。[题块模型](../../backend/paper_splitter/models/block.py) · [画布引用模型](../../backend/paper_splitter/models/project_block.py)

手动答案按原卷和原题号保存在独立的 `paper_manual_answers` 表。画布和导出器读取答案时，手动填写的内容可以补充缺项或覆盖解析出的同号答案，无需改写原始答案块。[手动答案模型](../../backend/paper_splitter/models/paper_manual_answer.py) · [合并规则测试](../../backend/tests/test_paper_manual_answers.py)

散题集使用固定 ID 为 `scratchpad` 的虚拟原卷。粘贴确认后，题块归入这份原卷，选中的图片移入 `papers/scratchpad/blocks/<题块 ID>/`。画布引用散题的方式与引用普通题块相同。删除原卷或散题时，SQLite 会清理画布上指向相应题块的引用。[散题输入](input-model.md) · [归档、删除和引用计数](archive-lifecycle.md)

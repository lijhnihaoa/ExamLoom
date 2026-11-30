# Word 试卷如何拆成题块

PaperMaker 1.2.0 的试卷上传入口只接受 `.docx`。上传 PDF 时，界面会提示先用 Word 打开并另存为 `.docx`。代码中另有文本 PDF 和扫描 PDF 解析器，属于内部解析能力。上传一份新的 Word 文档后，后台开始拆题，用户可以继续操作。[上传接口](../../backend/paper_splitter/routers/papers.py) · [上传格式测试](../../backend/tests/test_papers_upload.py)

重新上传时，系统按文件内容的 SHA-256 查重。仅改了文件名，仍会沿用原有试卷编号和题块，把这份试卷排到所在列表顶部。正在解析的同一文件也会沿用原任务。如果上次解析失败，再次上传会创建新任务。如果文件内容发生变化，则保留两份独立记录。[去重测试](../../backend/tests/test_upload_dedup.py)

## 题目和答案如何对应

解析器按文档顺序读取段落和表格。主题号标出一道题的开始，后续正文接在该题下。「一、选择题」等分节标题单独保留。题目区已有至少三个块（含分节标题）时，独占一段的「参考答案」等标记会开启答案区。同样一张写有「题号」「答案」的表格，放在题干里作为题目内容，放在答案区则可按题号提取答案。[Word 解析器](../../backend/paper_splitter/parsers/word.py) · [答案表测试](../../backend/tests/test_parser_answer_items.py)

一题一段的解析按原题号与题目配对，适用于解答题，也适用于有独立解析的选择、填空题。若一组答案覆盖多题，系统按题号记录各项，并保留整组答案。缺少同号答案时，题目仍可单独使用。[配对测试](../../backend/tests/test_pipeline_pairing.py)

## 题块与公式何时可用

题块和配对关系先保存。首批题干具备显示条件时，界面就能加载，后台继续生成其余预览。公式有 MathML 时直接显示，否则尝试显示预览图。只想收录几道散题时，可以先预览粘贴内容，再确认入库。[首批题块与媒体失败的判定](parse-lifecycle.md) · [公式显示组件](../../frontend/src/components/FormulaImg.vue) · [散题输入模型](input-model.md)

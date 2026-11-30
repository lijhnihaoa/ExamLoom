# 公式的预览与还原

同一个公式有两种用途。浏览器需要立即把它显示在题干或答案中，导出的 Word 则需要尽量保留可编辑的原对象。拆题时，正文里的占位符记录公式的位置；题块的公式列表保存对象类型、原始 XML、所需媒体及可用的预览信息。组卷换序时，公式仍随所属题块移动。[Word 解析实现](../../backend/paper_splitter/parsers/word.py)

Word 原生公式使用 OMML。解析器保留原始节点，并尝试生成浏览器可显示的 MathML。旧版 MathType 公式可以作为 OLE 对象嵌入文档。解析器可从其 MTEF 内容提取文字或生成 MathML，也可保留伴随的预览图。界面优先显示已有的 MathML，再使用图片预览。这样，一道题的图片预览还在生成时，已取得的公式内容仍可阅读。[公式显示组件](../../frontend/src/components/FormulaImg.vue)

导出 DOCX 时，程序将原生公式写回段落；遇到 OLE，则把原对象和媒体加入新文档，按新文件的关系 ID 重新连接。直接沿用原卷的 ID 可能让公式指向错误的文件。为生成高保真 PDF，程序会优先把可转换的 OLE 公式写为原生 OMML 后交给 LibreOffice 排版；转换不可用时，仍可使用原对象。只以图片保存的内容按图片处理。[DOCX 导出实现](../../backend/paper_splitter/exporters/docx.py) · [验证两种导出路径的测试](../../backend/tests/test_export_omml_hifi.py)

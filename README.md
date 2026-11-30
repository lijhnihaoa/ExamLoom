# PaperMaker · 试卷拆题与组卷

把已有的数学试卷拆成题块，选几道题重新排成一份练习，再导出 PDF。PaperMaker 在本机运行，用浏览器操作。项目名是 **PaperMaker**；Windows 安装包和开始菜单沿用 **PaperSplitter** 这个名字。

![用自制数学样卷选题、组卷的实际界面](examples/workbench.png)

## Windows 用户：做出第一份练习

1. 在 Windows 10/11 x64 上双击 `PaperSplitter-Setup-v版本号.exe`。安装包可以用 U 盘拷到离线电脑，自带 Python、界面、LibreOffice 和 PDF 运行库。安装后从开始菜单打开 **PaperSplitter**，使用电脑现有的浏览器访问 <http://127.0.0.1:4100>。已发布版本的安装包可在 [Releases](../../releases) 查找。
2. 点击顶栏 **上传试卷 → 选择文件 → 开始上传**，选择自己的 Word 试卷或安装目录里的 `examples\sample.docx`。仓库中也提供[同一份自制样卷](backend/tests/fixtures/papers/sample.docx?raw=1)。
3. 在 **选择组卷 → 新建组卷** 中输入名称，回车后选中这份组卷。双击想保留的题块，或把它们拖到右侧组卷区；在组卷区拖动题目调整顺序。
4. 点击 **导出**，选择 **PDF**。这里有一份从同一样卷生成的[示例 PDF](examples/sample-output.pdf)，可以先看看成品。

## 哪种试卷适合导入？

| 手头的文件 | 导入后的效果 |
| --- | --- |
| Word `.docx` | 建议优先用这个格式。可按题识别正文、题图、表格和公式，再选择需要的题块。 |
| 有文字层的 `.pdf` | 当前上传窗口不接受 PDF。可先用 Word 打开并另存为 `.docx`，核对公式和排版后再上传。 |
| 扫描版 `.pdf` 或图片 | 不能直接拆题，应用不提供 OCR。请使用原始 Word 文件，或先在其他工具中识别文字并校对。 |

默认数据目录是用户目录下的 `.paper_splitter`。查看具体操作可打开应用顶栏的 **使用说明**。反馈拆题问题时，请用自己编写的最小示例，并说明使用的文件格式和应用版本，不必上传整套原卷。

## 开发与许可

- [贡献指南](CONTRIBUTING.md)：从源码启动、运行测试、报告问题或提交修改。
- 在无网络的 Windows x64 电脑上重新编译，请解压 `PaperMaker-版本号-windows-x64-build-kit.zip` 并运行根目录的 `build.cmd`。生成的安装包在 `Output\`。
- [设计文档](docs/README.md) · [构建 Windows 安装包](CONTRIBUTING.md#构建-windows-安装包) · [版本发布记录](../../releases)。
- 本项目自有代码采用 [GNU AGPL v3](LICENSE)（`AGPL-3.0-only`）；随附的第三方代码、字体与运行库见[第三方声明](THIRD_PARTY_NOTICES.md)。

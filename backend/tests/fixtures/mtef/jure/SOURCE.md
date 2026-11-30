# jure fixture 来源说明

这些文件来自 [jure/mathtype](https://github.com/jure/mathtype) 仓库
commit `80413caa`，路径 `spec/fixtures/`，采用 **MIT 许可证**。

- `*.bin` — MathType 5 MTEF 二进制方程式，来自 `spec/fixtures/input/mathtype5/`
- `*.xml` — 对应的预期 MathML 输出，来自 `spec/fixtures/expected/mathtype5/`

注意：jure 源目录中还有 3 个 `.eps` 文件（`eps-equation1/2/3.eps`），
这些与 OLE/MTEF 解析无关，**未拷入**本目录；但对应的 `.xml` 已拷入，
供将来参考。

项目内 LICENSE 全文见 `backend/paper_splitter/services/mtef_to_mathml/LICENSE_jure.md`。

# Third-Party License Notice — jure/mathtype & jure/mathtype_to_mathml

本目录的 Python 模块及 `xsl/` 下的资源派生自 Jure Triglav 的 MIT 开源项目。

## 来源仓库与 commit 锁定

| 仓库 | commit | 用途 |
|---|---|---|
| [jure/mathtype](https://github.com/jure/mathtype) | `80413caa2b57d957a3c4ec20c2a681606a937c92` (2020-10-26) | Ruby 写的 MTEF v5 二进制 parser；本目录 `parser.py` / `records.py` 是机械翻译 |
| [jure/mathtype_to_mathml](https://github.com/jure/mathtype_to_mathml) | `db2030b16be7e429340b1b53eb615471441ed3d4` (2015-10-14) | 提供 `xsl/transform.xsl` + `xsl/*.xsl` 共 17 个文件，直接拷贝 |

## 派生说明

- `xsl/*.xsl`：原样拷贝自 `jure/mathtype_to_mathml/lib/transform.xsl` 和 `lib/xsl/*.xsl`，未修改。
- Python `parser.py` / `records.py`：从 `jure/mathtype/lib/mathtype.rb` + `lib/records5/*.rb` 移植，每个文件头部标注 `# Ported from jure/mathtype <path> @<commit>`。
- 仅移植 MTEF v5（records5/）；v3 不在范围。
- File parser（OLE 容器）未移植，Python 端用 `olefile` 替代。

## jure/mathtype LICENSE 全文

```
Copyright (c) 2015 Jure Triglav

MIT License

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
"Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE
LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## jure/mathtype_to_mathml LICENSE 全文

```
Copyright (c) 2015 Jure Triglav

MIT License

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
"Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE
LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

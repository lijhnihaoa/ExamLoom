# MTEF 测试样本

四个解析回归用例的输入由[本项目的生成器](../synthetic_mtef.py)在 pytest 临时目录创建。它按[公开的 MTEF v5 记录格式](https://rtf2latex2e.sourceforge.net/MTEF5.html)写入自编表达式，再封装为只有 `Equation Native` 流的 OLE 文件。不需要原卷、MathType 或 Office。

| 表达式或记录 | 验证点 |
| --- | --- |
| √7 / 3 | 分式的分子保留平方根。 |
| q′ | 单撇号与底字符组成同一个上标。 |
| RGB 定义后紧跟 k | 三个 16 位颜色分量不会使下一个字符错位。 |
| 左大括号内两行：u < 5、u > 2 | 未知水平对齐值 0 不会丢失矩阵内容，两行各保留一个单元格。 |

另有独立的第三方回归语料，其来源见 [jure/SOURCE.md](jure/SOURCE.md)。

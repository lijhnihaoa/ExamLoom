# Ported from jure/mathtype lib/mathtype.rb @80413caa
"""mtef_to_mathml：将 MathType OLE .bin 文件（MTEF v5 格式）转换为 MathML 字符串。

公开接口：
    convert_to_mathml(ole_bin_path) -> str | None

设计原则（来自项目规范 §5.0）：
- 正确性优先于覆盖率
- 任何解析失败、未知 record、越界等 → return None（让上层走 PNG 兜底）
- 绝不向上抛异常
"""
from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def convert_to_mathml(ole_bin_path: str | Path) -> str | None:
    """将 MathType OLE .bin 文件转换为 MathML 字符串。

    整个流水线：OLE 解析 → MTEF v5 二进制解析 → AST dict 树 → lxml XML → XSLT → MathML。

    Args:
        ole_bin_path: OLE Compound Document .bin 文件路径（含 'Equation Native' 流）。

    Returns:
        MathML 字符串（包含 ``<math>`` 标签），或 ``None``（转换失败时）。
    """
    # 延迟导入，避免模块加载时产生副作用
    from paper_splitter.services.mtef_to_mathml.parser import (
        parse_mtef,
        _MtefUnsupported,
    )
    from paper_splitter.services.mtef_to_mathml.ast_to_xml import ast_to_xml
    from paper_splitter.services.mtef_to_mathml.mover import Mover
    from paper_splitter.services.mtef_to_mathml.xslt import transform

    try:
        import olefile
    except ImportError:
        logger.warning("mtef_to_mathml: olefile not installed, cannot convert %s", ole_bin_path)
        return None

    try:
        path = Path(ole_bin_path)

        # 1. 读取 OLE Equation Native 流
        ole = olefile.OleFileIO(str(path))
        try:
            data = ole.openstream(["Equation Native"]).read()
        finally:
            ole.close()

        # 前 28 字节是 Equation Native header（OLE 自身的），body 是真正的 MTEF 数据流
        body = data[28:]

        # 2. 解析 MTEF v5 → AST dict
        ast = parse_mtef(body)

        # 3. AST dict → lxml Element
        xml_elem = ast_to_xml(ast)

        # 4. Mover：把 SUP/SUB/SUBSUP base 从模板前 sibling 挪进 tmpl
        # （MathType 与 MathML 的 base 表达差异，参考 jure mover.rb）
        Mover(xml_elem).move()

        # 5. XSLT → MathML 字符串
        mathml = transform(xml_elem)

        # 6. 验证结果非空
        if not mathml or "<math" not in mathml:
            return None

        # 7. 我们的场景是 docx inline 嵌入(公式跟中文同一行),
        # 统一去掉 display="block",避免浏览器原生 MathML 独占一行
        # 把公式从行内文本流推出去。MTEF 内部 equation_options 的
        # block/inline 标记反映的是 MathType 编辑器里的"独立公式"vs"inline"
        # 设定,跟 docx 容器实际嵌入方式无关。
        mathml = mathml.replace(' display="block"', '')

        return mathml

    except _MtefUnsupported:
        # 内部 sentinel：白名单外 record / 字段越界 / 已知不支持
        return None
    except Exception as e:
        # 兜底：任何意外异常吞掉，记 warning（含路径），return None
        logger.warning(
            "mtef_to_mathml failed for %s: %s",
            ole_bin_path,
            e,
            exc_info=True,
        )
        return None

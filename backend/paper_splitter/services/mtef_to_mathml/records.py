# Ported from jure/mathtype lib/records5/mtef.rb @80413caa
"""MTEF v5 record 常量与辅助定义（白名单、record name 映射等）。

此文件暴露给外部的主要内容：
- ``RECORD_NAMES``：record_type int → 名称字符串映射
- ``_MtefUnsupported``：内部 sentinel 异常（需要时由其他模块导入）
"""
from __future__ import annotations

# 从 parser 模块重新导出，保持统一接口
from paper_splitter.services.mtef_to_mathml.parser import (
    _MtefUnsupported,
    RECORD_NAMES,
    TMPL_SELECTORS,
    HALIGN,
    VALIGN,
)

__all__ = [
    "_MtefUnsupported",
    "RECORD_NAMES",
    "TMPL_SELECTORS",
    "HALIGN",
    "VALIGN",
]

<?xml version="1.0" encoding="UTF-8"?>
<!--
// =====================================================
// Matrices
// =====================================================

// matrix translation (left, center, right)
matrix/l    = "<(ns)mtable columnalign='left'>$+$n#$-$n</(ns)mtable>";
matrix      = "<(ns)mtable>$+$n#$-$n</(ns)mtable>";
matrix/r    = "<(ns)mtable columnalign='right'>$+$n#$-$n</(ns)mtable>";

// matrix line translation (left, center, right)
matrow/l   = "<(ns)mtr columnalign='left'>$+$n#$-$n</(ns)mtr>$n";
matrow     = "<(ns)mtr>$+$n#$-$n</(ns)mtr>$n";
matrow/r   = "<(ns)mtr columnalign='right'>$+$n#$-$n</(ns)mtr>$n";

// matrix element translation (except for last element) (left, center, right)
matelem/l   = "<(ns)mtd columnalign='left'>$+$n#$-$n</(ns)mtd>$n";
matelem     = "<(ns)mtd>$+$n#$-$n</(ns)mtd>$n";
matelem/r   = "<(ns)mtd columnalign='right'>$+$n#$-$n</(ns)mtd>$n";

// matrix element translation (last element only) (left, center, right)
matelem/last/l   = "<(ns)mtd columnalign='left'>$+$n#$-$n</(ns)mtd>";
matelem/last     = "<(ns)mtd>$+$n#$-$n</(ns)mtd>";
matelem/last/r   = "<(ns)mtd columnalign='right'>$+$n#$-$n</(ns)mtd>";
 -->


<xsl:stylesheet xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:xs="http://www.w3.org/2001/XMLSchema"
    exclude-result-prefixes="xs"
    version="1.0">

    <!-- 单一 matrix 模板:总能匹配(不依赖 h_just 是否被解码成 left/center/right),
         按 cols 做行主序分组。早先按 h_just 谓词分三模板时,h_just 为未解码数字码
         (如方程组的 0)会全不匹配 → 内容被默认模板丢空;且旧分组用 rows 当步长,
         对 N×1 方程组/不等式组会错切。columnalign 仅在 h_just 已知时附加。 -->
    <xsl:template match="matrix">
        <mtable>
            <xsl:if test="h_just='left'">
                <xsl:attribute name="columnalign">left</xsl:attribute>
            </xsl:if>
            <xsl:if test="h_just='right'">
                <xsl:attribute name="columnalign">right</xsl:attribute>
            </xsl:if>
            <xsl:variable name="cols" select="number(cols)"/>
            <!-- 每行的首个单元格:行主序下第 1, cols+1, 2*cols+1 … 个 slot/pile -->
            <xsl:apply-templates select="(slot | pile)[(position() - 1) mod $cols = 0]" mode="matrow"/>
        </mtable>
    </xsl:template>

    <xsl:template match="slot | pile" mode="matrow">
        <xsl:variable name="cols" select="number(parent::*/cols)"/>
        <mtr>
            <xsl:apply-templates select="." mode="matcell"/>
            <xsl:apply-templates select="(following-sibling::slot | following-sibling::pile)[position() &lt; $cols]" mode="matcell"/>
        </mtr>
    </xsl:template>

    <xsl:template match="pile" mode="matcell">
        <mtd><xsl:apply-templates select="."/></mtd>
    </xsl:template>

    <xsl:template match="slot" mode="matcell">
        <mtd><xsl:apply-templates/></mtd>
    </xsl:template>
</xsl:stylesheet>

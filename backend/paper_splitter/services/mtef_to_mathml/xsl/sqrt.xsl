<?xml version="1.0" encoding="UTF-8"?>
<!-- Ported from jure/mathtype 上游缺口补丁（jure XSL @db2030b1 不覆盖 tmROOT） -->
<xsl:stylesheet xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:xs="http://www.w3.org/2001/XMLSchema"
    exclude-result-prefixes="xs"
    version="1.0">

    <!-- 平方根 (variation tvROOT_SQ): slot[1] = radicand
         priority=1 确保比通用 tmROOT 模板优先匹配 -->
    <xsl:template match="tmpl[selector='tmROOT' and variation='tvROOT_SQ']" priority="1">
        <msqrt>
            <xsl:apply-templates select="slot[1] | pile[1]"/>
        </msqrt>
    </xsl:template>

    <!-- n 次方根 (variation tvROOT_NTH 或无 variation):
         MathML mroot 子元素顺序: base(radicand) 在前, index(degree) 在后 -->
    <xsl:template match="tmpl[selector='tmROOT']" priority="0">
        <mroot>
            <xsl:apply-templates select="slot[1] | pile[1]"/>
            <xsl:apply-templates select="slot[2] | pile[2]"/>
        </mroot>
    </xsl:template>

</xsl:stylesheet>

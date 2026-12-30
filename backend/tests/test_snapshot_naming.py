from paper_splitter.services.snapshot_naming import (
    normalize_paper_name,
    paper_short_label,
    paper_source_parts,
)


def test_dongcheng_2025():
    assert normalize_paper_name("2025北京东城初三二模数学（教师版）.docx") == \
        "2025-东城-初三-二模-数学"


def test_miyun_2026():
    assert normalize_paper_name("2026北京密云高三一模数学（教师版）.docx") == \
        "2026-密云-高三-一模-数学"


def test_yanqing_answer_variant():
    """有些试卷直接叫'答案'而不是'教师版'。"""
    assert normalize_paper_name("2026北京延庆高三一模数学答案.docx") == \
        "2026-延庆-高三-一模-数学"


def test_chaoyang_2025():
    assert normalize_paper_name("2025北京朝阳初三二模数学（教师版）.docx") == \
        "2025-朝阳-初三-二模-数学"


def test_strips_path_and_extension():
    assert normalize_paper_name("/some/path/2025北京海淀初三二模数学（教师版）.docx") == \
        "2025-海淀-初三-二模-数学"
    assert normalize_paper_name("2026北京平谷高三一模数学（教师版）") == \
        "2026-平谷-高三-一模-数学"


def test_unknown_format_falls_back_to_stem():
    """识别不出来时, 回退用文件 stem 替换非法字符。"""
    assert normalize_paper_name("奇怪文件名.docx").endswith("奇怪文件名")


def test_round_disambiguates_same_year_region_grade_subject():
    """同年同区同学段同科目不同轮次必须出不同 key,
    否则东城高三一/二模会归一化到同名 .json 互相覆盖。"""
    a = normalize_paper_name("2026北京东城高三一模数学（教师版）.docx")
    b = normalize_paper_name("2026北京东城高三二模数学（教师版）.docx")
    assert a == "2026-东城-高三-一模-数学"
    assert b == "2026-东城-高三-二模-数学"
    assert a != b


def test_no_round_in_filename_falls_back_to_stem():
    """文件名没有 X 模 维度时, 不应该把 round 占位填进 key (避免出'2026-东城-高三-None-数学')。
    主四字段齐全但缺 round, 应仍能产出无 round 的 key 作为兼容回退。"""
    # 没有"一模/二模"等的"普通卷"文件名 (假设场景: 教师自命题)
    result = normalize_paper_name("2026北京东城高三数学（教师版）.docx")
    # 不应包含 None / 空段
    assert "None" not in result
    assert "--" not in result


# ─────────────────────────  paper_short_label  ──────────────────────────

def test_label_chaoyang_2026_first_round():
    assert paper_short_label("2026北京朝阳初三一模数学.docx") == "2026朝阳一模"


def test_label_dongcheng_with_teacher_suffix():
    assert paper_short_label("2025北京东城初三二模数学（教师版）.docx") == "2025东城二模"


def test_label_yanqing_answer_variant():
    assert paper_short_label("2026北京延庆高三一模数学答案.docx") == "2026延庆一模"


def test_label_partial_year_only():
    """缺地区/轮次时仍输出已识别字段,不整体回退"""
    assert paper_short_label("2026杂题集.docx") == "2026"


def test_label_unknown_falls_back_to_stem():
    assert paper_short_label("omml_sample.docx") == "omml_sample"


# ─────────────────────────  paper_source_parts  ─────────────────────────

def test_source_parts_five_segments_with_grade():
    """五段带学段: [年份, 地区, 学段, 轮次] (题号由前端另拼)。"""
    assert paper_source_parts("2025北京朝阳初三二模数学（教师版）.docx") == \
        ["2025", "朝阳", "初三", "二模"]


def test_source_parts_gaosan():
    assert paper_source_parts("2026北京密云高三一模数学（教师版）.docx") == \
        ["2026", "密云", "高三", "一模"]


def test_source_parts_answer_variant():
    assert paper_source_parts("2026北京延庆高三一模数学答案.docx") == \
        ["2026", "延庆", "高三", "一模"]


def test_source_parts_partial_year_only():
    """缺地区/学段/轮次时只返回已识别段,不占位。"""
    assert paper_source_parts("2026杂题集.docx") == ["2026"]


def test_source_parts_unknown_falls_back_to_stem():
    """完全识别不到时回退单元素 [stem]。"""
    assert paper_source_parts("omml_sample.docx") == ["omml_sample"]


def test_source_parts_gaokao_zhenti():
    """高考真题卷:无地区/学段/轮次,识别考试类型 → [年份, 考试类型]。"""
    assert paper_source_parts("2025北京高考真题数学（教师版）.docx") == \
        ["2025", "高考真题"]


def test_source_parts_zhongkao():
    assert paper_source_parts("2024北京中考真题数学.docx") == ["2024", "中考真题"]


def test_label_gaokao_zhenti_included():
    """导出短标签也带上考试类型(带括号在导出模板里加)。"""
    assert paper_short_label("2025北京高考真题数学（教师版）.docx") == "2025高考真题"


def test_non_beijing_regions_supported():
    """常见全国省市名称应能正确提取地区，且不影响原有北京 16 区与高考/中考真题行为。"""
    assert paper_source_parts("2025上海高三一模数学.docx") == ["2025", "上海", "高三", "一模"]
    assert paper_short_label("2025深圳高三二模数学.docx") == "2025深圳二模"
    assert normalize_paper_name("2025浙江高三期末数学（教师版）.docx") == "2025-浙江-高三-期末-数学"
    assert paper_source_parts("2024成都中考真题数学.docx") == ["2024", "成都", "中考真题"]
    assert paper_source_parts("2025武汉初三期中物理.docx") == ["2025", "武汉", "初三", "期中"]
    assert paper_source_parts("2025天津高三一模化学.docx") == ["2025", "天津", "高三", "一模"]
    assert paper_source_parts("2025广东高三一模数学.docx") == ["2025", "广东", "高三", "一模"]

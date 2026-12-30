"""docx 文件名 → snapshot 文件名归一化。

去掉中文噪声词,保留 年份-地区-学段-科目 的核心结构。
"""
import re
from pathlib import Path

# 噪声词:出现就删。注意:轮次("一模/二模"等)不进 _NOISE,
# 在 normalize 时把考试轮次计入 key，以区分同学科的不同试卷。
_NOISE = ['北京', '教师版', '学生版', '答案', '试题', '试卷']

# 年份 (4 位数字, 2000-2099)
_YEAR = re.compile(r'(20\d{2})')

# 地区 (北京 16 区 + 常见全国省市；注意不含"北京"以免影响北京高考/中考真题标签)
_REGION = re.compile(
    r'(东城|西城|朝阳|海淀|丰台|石景山|通州|顺义|大兴|昌平'
    r'|怀柔|平谷|密云|延庆|门头沟|房山'
    r'|上海|天津|重庆|广东|江苏|浙江|山东|四川|湖北|湖南'
    r'|河南|河北|福建|安徽|陕西|辽宁|吉林|黑龙江|山西|江西'
    r'|广西|云南|贵州|甘肃|青海|海南|宁夏|新疆|西藏|内蒙古'
    r'|深圳|广州|南京|杭州|武汉|成都|西安|苏州|郑州|长沙'
    r'|青岛|济南|厦门|宁波|无锡|合肥|福州|沈阳|大连|哈尔滨'
    r'|长春|昆明|南昌|南宁|贵阳|太原|石家庄|兰州)'
)

# 学段
_GRADE = re.compile(r'(初一|初二|初三|高一|高二|高三)')

# 科目
_SUBJECT = re.compile(r'(数学|语文|英语|物理|化学|生物|历史|地理|政治)')

# 考试轮次 (用于 paper_short_label,而非归一化文件名)
_ROUND = re.compile(r'(一模|二模|三模|期中|期末|月考)')

# 考试类型 (高考/中考真题卷,无区/学段/轮次维度)。长词优先,避免"高考真题"只截到"高考"。
_EXAM = re.compile(r'(高考真题|中考真题|高考|中考)')


def normalize_paper_name(filename: str) -> str:
    """把 '2025北京东城初三二模数学（教师版）.docx' 转成 '2025-东城-初三-二模-数学'。

    轮次维度("一模/二模"等)进入 key, 让同年同区同学段同科目不同轮次的卷子
    出不同 .json。文件名没轮次时回退到无轮次的旧格式。

    识别不出来时返回 stem (去 .docx) 替换括号等非法字符为 -。
    """
    stem = Path(filename).stem
    # 去括号内容
    cleaned = re.sub(r'[（(].*?[）)]', '', stem)
    # 去噪声词
    for noise in _NOISE:
        cleaned = cleaned.replace(noise, '')

    year_m = _YEAR.search(cleaned)
    region_m = _REGION.search(cleaned)
    grade_m = _GRADE.search(cleaned)
    round_m = _ROUND.search(cleaned)
    subject_m = _SUBJECT.search(cleaned)

    if year_m and region_m and grade_m and subject_m:
        parts = [year_m.group(1), region_m.group(1), grade_m.group(1)]
        if round_m:
            parts.append(round_m.group(1))
        parts.append(subject_m.group(1))
        return "-".join(parts)

    # fallback: 用 stem, 替换非法字符
    safe = re.sub(r'[（）()/\\\s]+', '-', stem).strip('-')
    return safe


def paper_short_label(filename: str) -> str:
    """'2025北京朝阳初三二模数学（教师版）.docx' → '2025朝阳二模'。

    用于组卷区"原题来源"小标签。识别不出来时回退到 stem (无后缀)。
    """
    stem = Path(filename).stem
    cleaned = re.sub(r'[（(].*?[）)]', '', stem)
    year_m = _YEAR.search(cleaned)
    region_m = _REGION.search(cleaned)
    round_m = _ROUND.search(cleaned)
    exam_m = _EXAM.search(cleaned)
    parts: list[str] = []
    if year_m:
        parts.append(year_m.group(1))
    if region_m:
        parts.append(region_m.group(1))
    if round_m:
        parts.append(round_m.group(1))
    if exam_m:
        parts.append(exam_m.group(1))
    if parts:
        return ''.join(parts)
    return stem


def paper_source_parts(filename: str) -> list[str]:
    """'2025北京朝阳初三二模数学（教师版）.docx' → ['2025','朝阳','初三','二模']。

    用于组卷区来源标签的逗号分段(五段带学段,题号由前端另拼)。
    返回 [年份, 地区, 学段, 轮次] 中已识别的段(缺段跳过,不占位);
    一段都识别不到时回退 [stem]。
    """
    stem = Path(filename).stem
    cleaned = re.sub(r'[（(].*?[）)]', '', stem)
    parts: list[str] = []
    for pat in (_YEAR, _REGION, _GRADE, _ROUND, _EXAM):
        m = pat.search(cleaned)
        if m:
            parts.append(m.group(1))
    return parts if parts else [stem]

def compute_effective_mode(project_mode: str, hide_answers: bool | None) -> str:
    """根据 project.answer_display_mode 和导出时临时开关 hide_answers,
    计算实际生效模式。"""
    if hide_answers is True:
        return "hidden"
    if hide_answers is False and project_mode == "hidden":
        return "per_question"
    return project_mode

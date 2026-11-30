from paper_splitter.exporters.modes import compute_effective_mode


def test_effective_mode_none_keeps_project_mode():
    assert compute_effective_mode("per_question", None) == "per_question"
    assert compute_effective_mode("append_end", None) == "append_end"
    assert compute_effective_mode("hidden", None) == "hidden"


def test_effective_mode_true_forces_hidden():
    assert compute_effective_mode("per_question", True) == "hidden"
    assert compute_effective_mode("append_end", True) == "hidden"
    assert compute_effective_mode("hidden", True) == "hidden"


def test_effective_mode_false_from_hidden_falls_back_to_per_question():
    assert compute_effective_mode("hidden", False) == "per_question"


def test_effective_mode_false_from_non_hidden_unchanged():
    assert compute_effective_mode("per_question", False) == "per_question"
    assert compute_effective_mode("append_end", False) == "append_end"

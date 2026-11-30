"""A left brace and two-row matrix must survive an unknown horizontal alignment."""
from xml.etree import ElementTree as ET

from paper_splitter.services.mtef_to_mathml import convert_to_mathml
from .fixtures.synthetic_mtef import char, line, template, two_row_matrix, write_equation


def test_inequality_system_renders_rows_not_empty_brace(tmp_path):
    matrix = two_row_matrix(line(*map(char, "u<5")), line(*map(char, "u>2")))
    brace = template(2, 1, line(matrix))  # tmBRACE, left fence only
    mathml = convert_to_mathml(write_equation(tmp_path / "two-rows.bin", brace))
    assert mathml is not None
    equation = ET.fromstring(mathml)
    assert "{" in [e.text for e in equation.findall(".//{*}mo")]
    table = equation.find(".//{*}mtable")
    assert table is not None
    cells = [
        ["".join("".join(cell.itertext()).split()) for cell in row.findall("{*}mtd")]
        for row in table.findall("{*}mtr")
    ]
    assert cells == [["u<5"], ["u>2"]]

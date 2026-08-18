import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from spreadsheet_model import (
    DEFAULT_VISIBLE_ROWS,
    MAX_ROWS,
    SpreadsheetModel,
    SpreadsheetValidationError,
    export_workbook,
    import_workbook,
    parse_clipboard,
)


class SpreadsheetModelTests(unittest.TestCase):
    def test_grid_has_exactly_three_thousand_rows(self):
        self.assertEqual(DEFAULT_VISIBLE_ROWS, 3_000)
        self.assertEqual(MAX_ROWS, 3_000)

    def test_row_numbers_are_not_part_of_the_cell_data(self):
        model = SpreadsheetModel({"0,0": "2", "0,1": "001234", "0,2": "Hemograma"})

        self.assertEqual(model.row_values(0), ("2", "001234", "Hemograma"))
        self.assertNotIn("0,-1", model.to_cell_dict())
        self.assertEqual(model.filled_row_count(), 1)

    def test_empty_quantity_defaults_to_one(self):
        model = SpreadsheetModel({"4,1": "009999"})

        self.assertEqual(model.normalized_rows(), [(1, "009999", "")])

    def test_missing_password_points_to_the_invalid_cell(self):
        model = SpreadsheetModel({"2,0": "3", "2,2": "Consulta"})

        with self.assertRaises(SpreadsheetValidationError) as context:
            model.normalized_rows()

        self.assertEqual((context.exception.row, context.exception.column), (2, 1))

    def test_invalid_quantity_is_rejected(self):
        model = SpreadsheetModel({"0,0": "duas", "0,1": "123"})

        with self.assertRaises(SpreadsheetValidationError) as context:
            model.normalized_rows()

        self.assertEqual((context.exception.row, context.exception.column), (0, 0))

    def test_export_is_compatible_with_automation_and_can_be_imported(self):
        model = SpreadsheetModel(
            {
                "0,0": "2",
                "0,1": "001234",
                "0,2": "Hemograma",
                "3,1": "009999",
            }
        )

        with tempfile.TemporaryDirectory() as temporary_directory:
            destination = export_workbook(model, Path(temporary_directory) / "planilha.xlsx")
            workbook = load_workbook(destination)
            sheet = workbook.active

            self.assertEqual(sheet["A2"].value, 2)
            self.assertEqual(sheet["B2"].value, "001234")
            self.assertEqual(sheet["D2"].value, "001234")
            self.assertTrue(sheet.column_dimensions["D"].hidden)
            self.assertEqual(sheet.freeze_panes, "A2")
            workbook.close()

            imported = import_workbook(destination)
            self.assertEqual(imported.row_values(0), ("2", "001234", "Hemograma"))
            self.assertEqual(imported.row_values(1), ("1", "009999", ""))

    def test_paste_tabular_rows_keeps_qtd_password_and_item_aligned(self):
        text = (
            "1\t628A73MST08C\tÁcido ascórbico (vitamina C) - pesquisa e/ou dosagem\n"
            "2\tABC12345\tHemograma completo"
        )

        self.assertEqual(
            parse_clipboard(text, 0),
            [
                ["1", "628A73MST08C", "Ácido ascórbico (vitamina C) - pesquisa e/ou dosagem"],
                ["2", "ABC12345", "Hemograma completo"],
            ],
        )

    def test_paste_code_list_from_qtd_adds_quantity_and_uses_password_column(self):
        self.assertEqual(
            parse_clipboard("628A73MST08C\nABC12345\n009999", 0),
            [["1", "628A73MST08C", ""], ["1", "ABC12345", ""], ["1", "009999", ""]],
        )

    def test_paste_code_and_item_pairs_adds_default_quantity(self):
        text = "628A73MST08C\tÁcido ascórbico\nABC12345\tHemograma completo"

        self.assertEqual(
            parse_clipboard(text, 0),
            [
                ["1", "628A73MST08C", "Ácido ascórbico"],
                ["1", "ABC12345", "Hemograma completo"],
            ],
        )

    def test_paste_vertical_blocks_groups_each_three_values(self):
        text = "1\n628A73MST08C\nÁcido ascórbico\n2\nABC12345\nHemograma completo"

        self.assertEqual(
            parse_clipboard(text, 0),
            [
                ["1", "628A73MST08C", "Ácido ascórbico"],
                ["2", "ABC12345", "Hemograma completo"],
            ],
        )

    def test_paste_in_password_column_keeps_plain_codes_vertical(self):
        self.assertEqual(
            parse_clipboard("628A73MST08C\nABC12345", 1),
            [["628A73MST08C"], ["ABC12345"]],
        )

    def test_wrapped_item_text_stays_in_the_previous_row(self):
        text = (
            "1\t628A79T69ZF8\tHemograma com contagem de plaquetas ou frações (eritrograma,\n"
            "leucograma, plaquetograma)\n"
            "1\t628A7ANIEVDQ\tParasitológico - nas fezes"
        )

        self.assertEqual(
            parse_clipboard(text, 0),
            [
                [
                    "1",
                    "628A79T69ZF8",
                    (
                        "Hemograma com contagem de plaquetas ou frações (eritrograma, "
                        "leucograma, plaquetograma)"
                    ),
                ],
                ["1", "628A7ANIEVDQ", "Parasitológico - nas fezes"],
            ],
        )

    def test_word_split_by_visual_line_break_is_rejoined(self):
        text = (
            "1\t628A7BU18EOW\tPerfil lipídico / lipidograma (lipídios totais, colesterol e "
            "triglicerídios) - pes\nquisa e/ou dosagem"
        )

        self.assertEqual(
            parse_clipboard(text, 0),
            [[
                "1",
                "628A7BU18EOW",
                (
                    "Perfil lipídico / lipidograma (lipídios totais, colesterol e "
                    "triglicerídios) - pesquisa e/ou dosagem"
                ),
            ]],
        )


if __name__ == "__main__":
    unittest.main()

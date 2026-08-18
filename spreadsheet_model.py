from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

COLUMN_NAMES = ("Qtd", "Senha", "Item")
COLUMN_LETTERS = ("A", "B", "C")
DEFAULT_VISIBLE_ROWS = 3_000
MAX_ROWS = 3_000


def _looks_like_code(value: str) -> bool:
    value = value.strip()
    return bool(value) and not any(character.isspace() for character in value) and len(value) >= 4


def _split_clipboard_line(line: str) -> list[str]:
    if "\t" in line:
        return [part.strip() for part in line.split("\t")]
    if "|" in line:
        parts = [part.strip() for part in line.strip(" |").split("|")]
        if len(parts) > 1:
            return parts
    spaced = [part.strip() for part in re.split(r"\s{2,}", line.strip(), maxsplit=2)]
    if len(spaced) > 1:
        return spaced
    match = re.fullmatch(r"\s*(\d+)\s+(\S+)\s+(.+?)\s*", line)
    if match:
        return [match.group(1), match.group(2), match.group(3)]
    return [line.strip()]


def _join_wrapped_text(previous: str, continuation: str) -> str:
    previous = previous.rstrip()
    continuation = continuation.lstrip()
    if not previous:
        return continuation
    if not continuation:
        return previous
    last_word = re.search(r"([^\W\d_]+)$", previous, flags=re.UNICODE)
    if last_word and len(last_word.group(1)) <= 3 and continuation[0].islower():
        return previous + continuation
    return f"{previous} {continuation}"


def _merge_wrapped_item_lines(rows: list[list[str]]) -> list[list[str]]:
    merged: list[list[str]] = []
    for row in rows:
        continuation = ""
        if len(row) == 1:
            continuation = row[0].strip()
        elif len(row) >= 3 and not row[0].strip() and not row[1].strip():
            continuation = " ".join(value.strip() for value in row[2:] if value.strip())

        previous_item = merged[-1][2].strip() if merged and len(merged[-1]) >= 3 else ""
        is_wrapped_text = continuation and previous_item and (
            not _looks_like_code(continuation)
            or previous_item.endswith((",", ";", ":", "-", "/", "("))
        )
        if is_wrapped_text:
            merged[-1][2] = _join_wrapped_text(merged[-1][2], continuation)
        else:
            merged.append(row)
    return merged


def parse_clipboard(text: str, start_column: int = 0) -> list[list[str]]:
    """Converte texto copiado de tabelas, sites ou listas em linhas da grade.

    Ao colar a partir da coluna Qtd, listas contendo apenas códigos recebem
    quantidade 1 automaticamente. Pares ``código + item`` também são alinhados
    em Senha e Item, e blocos verticais ``Qtd / Senha / Item`` são agrupados.
    """
    normalized = str(text).replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in normalized.split("\n") if line.strip()]
    if not lines:
        return []

    rows = [_split_clipboard_line(line) for line in lines]
    first = [value.casefold() for value in rows[0]]
    headers = [name.casefold() for name in COLUMN_NAMES]
    if first[:3] == headers or first[:4] == ["linha", *headers]:
        rows = rows[1:]
    if not rows:
        return []

    # Remove um eventual número de linha copiado junto com uma tabela completa.
    if all(
        len(row) >= 4 and row[0].isdigit() and row[1].isdigit() and _looks_like_code(row[2])
        for row in rows
    ):
        rows = [row[1:4] for row in rows]

    if all(len(row) == 1 for row in rows):
        flat = [row[0] for row in rows]
        if (
            start_column == 0
            and len(flat) % 3 == 0
            and all(flat[index].isdigit() and _looks_like_code(flat[index + 1]) for index in range(0, len(flat), 3))
        ):
            rows = [flat[index:index + 3] for index in range(0, len(flat), 3)]
        elif (
            start_column == 0
            and len(flat) % 2 == 0
            and all(
                _looks_like_code(flat[index]) and not _looks_like_code(flat[index + 1])
                for index in range(0, len(flat), 2)
            )
        ):
            rows = [["1", flat[index], flat[index + 1]] for index in range(0, len(flat), 2)]
        elif start_column == 0 and all(_looks_like_code(value) for value in flat):
            rows = [["1", value, ""] for value in flat]

    rows = _merge_wrapped_item_lines(rows)

    if start_column == 0:
        aligned_rows: list[list[str]] = []
        for row in rows:
            if len(row) == 2 and _looks_like_code(row[0]):
                aligned_rows.append(["1", row[0], row[1]])
            else:
                aligned_rows.append(row[:3])
        rows = aligned_rows

    available_columns = len(COLUMN_NAMES) - start_column
    return [row[:available_columns] for row in rows if row]


@dataclass(frozen=True)
class CellChange:
    row: int
    column: int
    old_value: str
    new_value: str


class SpreadsheetValidationError(ValueError):
    def __init__(self, message: str, row: int | None = None, column: int | None = None):
        super().__init__(message)
        self.row = row
        self.column = column


class SpreadsheetModel:
    """Modelo independente da interface para a planilha interna do aplicativo."""

    def __init__(self, cells: Mapping[str, object] | None = None):
        self._cells: dict[tuple[int, int], str] = {}
        if cells:
            for key, value in cells.items():
                try:
                    row_text, column_text = str(key).split(",", 1)
                    row, column = int(row_text), int(column_text)
                except (TypeError, ValueError):
                    continue
                if self.is_valid_position(row, column):
                    self.set(row, column, value)

    @staticmethod
    def is_valid_position(row: int, column: int) -> bool:
        return 0 <= row < MAX_ROWS and 0 <= column < len(COLUMN_NAMES)

    def get(self, row: int, column: int) -> str:
        if not self.is_valid_position(row, column):
            return ""
        return self._cells.get((row, column), "")

    def set(self, row: int, column: int, value: object) -> CellChange | None:
        if not self.is_valid_position(row, column):
            raise IndexError("Posição de célula inválida.")
        new_value = "" if value is None else str(value)
        old_value = self.get(row, column)
        if old_value == new_value:
            return None
        if new_value == "":
            self._cells.pop((row, column), None)
        else:
            self._cells[(row, column)] = new_value
        return CellChange(row, column, old_value, new_value)

    def apply(self, values: Iterable[tuple[int, int, object]]) -> list[CellChange]:
        changes: list[CellChange] = []
        for row, column, value in values:
            change = self.set(row, column, value)
            if change is not None:
                changes.append(change)
        return changes

    def row_values(self, row: int) -> tuple[str, str, str]:
        return tuple(self.get(row, column) for column in range(3))

    def filled_rows(self) -> list[int]:
        return sorted({row for (row, _), value in self._cells.items() if value.strip()})

    def filled_row_count(self) -> int:
        return len(self.filled_rows())

    def last_used_row(self) -> int:
        rows = self.filled_rows()
        return rows[-1] if rows else -1

    def to_cell_dict(self) -> dict[str, str]:
        return {
            f"{row},{column}": value
            for (row, column), value in sorted(self._cells.items())
            if value != ""
        }

    def normalized_rows(self) -> list[tuple[int, str, str]]:
        """Valida e devolve somente linhas prontas para a automação."""
        result: list[tuple[int, str, str]] = []
        for row in self.filled_rows():
            quantity_text, password, item = (value.strip() for value in self.row_values(row))
            if not password:
                raise SpreadsheetValidationError(
                    f"Preencha a Senha na linha {row + 1} ou limpe os outros campos dessa linha.",
                    row,
                    1,
                )
            if not quantity_text:
                quantity = 1
            else:
                try:
                    quantity = int(quantity_text)
                except ValueError as exc:
                    raise SpreadsheetValidationError(
                        f"A quantidade da linha {row + 1} deve ser um número inteiro.",
                        row,
                        0,
                    ) from exc
                if quantity < 1:
                    raise SpreadsheetValidationError(
                        f"A quantidade da linha {row + 1} deve ser maior que zero.",
                        row,
                        0,
                    )
            result.append((quantity, password, item))
        if not result:
            raise SpreadsheetValidationError("Preencha pelo menos uma linha antes de salvar.", 0, 1)
        return result


def export_workbook(model: SpreadsheetModel, destination: str | Path) -> Path:
    """Cria um XLSX legível e inclui a coluna oculta usada pela automação."""
    rows = model.normalized_rows()
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Dados"
    sheet.append([*COLUMN_NAMES, "Codigos"])

    for quantity, password, item in rows:
        sheet.append([quantity, password, item, password])

    header_fill = PatternFill("solid", fgColor="0F6CBD")
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in sheet.iter_rows(min_row=2, max_col=4):
        row[0].alignment = Alignment(horizontal="center", vertical="center")
        row[1].alignment = Alignment(horizontal="center", vertical="center")
        row[1].number_format = "@"
        row[2].alignment = Alignment(horizontal="left", vertical="center")
        row[3].number_format = "@"

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:C{sheet.max_row}"
    sheet.column_dimensions["A"].width = 12
    sheet.column_dimensions["B"].width = 28
    sheet.column_dimensions["C"].width = 55
    sheet.column_dimensions["D"].hidden = True
    sheet.row_dimensions[1].height = 24
    workbook.save(destination)
    return destination


def import_workbook(source: str | Path, sheet_index: int = 0) -> SpreadsheetModel:
    """Importa planilhas do editor ou arquivos que tenham Senha/Codigos."""
    workbook = load_workbook(Path(source), read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[sheet_index]
        rows = sheet.iter_rows(values_only=True)
        try:
            raw_headers = next(rows)
        except StopIteration:
            return SpreadsheetModel()

        header_map = {
            str(value).strip().casefold(): index
            for index, value in enumerate(raw_headers)
            if value is not None
        }
        quantity_index = header_map.get("qtd")
        password_index = header_map.get("senha", header_map.get("codigos"))
        item_index = header_map.get("item")
        if password_index is None:
            raise SpreadsheetValidationError(
                "A planilha precisa ter uma coluna chamada 'Senha' ou 'Codigos'."
            )

        cells: dict[str, str] = {}
        output_row = 0
        for values in rows:
            password = values[password_index] if password_index < len(values) else None
            quantity = values[quantity_index] if quantity_index is not None and quantity_index < len(values) else None
            item = values[item_index] if item_index is not None and item_index < len(values) else None
            if all(value in (None, "") for value in (quantity, password, item)):
                continue
            for column, value in enumerate((quantity, password, item)):
                if value not in (None, ""):
                    cells[f"{output_row},{column}"] = str(value)
            output_row += 1
            if output_row >= MAX_ROWS:
                break
        return SpreadsheetModel(cells)
    finally:
        workbook.close()

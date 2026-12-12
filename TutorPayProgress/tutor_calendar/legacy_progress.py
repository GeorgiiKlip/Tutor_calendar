"""Read the legacy Excel topic grid without modifying the workbook."""
from .planning import GRADES
import openpyxl


def read_grid(path, sheet):
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        table = list(workbook[sheet].iter_rows(min_col=37, max_col=64, values_only=True))
        if table[1][0] != "Оценка понимания":
            raise ValueError(f"{sheet}: не найдена строка оценок")
        result = {}
        for col, header in enumerate(table[0][1:], 1):
            n = str(header).split()[0]
            if str(col) != n:
                raise ValueError(f"{sheet}: неожиданный заголовок {header}")
            value = table[1][col]
            if value == "*":
                value = None
            if value is not None and value not in range(1, 6):
                raise ValueError(f"{sheet}: неверная оценка для № {n}")
            notes = []
            for row in table[2:]:
                item = row[col]
                if isinstance(item, str) and item.strip():
                    notes.append(item.strip())
            if value is not None or notes:
                result[n] = {"score":value, "notes":notes}
        return result
    finally:
        workbook.close()

def difficulty(score):
    return 1 if score >= 4 else 2 if score == 3 else 3


def baseline(grid):
    return {n: difficulty(row["score"])
            for n, row in grid.items() if row["score"] is not None}


def describe(record):
    score = record["score"]
    parts = [] if score is None else [f"{score}/5 ({GRADES[difficulty(score)]})" if isinstance(score, int) else str(score)]
    parts.extend(str(x) for x in record["notes"])
    return ", ".join(parts)


def overview(grid):
    groups = {}
    for number, record in grid.items():
        groups.setdefault(describe(record), []).append(number)
    return "\n".join(f"{label}   —   № {', '.join(numbers)}" for label,numbers in groups.items())

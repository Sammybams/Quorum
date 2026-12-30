"""Spreadsheet programs run cells that start with these characters as formulas, so a member called
=HYPERLINK(...) could plant a link in an officer's export. A leading apostrophe makes them plain text."""


def csv_text(value) -> str:
    text = "" if value is None else str(value)
    return f"'{text}" if text.lstrip(" ")[:1] in {"=", "+", "-", "@", "\t", "\r", "\n"} else text

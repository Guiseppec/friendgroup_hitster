"""Convert the pipe-delimited card responses CSV to the cards JSON format."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from create_links import (
    INPUT_TYPES,
    normalize_input_type,
    normalize_song_link,
    verify_song_link,
)


CSV_FIELDS = ("date", "input_type", "input", "clue")
MONTHS = {
    "januari": 1,
    "jan": 1,
    "februari": 2,
    "feb": 2,
    "maart": 3,
    "mrt": 3,
    "april": 4,
    "apr": 4,
    "mei": 5,
    "juni": 6,
    "jun": 6,
    "juli": 7,
    "jul": 7,
    "augustus": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "oktober": 10,
    "okt": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}


def _normalize_input_type(value: str) -> str:
    return normalize_input_type(value)


def _previous_ids(path: Path) -> tuple[dict[str, list[int]], set[int]]:
    if not path.exists():
        return {}, set()

    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} contains invalid existing JSON: {error}") from error

    if not isinstance(data, dict) or not isinstance(data.get("cards"), list):
        raise ValueError(f"{path} must contain a top-level 'cards' array")

    ids_by_input: dict[str, list[int]] = {}
    all_ids: set[int] = set()
    for index, card in enumerate(data["cards"]):
        if not isinstance(card, dict):
            raise ValueError(f"{path}: existing cards[{index}] must be an object")
        card_id = card.get("id")
        card_input = card.get("input")
        if (
            isinstance(card_id, bool)
            or not isinstance(card_id, int)
            or card_id < 1
            or not isinstance(card_input, str)
        ):
            raise ValueError(f"{path}: existing cards[{index}] has invalid id or input")
        if card_id in all_ids:
            raise ValueError(f"{path}: duplicate existing card id: {card_id}")
        all_ids.add(card_id)
        input_key = card_input
        input_type = card.get("input_type")
        if (
            isinstance(input_type, str)
            and normalize_input_type(input_type) == "liedje"
        ):
            try:
                input_key, _ = normalize_song_link(card_input)
            except ValueError:
                pass
        ids_by_input.setdefault(input_key, []).append(card_id)
    return ids_by_input, all_ids


def _normalize_date(value: str, location: str) -> str:
    if re.fullmatch(r"\d{4}-\d{2}", value):
        normalized = value
    else:
        match = re.fullmatch(r"([a-z]+)\.?\s+['’]?(\d{4}|\d{2})", value.casefold())
        if not match:
            raise ValueError(
                f"{location}: date must be YYYY-MM or a Dutch month and year "
                "(for example, 'juni 2024' or \"juni '24\")"
            )

        month_name, year_text = match.groups()
        month = MONTHS.get(month_name)
        if month is None:
            raise ValueError(f"{location}: unrecognized Dutch month: {month_name}")

        year = int(year_text)
        if len(year_text) == 2:
            year += 2000 if year <= 49 else 1900
        normalized = f"{year:04d}-{month:02d}"

    try:
        datetime.strptime(normalized, "%Y-%m")
    except ValueError as error:
        raise ValueError(f"{location}: date is not a valid year and month") from error
    return normalized


def convert_csv_to_json(
    csv_path: str | Path = "data.csv",
    json_path: str | Path = "cards.json",
) -> int:
    """Convert validated pipe-delimited rows and return the number of cards."""
    source = Path(csv_path)
    destination = Path(json_path)
    if source.resolve() == destination.resolve():
        raise ValueError("CSV input and JSON output paths must be different")

    ids_by_input, previous_ids = _previous_ids(destination)
    reserved_ids = set(previous_ids)
    next_id = max(previous_ids, default=0) + 1
    cards: List[Dict[str, object]] = []
    with source.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.reader(csv_file, delimiter="|", strict=True)
        try:
            headers = [header.strip() for header in next(reader)]
        except StopIteration as error:
            raise ValueError(f"{source} is empty; expected a CSV header") from error

        if len(headers) != len(set(headers)):
            raise ValueError(f"{source} contains duplicate column names")
        missing_fields = set(CSV_FIELDS) - set(headers)
        extra_fields = set(headers) - set(CSV_FIELDS) - {"id"}
        if missing_fields or extra_fields:
            details = []
            if missing_fields:
                details.append(f"missing: {', '.join(sorted(missing_fields))}")
            if extra_fields:
                details.append(f"unexpected: {', '.join(sorted(extra_fields))}")
            raise ValueError(
                f"{source} must contain these columns: {'|'.join(CSV_FIELDS)}; "
                f"'id' is optional ({'; '.join(details)})"
            )

        csv_rows = [(row, reader.line_num) for row in reader]
        id_column = headers.index("id") if "id" in headers else None
        explicit_ids: set[int] = set()
        if id_column is not None:
            for row, line_number in csv_rows:
                if not row or len(row) != len(headers) or not row[id_column].strip():
                    continue
                id_text = row[id_column].strip()
                if not re.fullmatch(r"[1-9]\d*", id_text):
                    raise ValueError(
                        f"{source}, line {line_number}: id must be a positive integer"
                    )
                card_id = int(id_text)
                if card_id in explicit_ids:
                    raise ValueError(
                        f"{source}, line {line_number}: duplicate explicit card id {card_id}"
                    )
                explicit_ids.add(card_id)

        assigned_ids: set[int] = set()
        for row, line_number in csv_rows:
            if not row or all(not value.strip() for value in row):
                continue
            if len(row) != len(headers):
                raise ValueError(
                    f"{source}, line {line_number}: expected {len(headers)} "
                    f"columns but found {len(row)}"
                )

            values = {
                header: value.strip()
                for header, value in zip(headers, row)
            }
            location = f"{source}, line {line_number}"
            card_date = _normalize_date(values["date"], location)

            input_type = _normalize_input_type(values["input_type"])
            if input_type not in INPUT_TYPES:
                choices = ", ".join(sorted(INPUT_TYPES))
                raise ValueError(f"{location}: input_type must be one of: {choices}")

            for field in ("input", "clue"):
                if not values[field]:
                    raise ValueError(f"{location}: {field} must not be empty")

            card_input = values["input"]
            if input_type == "liedje":
                card_input, _ = normalize_song_link(card_input)
                verify_song_link(card_input, location)

            explicit_id = values.get("id", "")
            if explicit_id:
                card_id = int(explicit_id)
                if card_id in assigned_ids:
                    raise ValueError(
                        f"{location}: duplicate card id {card_id}"
                    )
            else:
                existing_ids = ids_by_input.get(card_input, [])
                while existing_ids and (
                    existing_ids[0] in assigned_ids
                    or existing_ids[0] in explicit_ids
                ):
                    existing_ids.pop(0)
                if existing_ids:
                    card_id = existing_ids.pop(0)
                else:
                    while (
                        next_id in reserved_ids
                        or next_id in explicit_ids
                        or next_id in assigned_ids
                    ):
                        next_id += 1
                    card_id = next_id
                    reserved_ids.add(card_id)
                    next_id += 1
            assigned_ids.add(card_id)

            cards.append(
                {
                    "id": card_id,
                    "date": card_date,
                    "input_type": input_type,
                    "input": card_input,
                    "clue": values["clue"],
                }
            )

    if not cards:
        raise ValueError(f"{source} contains no card rows")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="\n") as json_file:
        json.dump({"cards": cards}, json_file, ensure_ascii=False, indent=2)
        json_file.write("\n")
    return len(cards)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert data.csv into the cards JSON file."
    )
    parser.add_argument("csv_file", nargs="?", default="data.csv")
    parser.add_argument("json_file", nargs="?", default="cards.json")
    arguments = parser.parse_args()

    try:
        card_count = convert_csv_to_json(arguments.csv_file, arguments.json_file)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    print(f"Converted {card_count} cards to {arguments.json_file}.")


if __name__ == "__main__":
    main()

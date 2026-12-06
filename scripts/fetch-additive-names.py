import csv
import re
from pathlib import Path
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources"

SOURCE_URL = (
    "https://www.gov.uk/government/publications/"
    "approved-additives-and-e-numbers/"
    "approved-additives-and-e-numbers"
)


def normalize_code(value):
    return re.sub(r"\s+", "", value).upper()


def main():

    request = Request(
        SOURCE_URL,
        headers={"User-Agent": "HalalLens Academic Project"}
    )

    with urlopen(request, timeout=60) as response:
        soup = BeautifulSoup(
            response.read(),
            "html.parser"
        )

    records = {}
    conflicts = set()

    for table in soup.find_all("table"):

        for row in table.find_all("tr"):

            cells = [
                cell.get_text(" ", strip=True)
                for cell in row.find_all("td")
            ]

            if len(cells) < 2:
                continue

            code = normalize_code(cells[0])
            name = cells[1].strip()

            if not re.fullmatch(
                r"E\d+[A-Z]*(?:\([IVX]+\))?",
                code
            ):
                continue

            if not name:
                continue

            if code in records and records[code] != name:
                conflicts.add(code)

            records[code] = name

    for code in conflicts:
        records.pop(code, None)

    if len(records) < 100:
        raise RuntimeError(
            f"Unexpected source coverage: {len(records)}"
        )

    path = SOURCES / "official-additive-names.csv"

    with path.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=[
                "e_code",
                "official_name",
                "source",
                "source_url"
            ]
        )

        writer.writeheader()

        for code, name in sorted(records.items()):

            writer.writerow({
                "e_code": code,
                "official_name": name,
                "source": "UK Food Standards Agency",
                "source_url": SOURCE_URL
            })

    print(f"Official additive codes: {len(records)}")
    print(f"Excluded conflicting codes: {len(conflicts)}")
    print(f"Saved: {path}")


if __name__ == "__main__":
    main()

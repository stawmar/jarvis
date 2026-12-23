import json
import re
from pathlib import Path

# Odczytujemy aktualne dane importera.
preview = json.loads(
    Path("case_import_ai_preview.json").read_text(
        encoding="utf-8"
    )
)

# Wybieramy dokument testowy.
record = next(
    case for case in preview["cases"]
    if "BES 09x18" in case.get("sourceDocument", "")
)

ocr = record["sourceOcrText"]

# Oddzielamy właściwą część postanowienia
# od pisma przewodniego i pouczeń.
match = re.search(
    r"w celu stwierdzenia:\s*(.*?)\s*W myśl art\.",
    ocr,
    flags=re.IGNORECASE | re.DOTALL
)

if not match:
    raise SystemExit(
        "Nie znaleziono jednoznacznego wykazu pytań."
    )

section = match.group(1)

# Dzielimy wykaz według numerowanych punktów.
parts = re.split(
    r"(?m)^\s*(\d+)\.\s+",
    section
)

# Przechowujemy oryginalną numerację.
questions = []

for i in range(1, len(parts), 2):
    number = parts[i]

    # Łączymy wiersze złamane przez OCR.
    content = " ".join(parts[i + 1].split())

    # Oddzielamy polecenia proceduralne od pytań.
    if re.match(
        r"^(przekazać|zakreślić)\b",
        content,
        re.IGNORECASE
    ):
        continue

    questions.append((number, content))

# Na razie wyświetlamy jedynie propozycję.
# Niczego nie modyfikujemy w JSON-ie sprawy.
for number, content in questions:
    print(f"\n{number}. {content}")
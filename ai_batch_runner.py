#!/usr/bin/env python3
"""JARVIS: kontrolowane, inkrementalne uruchamianie analizy AI.

Przetwarza tylko DOCX ze spraw biologicznych w aktualnym
case_import_preview.json. Domyślnie DRY-RUN: brak zapytań API i zapisu.

Przykłady:
  ./venv/bin/python ai_batch_runner.py
  ./venv/bin/python ai_batch_runner.py --match 'BES 26k' --limit 3
  ./venv/bin/python ai_batch_runner.py --run --limit 1

Nie zmienia case_import_preview.json, FID, skanów ani zatwierdzonych spraw.
Lokalne skanery mają własne wyniki i pozostają niezależne od API.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path

import ai_document_analyzer as analyzer

# Plik wejściowy z najnowszego lokalnego importu.
DEFAULT_IMPORT = Path("case_import_preview.json")

# Korzystamy z tego samego katalogu OCR co istniejący most AI.
DEFAULT_SOURCE = Path(os.getenv(
    "JARVIS_OCR_DIR",
    "/srv/data/nextcloud/data/marek/files/Raporty/JARVIS_TEST/Po_OCR",
))


def biological_docx_names(import_path: Path) -> list[str]:
    """Bierzemy wyłącznie dokumenty rozpoznane przez skaner biologiczny."""
    with import_path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)

    records = data.get("biologicalCases")
    if not isinstance(records, list):
        raise ValueError("Import nie zawiera listy biologicalCases")

    names = set()
    for record in records:
        if not isinstance(record, dict):
            continue
        source_files = record.get("sourceFiles") or {}
        if not isinstance(source_files, dict):
            continue
        name = source_files.get("docx")
        # Nie ufamy ścieżkom z JSON: oczekujemy wyłącznie nazwy DOCX.
        if (isinstance(name, str) and name == Path(name).name
                and name.lower().endswith(".docx")):
            names.add(name)
    return sorted(names, key=str.casefold)


def cached_state(name: str, text: str) -> str:
    """Sprawdza, czy istnieje AKTUALNY, poprawny podgląd AI tego DOCX."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    result_path = analyzer.OUTPUT_DIR / f"{digest}.json"
    if not result_path.exists():
        return "NEW"
    try:
        with result_path.open("r", encoding="utf-8") as handle:
            result = json.load(handle)
        if result.get("sourceDocument") != name:
            # Identyczny hash dla innego DOCX: nie wolno nadpisać wyników.
            return "SOURCE_CONFLICT"
        if (result.get("status") == "AI_PREVIEW"
                and result.get("approved") is False
                and isinstance(result.get("extracted"), dict)):
            return "CACHED"
        # FALLBACK_LOCAL można później ponowić, bez zmieniania skanów.
        return "RETRY"
    except (OSError, ValueError, TypeError):
        return "INVALID_CACHE"


def run() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Wykonaj zapytania API (domyślnie tylko podgląd)")
    parser.add_argument("--limit", type=int, default=3, help="Maksymalna liczba nowych analiz w jednym uruchomieniu (domyślnie 3)")
    parser.add_argument("--match", default="", help="Opcjonalny fragment nazwy DOCX")
    parser.add_argument("--import-file", type=Path, default=DEFAULT_IMPORT, help="Ścieżka do lokalnego podglądu importu")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE, help="Katalog DOCX po OCR")
    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit musi być >= 1")
    if not args.import_file.is_file():
        parser.error(f"Brak pliku: {args.import_file}. Najpierw uruchom case_importer.py")
    if not args.source_dir.is_dir():
        parser.error(f"Brak katalogu DOCX: {args.source_dir}")

    try:
        names = biological_docx_names(args.import_file)
    except (OSError, ValueError, TypeError) as error:
        parser.error(f"Nieprawidłowy podgląd importu: {type(error).__name__}")

    # Filtr pozwala testować po jednym typie sprawy bez uruchamiania całości.
    if args.match:
        names = [name for name in names if args.match.casefold() in name.casefold()]

    mode = "RUN (API)" if args.run else "DRY-RUN (bez API)"
    print(f"=== AI BATCH: {mode} ===")
    print("Dokumentów w zakresie:", len(names))
    print("Limit nowych analiz:", args.limit)

    candidates = []
    cached = 0
    skipped = 0
    for name in names:
        path = args.source_dir / name
        if not path.is_file():
            print("[SKIP] Brak DOCX:", name)
            skipped += 1
            continue
        try:
            text = analyzer.read_docx(path)
        except Exception as error:
            print(f"[SKIP] Odczyt DOCX ({type(error).__name__}):", name)
            skipped += 1
            continue
        if not text or len(text) > analyzer.MAX_CHARS:
            print("[SKIP] Pusty/zbyt długi DOCX:", name)
            skipped += 1
            continue
        state = cached_state(name, text)
        if state == "CACHED":
            print("[CACHE]", name)
            cached += 1
            continue
        if state == "SOURCE_CONFLICT":
            print("[SKIP] Konflikt pliku wynikowego (hash źródła):", name)
            skipped += 1
            continue
        candidates.append((name, text, state))

    print("Istniejące aktualne analizy:", cached)
    print("Wymagające AI:", len(candidates))
    print("Pominięte z powodu danych:", skipped)

    # Limit dotyczy tylko nowych analiz, nie istniejących wyników AI.
    selected = candidates[:args.limit]
    for name, _, state in selected:
        print(f"[{'DO API' if args.run else 'PLAN'}] {name} ({state})")
    if len(candidates) > args.limit:
        print("Pozostałe do kolejnego uruchomienia:", len(candidates) - args.limit)

    if not args.run:
        print("Brak wywołań API i zmian plików. Aby analizować, dodaj --run.")
        return 0

    success = 0
    for name, text, _ in selected:
        try:
            extraction = analyzer.call_ai(text)
            data = {
                "status": "AI_PREVIEW",
                "approved": False,
                "sourceDocument": name,
                "model": analyzer.MODEL,
                "extracted": analyzer.build_preview(extraction, text),
            }
        except Exception as error:
            # Błąd API nie niszczy danych lokalnych; przerywamy całą serię,
            # zamiast wysyłać kolejne dokumenty podczas awarii.
            print(f"[FALLBACK_LOCAL] {name}: {type(error).__name__}")
            print("Przerwano serię. Istniejący import lokalny pozostaje dostępny.")
            return 1
        try:
            analyzer.save_preview(data, text)
        except Exception as error:
            print(f"[ERROR] Zapis wyniku AI ({type(error).__name__}): {name}")
            return 1
        success += 1
        print("[OK] AI_PREVIEW:", name)

    print("Nowe analizy zapisane:", success)
    print("Podgląd importu AI odświeżysz osobno: ./venv/bin/python ai_import_bridge.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())

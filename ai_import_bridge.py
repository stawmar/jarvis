#!/usr/bin/env python3
"""JARVIS: bezpieczne dołączanie propozycji AI do podglądu importu.

Wejście:
  case_import_preview.json       – wynik obecnego importera (bez zmian)
  cases/ai_preview/*.json        – propozycje ai_document_analyzer.py
Wyjście:
  case_import_ai_preview.json    – NOWY podgląd wzbogacony o pole aiReview

Nie łączy danych po sygnaturze. Nie nadpisuje pól rozpoznanych lokalnie,
wyników FID ani zatwierdzeń. Przy braku AI pozostawia lokalne wyniki.
"""

import hashlib
import json
import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from docx import Document

# Przykładowy katalog roboczy. Można go zmienić przez JARVIS_OCR_DIR.
SOURCE_DIR = Path(os.getenv(
    "JARVIS_OCR_DIR",
    "/srv/data/nextcloud/data/marek/files/Raporty/JARVIS_TEST/Po_OCR",
))

LOCAL_PREVIEW = Path("case_import_preview.json")
AI_DIR = Path("cases/ai_preview")
OUTPUT = Path("case_import_ai_preview.json")


def load_json(path: Path):
    """Wczytuje JSON lokalny; błędny plik nie może zmienić danych sprawy."""
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def filename(value):
    """Klucz: dokładna nazwa DOCX, a nie sygnatura lub fragment nazwy."""
    if not isinstance(value, str) or not value.strip():
        return None
    name = Path(value).name
    return name.casefold() if name.lower().endswith(".docx") else None


def case_source(case: dict, group: str):
    """Importer ma inne pola źródła dla spraw rzeczowych i biologicznych."""
    if group == "biologicalCases":
        sources = case.get("sourceFiles") or {}
        return filename(sources.get("docx")) if isinstance(sources, dict) else None
    return filename(case.get("sourceDocument"))


def current_source_hash(source_name: str):
    """Sprawdza aktualny DOCX; zapobiega podpięciu starego wyniku AI."""
    path = SOURCE_DIR / source_name
    if not path.is_file():
        return None
    try:
        doc = Document(path)
        chunks = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                chunks.append(" | ".join(cell.text for cell in row.cells))
        text = "\n".join(chunks).strip()
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    except (OSError, ValueError):
        return None


def ai_status(extracted: dict):
    """Brak źródła oznacza REVIEW, nie automatyczne zatwierdzenie."""
    if not isinstance(extracted, dict):
        return "REVIEW"
    case = extracted.get("caseNumber") or {}
    entries = ([case] if isinstance(case, dict) and case.get("value") else [])
    entries += extracted.get("samples") or []
    entries += extracted.get("requestedTests") or []
    if not entries:
        return "REVIEW"
    return "SOURCE_FOUND" if all(
        isinstance(entry, dict)
        and entry.get("quoteVerified") is True
        and (entry.get("identifierInQuote") is True
             if entry in ((extracted.get("samples") or []) + ([case] if case.get("value") else []))
             else True)
        for entry in entries
    ) else "REVIEW"


def biological_sample_conflicts(source: str, extracted: dict, index: dict):
    """Wykrywa rozbieżności numerów AI względem lokalnego wykazu próbek.

    Samo znalezienie numeru w postanowieniu nie potwierdza przekazania
    materiału. Funkcja tworzy tylko ostrzeżenia, niczego nie dopisuje.
    """
    matches = index.get(("biologicalCases", source), [])
    if len(matches) != 1:
        return ["Brak jednoznacznego wpisu biologicznego do porównania"]

    biological = matches[0]

    # Normalizujemy jedynie wielkość liter i zewnętrzne spacje.
    # Nie poprawiamy OCR na zgadywane oznaczenia próbek.
    def as_ids(values):
        return {
            value.strip().upper()
            for value in (values or [])
            if isinstance(value, str) and value.strip()
        }

    local_ids = as_ids(biological.get("sampleIdentifiers"))
    post_ids = as_ids(biological.get("postSampleIdentifiers"))
    ai_ids = as_ids([
        sample.get("identifier")
        for sample in extracted.get("samples", [])
        if isinstance(sample, dict)
    ])

    # Zbiór numerów nie kasuje informacji o krew/mocz: dwie pozycje
    # z tym samym numerem pozostają w extracted.samples.
    extra_ai = sorted(ai_ids - local_ids)
    missing_ai = sorted(local_ids - ai_ids)
    post_only = sorted((ai_ids - local_ids) & post_ids)

    issues = []
    if extra_ai:
        issues.append(
            "AI wskazało numery bez potwierdzenia w lokalnym wykazie próbek: "
            + ", ".join(extra_ai)
        )
    if post_only:
        issues.append(
            "Numer występuje w postanowieniu, ale nie w lokalnym wykazie "
            "próbek — zweryfikuj, czy materiał faktycznie przekazano: "
            + ", ".join(post_only)
        )
    if missing_ai:
        issues.append(
            "AI pominęło numery rozpoznane lokalnie: "
            + ", ".join(missing_ai)
        )
    return issues


def attach_ai(local: dict, ai_dir: Path):
    """Dołącza tylko propozycje do rekordów z jednoznaczną nazwą DOCX."""
    if not isinstance(local, dict):
        raise ValueError("Niepoprawny format case_import_preview.json")

    index = defaultdict(list)
    for group in ("cases", "biologicalCases"):
        rows = local.get(group, [])
        if not isinstance(rows, list):
            raise ValueError(f"Nieprawidłowa lista: {group}")
        for case in rows:
            if not isinstance(case, dict):
                continue
            name = case_source(case, group)
            if name:
                index[(group, name)].append(case)

    # Zestaw plików AI odczytujemy bez wykonywania kolejnych zapytań API.
    previews = defaultdict(list)
    skipped = Counter()
    for path in sorted(ai_dir.glob("*.json")) if ai_dir.is_dir() else []:
        try:
            data = load_json(path)
            source = filename(data.get("sourceDocument"))
            if (data.get("status") != "AI_PREVIEW"
                    or data.get("approved") is not False
                    or not isinstance(data.get("extracted"), dict)
                    or not source):
                skipped["brak poprawnego wyniku AI"] += 1
                continue
            # Identyfikator pliku AI zawiera skrót tekstu OCR.
            # Bez zgodności z aktualnym DOCX nie podłączamy propozycji.
            if path.stem != current_source_hash(data["sourceDocument"]):
                skipped["brak DOCX lub nieaktualna analiza AI"] += 1
                continue
            previews[source].append(data)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            skipped["uszkodzony JSON AI"] += 1

    matched_records = 0
    matched_sources = 0
    for source, candidates in previews.items():
        if len(candidates) != 1:
            skipped["kilka wyników AI dla jednego DOCX"] += 1
            continue
        data = candidates[0]
        # Tę samą rozbieżność oznaczamy w obu grupach importu.
        # Dzięki temu rekord rzeczowy nie pozostanie pozornie bez uwag.
        sample_issues = biological_sample_conflicts(
            source, data["extracted"], index
        )
        updated = False
        for group in ("cases", "biologicalCases"):
            targets = index.get((group, source), [])
            if len(targets) > 1:
                skipped["powtórzona nazwa DOCX w grupie"] += 1
                continue
            if not targets:
                continue
            target = targets[0]
            if target.get("approved") is True:
                skipped["sprawa już zatwierdzona"] += 1
                continue

            extracted = data["extracted"]
            ai_case = (extracted.get("caseNumber") or {}).get("value")
            local_case = target.get("caseNumber")
            conflicts = list(sample_issues)
            if ai_case and local_case and ai_case.strip() != str(local_case).strip():
                conflicts.append("Inna sygnatura: AI i skaner lokalny")

            # aiReview jest tylko informacją do GUI; pola lokalne i FID bez zmian.
            target["aiReview"] = {
                "status": "REVIEW" if conflicts else ai_status(extracted),
                "approved": False,
                "model": data.get("model"),
                "extracted": extracted,
                "conflicts": conflicts,
            }
            updated = True
            matched_records += 1
        if updated:
            matched_sources += 1
        else:
            skipped["DOCX nieobecny w podglądzie importu"] += 1

    return local, matched_sources, matched_records, skipped


def save_json_atomic(path: Path, data: dict):
    """Zapisuje nowy plik z prawami 600, bez dotykania bazowego importu."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as handle:
            temp_name = handle.name
            os.fchmod(handle.fileno(), 0o600)
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def main():
    if not LOCAL_PREVIEW.is_file():
        raise SystemExit("Brak case_import_preview.json — uruchom najpierw obecny importer")
    local = load_json(LOCAL_PREVIEW)
    result, sources, records, skipped = attach_ai(local, AI_DIR)
    save_json_atomic(OUTPUT, result)
    print("Dołączone podglądy AI (dokumenty):", sources)
    print("Rekordy importu z polem aiReview:", records)
    for reason, count in sorted(skipped.items()):
        print(f"Pominięte ({reason}): {count}")
    print("Zapisano:", OUTPUT)
    print("Oryginał case_import_preview.json nie został zmieniony")


if __name__ == "__main__":
    main()

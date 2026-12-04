#!/usr/bin/env python3
"""JARVIS — robocze połączenie danych z OCR i FID.

Wejście:
  document_scan.json       (wynik document_scanner.py)
  cases/fid_scan.json      (wynik fid_scanner.py)
Wyjście:
  case_import_preview.json

Nie zmienia agent.py, plików wejściowych ani istniejących spraw.
Nie wyciąga wniosku DOP z braku chromatogramu i nie zgaduje mas brutto.
"""

import json
from collections import Counter, defaultdict
from pathlib import Path
import re
import unicodedata

DOCUMENTS_FILE = Path("document_scan.json")
FID_FILE = Path("cases/fid_scan.json")
BIOLOGICAL_FILE = Path("cases/biological_scan.json")
OUTPUT_FILE = Path("case_import_preview.json")


def read_json(path):
    if not path.is_file():
        raise FileNotFoundError(
            f"Brak pliku: {path}. Uruchom najpierw odpowiedni skaner."
        )
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def evidence_id(row):
    value = row.get("evidenceNumber")
    if value is None or str(value).strip() == "":
        return None
    return str(value).strip().replace(",", ".")

def build_ocr_context(doc, before=150, after=20000):
    """
    Przygotowuje jeden wspólny fragment OCR obejmujący
    sekcję materiału dowodowego.

    Zachowuje wszystkich kandydatów do późniejszej
    weryfikacji w GUI.
    """

    # Pobieramy oryginalny tekst OCR z dokumentu.
    ocr = doc.get("ocrText") or ""

    # Ujednolicamy znaki końca linii, ale nie usuwamy ich.
    ocr = ocr.replace("\r\n", "\n").replace("\r", "\n").strip()

    # Pobieramy problemy rozpoznane przez skaner.
    candidates = doc.get("reviewCandidates") or []
    warnings = doc.get("warnings") or []

    # Bez ostrzeżeń nie potrzebujemy sekcji weryfikacji.
    if not ocr:
        return []

    # Szukamy początku sekcji materiału dowodowego.
    heading = re.search(
        r"materia[łl]\s+dowodow(?:y|ego)\b|"
        r"materia[łl]\s+do\s+badań|"
        r"material\s+for\s+examination",
        ocr,
        re.IGNORECASE
    )

    # Domyślnie nie zakładamy, że znaleźliśmy sekcję.
    context_found = False
    context = ""
    # Dodatkowy tekst występujący za sekcją dowodów.
    context_after = ""

    if heading:
        # Pobieramy tekst od nagłówka materiału.
        tail = ocr[heading.start():]

        # Szukamy miejsca, w którym wykaz się kończy.
        end_match = re.search(
            r"\bz\s+poważaniem\b|"
            r"\boświadczenie\s+zleceniobiorcy\b|"
            r"\b4\s*\.\s*cena\s+netto\b|"
            r"\bpostanowienie\s+o\s+dopuszczeniu\b",
            tail,
            re.IGNORECASE
        )

        # Jeśli brak wyraźnego końca, ograniczamy zakres.
        length = end_match.start() if end_match else min(
            len(tail), 20000
        )

        if length > len(heading.group(0)):
            start = max(0, heading.start() - before)
            end = heading.start() + length

            context = ocr[start:end].strip()
            context_found = True
            context_after = ocr[end:end + after].strip()

    # Gdy nie znaleziono sekcji, zachowujemy kandydatów,
    # ale nie udajemy, że ustaliliśmy ich pozycję w OCR.
    if not context_found:
        context = "\n\n".join(
            item.get("text", "")
            for item in candidates
            if item.get("text")
        )

    # Jeden rekord dla całej sekcji dokumentu.
    return [{
        "reason": "Weryfikacja materiału dowodowego",
        "context": context,
        "contextAfter": context_after,
        "contextFound": context_found,
        "candidates": candidates,
        "status": "REVIEW"
    }]

def combine(documents, fid):
    if not isinstance(documents, list):
        raise ValueError("document_scan.json musi być listą dokumentów")
    if not isinstance(fid, dict):
        raise ValueError("cases/fid_scan.json musi być obiektem JSON")

    chromatograms = fid.get("chromatograms", [])
    concentrations = fid.get("concentrations", [])
    if not isinstance(chromatograms, list) or not isinstance(concentrations, list):
        raise ValueError("Pola chromatograms i concentrations muszą być listami")

    chrom_by_case = defaultdict(list)
    conc_by_case = defaultdict(list)
    for row in chromatograms:
        chrom_by_case[row.get("caseNumber")].append(row)
    for row in concentrations:
        conc_by_case[row.get("caseNumber")].append(row)

    # Liczymy wystąpienia sygnatur w poprawnie odczytanych dokumentach.
    case_counts = Counter(
        (doc.get("data") or {}).get("caseNumber")
        for doc in documents
        if doc.get("status") == "OK"
        and (doc.get("data") or {}).get("caseNumber")
    )

    # Sygnatury występujące w więcej niż jednym dokumencie
    # wymagają ręcznej identyfikacji przed dopasowaniem FID.
    ambiguous_cases = {
        number
        for number, count in case_counts.items()
        if count > 1
    }

    output_cases = []

    # Dokumenty, dla których OCR nie rozpoznał sygnatury.
    # Zachowujemy je do ręcznej identyfikacji.
    documents_without_case_number = []

    seen = set()
    for doc in documents:
        if doc.get("status") != "OK":
            continue
        extracted = doc.get("data") or {}
        case_number = extracted.get("caseNumber")
        if not case_number:

            # Zachowujemy dokument bez tworzenia fikcyjnej sygnatury.
            documents_without_case_number.append({
                "caseNumber": None,
                "sourceDocument": doc.get("filename"),
                "source": extracted.get("source"),
                "internalNumber": extracted.get("internalNumber"),

                # Zachowujemy wszystkie dane rozpoznane przez skaner.
                "scanData": extracted,

                # Kandydaci i oryginalny fragment OCR do weryfikacji.
                "ocrReview": build_ocr_context(doc),
                "ocrWarnings": doc.get("warnings") or [],
                "sourceOcrText": doc.get("ocrText") or "",

                # Informacja dla przyszłego formularza GUI.
                "fieldIssues": [{
                    "field": "caseNumber",
                    "status": "MISSING",
                    "message": "Nie rozpoznano sygnatury sprawy."
                }],

                # Dokument wymaga ręcznego zatwierdzenia.
                "approved": False
            })

            print(f"UWAGA: dokument bez sygnatury: {doc.get('filename')}")

            # Nie próbujemy automatycznie łączyć go z FID.
            continue

        # Sprawdzamy, czy sygnatura identyfikuje tylko jeden dokument.
        ambiguous = case_number in ambiguous_cases

        # Nie przypisujemy automatycznie FID, jeśli sygnatura
        # występuje w kilku dokumentach.
        charts = [] if ambiguous else chrom_by_case[case_number]
        values = [] if ambiguous else conc_by_case[case_number]

        # W przypadku konfliktu blokujemy pozytywną walidację FID.
        count_matches = (
            not ambiguous and len(charts) == len(values)
        )

        # Sprawdzamy zgodność identyfikatorów chromatogramów
        # i stężeń tylko przy jednoznacznej sygnaturze.
        identifiers_match = (
            not ambiguous
            and Counter(map(evidence_id, charts))
            == Counter(map(evidence_id, values))
        )

        warnings = []
        # Informujemy użytkownika o zablokowanym dopasowaniu.
        if ambiguous:
            warnings.append(
                "FID wymaga ręcznego przypisania — "
                "sygnatura występuje w kilku dokumentach."
            )
        if case_number in seen:
            warnings.append("Powtórzony numer sprawy w dokumentach OCR")
        seen.add(case_number)
        if not count_matches:
            warnings.append("Różna liczba chromatogramów i stężeń")
        if not identifiers_match:
            warnings.append("Niezgodne oznaczenia próbek w FID")

        evidence = []
        for item in extracted.get("evidence", []):
            evidence.append({
                "number": str(item.get("number", "")),
                "description": item.get("description"),
                "grossWeight": None,  # do uzupełnienia ze skanu okładki
                "approved": False,
            })

        # Pobieramy fragmenty OCR wymagające ręcznej weryfikacji.
        candidates = doc.get("reviewCandidates") or []

        # Przygotowujemy listę problemów dla GUI JARVIS-a.
        evidence_issues = []

        # Zgłaszamy problem wyłącznie wtedy, gdy są kandydaci.
        if candidates:
            evidence_issues.append({
                "field": "evidenceFromOcr",
                "status": "REVIEW",
                "message": (
                    f"Fragmenty OCR do weryfikacji: {len(candidates)}. "
                    "Sprawdź numery i opisy dowodów."
                )
            })

        fid_results = []
        for row in values:
            sample = evidence_id(row)
            fid_results.append({
                "evidenceNumber": sample,
                "substance": row.get("substance"),
                "concentrationPercent": row.get("concentrationPercent"),
                "fidIdentifier": row.get("fidIdentifier"),
                "sourceFile": row.get("sourceFile"),
                "needsEvidenceAssignment": sample is None,
                "approved": False,
            })

        output_cases.append({
            "caseNumber": case_number,
            "internalNumber": extracted.get("internalNumber"),
            "source": extracted.get("source"),
            "sourceDocument": doc.get("filename"),
            # Fragmenty OCR przygotowane do weryfikacji w GUI.
            "ocrReview": build_ocr_context(doc),

            # Ostrzeżenia pochodzące z document_scanner.py.
            "ocrWarnings": doc.get("warnings", []),

            # Pełny tekst OCR do ewentualnego podglądu i kopiowania.
            "sourceOcrText": doc.get("ocrText", ""),
            "evidenceFromOcr": evidence,
            # Problemy do ręcznego rozstrzygnięcia w GUI.
            "fieldIssues": evidence_issues,
            # Lista próbek biologicznych — na razie pusta.
            # Ta sama sprawa może zawierać również materiał biologiczny.
            "biologicalSamples": [],
            "fid": {
                "chromatogramCount": len(charts),
                "concentrationCount": len(values),
                "countMatches": count_matches,
                "identifiersMatch": identifiers_match,
                "results": fid_results,
            },
            "warnings": warnings,
            "approved": False,
        })

    unmatched = sorted(
        ((set(chrom_by_case) | set(conc_by_case)) - seen) - {None}
    )
    return {
        "cases": output_cases,
        "fidCasesWithoutDocument": unmatched,
        "documentsWithoutCaseNumber": documents_without_case_number
    }

def prepare_biological_cases(data):
    # Sprawdzamy strukturę danych otrzymanych ze skanera.
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError("Nieprawidłowa struktura biological_scan.json")

    result = []

    for case in data["cases"]:
        # Zachowujemy wszystkie dane rozpoznane przez skaner.
        item = case.copy()

        # Pobieramy numery próbek z dokumentów.
        samples = case.get("sampleIdentifiers") or []
        post_samples = case.get("postSampleIdentifiers") or []

        # Przygotowujemy wspólną strukturę dla spraw biologicznych i mieszanych.
        # Nie przypisujemy automatycznie dowodów rzeczowych.
        item["evidenceFromOcr"] = []

        # Każdą próbkę zapisujemy osobno, zachowując oryginalny numer.
        # Wszystkie próbki wymagają zatwierdzenia w kreatorze.
        item["biologicalSamples"] = [
            {
                "number": sample,
                "approved": False
            }
            for sample in samples
        ]

        # Lista problemów przypisanych do pól formularza.
        issues = []

        # Brak rozpoznanego numeru próbki.
        if not samples:
            issues.append({
                "field": "sampleIdentifiers",
                "status": "MISSING",
                "message": "Nie odczytano numeru próbki. Sprawdź okładkę."
            })

        # Numery występujące w postanowieniu, ale nieprzypisane
        # do rozpoznanych próbek.
        extra = sorted(set(post_samples) - set(samples))

        if samples and extra:
            issues.append({
                "field": "sampleIdentifiers",
                "status": "CONFLICT",
                "message": (
                    "Postanowienie zawiera dodatkowe lub inne numery: "
                    + ", ".join(extra)
                )
            })

        # Analizujemy ostrzeżenia wygenerowane przez skaner biologiczny.
        for warning in case.get("warnings", []):

            # Nie udało się ustalić wariantu badania narkotykowego.
            if "Nie ustalono wariantu procedury narkotykowej" in warning:
                issues.append({
                    "field": "procedureVariant",
                    "status": "MISSING",
                    "message": warning
                })

            # Procedura została rozpoznana tylko na podstawie nazwy pliku.
            # Nie traktujemy jej jako potwierdzonej.
            elif "Wariant narko wywnioskowany tylko z nazwy pliku" in warning:
                issues.append({
                    "field": "procedureVariant",
                    "status": "REVIEW",
                    "message": warning
                })

            # OCR nie rozpoznał rodzaju materiału biologicznego.
            # Sprawa pozostaje w imporcie, ale wymaga ręcznej weryfikacji.
            elif "Nie rozpoznano rodzaju materiału biologicznego" in warning:
                issues.append({
                    "field": "material",  # Pole, którego dotyczy problem.
                    "status": "MISSING",  # Wymagane ręczne uzupełnienie i zatwierdzenie.
                    "message": warning  # Zachowujemy oryginalny komunikat skanera.
                })

        # Informacje dla przyszłego formularza GUI.
        item["fieldIssues"] = issues

        # Każda sprawa wymaga zatwierdzenia przez użytkownika.
        item["approved"] = False

        result.append(item)

    return result

def main():
    preview = combine(read_json(DOCUMENTS_FILE), read_json(FID_FILE))

    # Dołączamy sprawy biologiczne do podglądu importu.
    # Nie przekazujemy ich do FID — to osobna ścieżka.
    preview["biologicalCases"] = prepare_biological_cases(
        read_json(BIOLOGICAL_FILE)
    )

    # Wyświetlamy wykryte problemy z polami biologicznymi.
    for case in preview["biologicalCases"]:
        for issue in case["fieldIssues"]:
            print(f"  [{issue['status']}] {issue['message']}")

    with OUTPUT_FILE.open("w", encoding="utf-8") as stream:
        json.dump(preview, stream, ensure_ascii=False, indent=2)

    for case in preview["cases"]:
        report = case["fid"]
        status = (
            "OK"
            if report["countMatches"] and report["identifiersMatch"]
            else "UWAGA"
        )

        print(
            f"{case['caseNumber']} | "
            f"chromatogramy: {report['chromatogramCount']} | "
            f"stężenia: {report['concentrationCount']} | {status}"
        )

        for warning in case["warnings"]:
            print("  ! " + warning)

    if preview["fidCasesWithoutDocument"]:
        print(
            "FID bez dokumentu OCR:",
            ", ".join(preview["fidCasesWithoutDocument"])
        )

    print(f"\nSprawy: {len(preview['cases'])}. Zapisano: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()


import json
from pathlib import Path
from uuid import uuid4
from copy import deepcopy
import streamlit as st
from st_tui_editor import st_tui_editor

# ---------------------------------------------------------
# Konfiguracja aplikacji
# ---------------------------------------------------------

st.set_page_config(
    page_title="Kreator raportu",
    layout="wide"
)

BASE_DIR = Path("/srv/homelab/report-agent")
CASES_DIR = BASE_DIR / "cases"
CASES_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------
# Funkcje pomocnicze
# ---------------------------------------------------------
def show_ocr_review():
    """Wyświetla podgląd materiału dowodowego z OCR."""

    # Pobieramy aktualnie otwartą sprawę.
    case_path = st.session_state.get("case_file")

    if not case_path or not Path(case_path).is_file():
        return

    # Odczytujemy zapisane dane sprawy.
    case_data = json.loads(
        Path(case_path).read_text(encoding="utf-8")
    )

    # Najpierw sprawdzamy, czy OCR jest już zapisany w sprawie.
    reviews = case_data.get("ocrReview") or []
    warnings = case_data.get("ocrWarnings") or []

    # Starsze sprawy mogą nie mieć jeszcze danych OCR.
    # W takim przypadku szukamy ich w podglądzie importu,
    # wyłącznie po dokładnej nazwie dokumentu źródłowego.
    if not reviews:
        # Odczytujemy wynik importu.
        preview_path = BASE_DIR / "case_import_preview.json"

        if preview_path.is_file():
            preview = json.loads(
                preview_path.read_text(encoding="utf-8")
            )

            # Dopasowujemy sprawę po sygnaturze ORAZ numerze wewnętrznym.
            # Sama sygnatura nie wystarczy — może występować w kilku dokumentach.
            matches = [
                item for item in preview.get("cases", [])
                if item.get("caseNumber") == case_data.get("caseNumber")
                   and item.get("internalNumber") == case_data.get("internalNumber")
            ]

            if len(matches) == 1:
                imported = matches[0]

                # Uzupełniamy zapis sprawy o dane źródłowe.
                for field in (
                        "sourceDocument",
                        "ocrReview",
                        "ocrWarnings",
                        "sourceOcrText",
                ):
                    case_data[field] = imported.get(field)

                # Zapisujemy powiązanie na stałe.
                Path(case_path).write_text(
                    json.dumps(case_data, ensure_ascii=False, indent=2),
                    encoding="utf-8"
                )

                reviews = case_data.get("ocrReview") or []
                warnings = case_data.get("ocrWarnings") or []

            elif len(matches) > 1:
                st.warning(
                    "Kilka dokumentów pasuje do sprawy. "
                    "Nie można jednoznacznie przypisać OCR."
                )

    # Nie wyświetlamy pustego panelu.
    if not reviews:
        st.info("Brak podglądu OCR dla tej sprawy.")
        return

    with st.expander("📄 Dokument źródłowy — materiał dowodowy OCR"):

        # Informacja o ewentualnych problemach.
        for warning in warnings:
            st.warning(warning)

        # Aktualnie mamy jeden zbiorczy kontekst.
        section = reviews[0]

        st.markdown("**Sekcja materiału dowodowego**")

        # Zawijamy długie linie do szerokości dostępnego panelu.
        st.code(
            section.get("context", ""),
            language=None,
            wrap_lines=True
        )

        # Wyświetlamy liczbę kandydatów wymagających kontroli.
        candidates = section.get("candidates") or []

        if candidates:
            st.markdown(
                f"**Niejednoznaczne fragmenty: {len(candidates)}**"
            )

            for index, candidate in enumerate(candidates, 1):
                st.write(
                    f"{index}. {candidate.get('reason', '')}"
                )
                st.code(candidate.get("text", ""), language=None, wrap_lines=True)

        # Tekst po końcu wykazu pokazujemy osobno.
        context_after = section.get("contextAfter", "")

        if context_after:
            with st.expander("Dalsza treść dokumentu"):
                # Dalsza treść dokumentu również z zawijaniem wierszy.
                st.code(
                    context_after,
                    language=None,
                    wrap_lines=True
                )
def update_biological_sample(index, widget_key):
    """Zapisuje numer próbki po zmianie pola w Streamlit."""

    # Pobieramy wartość wpisaną przez użytkownika.
    number = st.session_state[widget_key].strip()

    # Pobieramy próbki aktualnej sprawy.
    samples = st.session_state.setdefault("biological_samples", [])

    if index < len(samples):
        # Aktualizujemy istniejącą próbkę.
        if samples[index].get("number") != number:
            samples[index]["number"] = number
            samples[index]["approved"] = False

    elif index == len(samples) and number:
        # Dodajemy pierwszą próbkę, jeżeli OCR jej nie rozpoznał.
        samples.append({
            "number": number,
            "approved": False
        })

    # Zapisujemy sprawę do JSON.
    # Ostrzeżenia fieldIssues pozostają do osobnej weryfikacji.
    save_case_data()

def save_current_form():
    """Zapisuje wartości widocznego formularza bez zmiany statusu zatwierdzenia."""
    if not st.session_state.get("case_file"):
        return

    step = st.session_state.get("step")
    if step == 1:
        fields = {
            "form_case_number": "case_number",
            "form_internal_number": "internal_number",
            "form_for_whom": "for_whom",
            "form_case_description": "case_description",
            "form_questions": "questions",
        }
        for widget_key, state_key in fields.items():
            if widget_key in st.session_state:
                st.session_state[state_key] = st.session_state[widget_key]
        save_case_data()

    elif step == 2:
        index = st.session_state.get("evidence_index", 0)
        evidence = st.session_state.evidence
        if 0 <= index < len(evidence):
            item = evidence[index]
            number = st.session_state.get(f"evidence_number_{index}")
            category = st.session_state.get(f"evidence_category_{index}")
            description = st.session_state.get(f"evidence_description_{index}")

            if number is not None:
                item["number"] = number
            if category is not None:
                if item.get("category") != category:
                    item.pop("measurement", None)
                    item["approved"] = False
                    clear_measurement_widgets(index)
                item["category"] = category
            if description is not None:
                item["description"] = description
            # Zachowujemy zmianę materiału również przy nawigacji bocznej.
            material = st.session_state.get(f"evidence_material_{index}")

            if material is not None and item.get("materialType", "") != material.strip():
                item["materialType"] = material.strip()
                item["approved"] = False
            save_case_data()

    elif step == 4:
        index = st.session_state.get("measurement_index", 0)
        evidence = st.session_state.evidence
        if 0 <= index < len(evidence):
            item = evidence[index]
            # Pomiary niestandardowe zapisuje osobny formularz.
            # Nie wolno nadpisywać ich danymi standardowych widgetów.
            if item.get("category") == "inne":
                return
            measurement = dict(item.get("measurement", {}))
            if item.get("category") == "krzaki":
                for widget_key, field in (
                    (f"gross_flower_{index}", "grossFlower"),
                    (f"net_stalk_{index}", "netStalk"),
                    (f"net_root_{index}", "netRoot"),
                ):
                    if widget_key in st.session_state:
                        measurement[field] = st.session_state[widget_key]
            else:
                key = f"gross_weight_{index}"
                if key in st.session_state:
                    measurement["grossWeight"] = st.session_state[key]

            key = f"concentration_{index}"
            if key in st.session_state:
                measurement["substanceConcentration"] = st.session_state[key]
            key = f"tested_{index}"
            if key in st.session_state:
                measurement["tested"] = "y" if st.session_state[key] else ""

            # Zmiana zatwierdzonego pomiaru wymaga ponownego zatwierdzenia.
            old_values = {k: v for k, v in item.get("measurement", {}).items()
                          if k != "approved"}
            new_values = {k: v for k, v in measurement.items() if k != "approved"}
            if old_values != new_values:
                measurement["approved"] = False
            item["measurement"] = measurement
            save_case_data()


def clear_measurement_widgets(index):
    """Czyści wyłącznie pola pomiarowe wskazanego dowodu."""
    for prefix in ("gross_flower_", "net_stalk_", "net_root_",
                   "gross_weight_", "concentration_", "tested_"):
        st.session_state.pop(f"{prefix}{index}", None)


def clear_case_widgets():
    """
    Czyści stan pól formularzy dowodów i pomiarów.
    Nie usuwa danych sprawy ani zapisów w JSON.
    """

    prefixes = (
        "form_",
        "evidence_number_",
        "evidence_category_",
        "evidence_description_",
        "gross_flower_",
        "net_stalk_",
        "net_root_",
        "gross_weight_",
        "concentration_",
        "tested_",
        "evidence_material_",
        "jarvis_questions_editor_",
    )

    for key in list(st.session_state.keys()):
        if key.startswith(prefixes):
            del st.session_state[key]

def load_case_data(case_file):
    """
    Wczytuje istniejącą sprawę z JSON
    i odtwarza jej dane w Streamlit.
    """

    case_file = Path(case_file)

    with open(case_file, "r", encoding="utf-8") as f:
        case_data = json.load(f)

    st.session_state.case_id = case_data["caseId"]
    st.session_state.case_file = str(case_file)

    st.session_state.case_number = case_data.get("caseNumber", "")
    st.session_state.internal_number = case_data.get("internalNumber", "")
    st.session_state.for_whom = case_data.get("forWhom", "")
    st.session_state.case_description = case_data.get("case", "")
    # Wczytujemy sformatowany opis.
    # Starsze sprawy nie mają jeszcze pola caseMarkdown,
    # dlatego korzystamy wtedy z dotychczasowego opisu.
    st.session_state.case_markdown = (
            case_data.get("caseMarkdown")
            or case_data.get("case", "")
    )
    st.session_state.questions = case_data.get("questions", "")

    # Odtwarzamy sformatowane pytania.
    # Starsze sprawy korzystają z dotychczasowego pola.
    st.session_state.questions_markdown = (
            case_data.get("questionsMarkdown")
            or case_data.get("questions", "")
    )

    st.session_state.evidence = case_data.get("evidence", [])

    # Próbki biologiczne — niezależne od dowodów rzeczowych.
    st.session_state.biological_samples = case_data.get("biologicalSamples", [])

    # Problemy wykryte przez skanery, przypisane do pól formularza.
    st.session_state.field_issues = case_data.get("fieldIssues", [])

    # Po wczytaniu zaczynamy od przeglądu dowodów.
    progress = case_data.get("progress", {})

    st.session_state.step = progress.get("step", 3)
    st.session_state.evidence_index = progress.get("evidenceIndex", 0)
    st.session_state.measurement_index = progress.get("measurementIndex", 0)
    clear_case_widgets()
    for key in ("form_case_number", "form_internal_number", "form_for_whom",
                "form_case_description", "form_questions"):
        st.session_state.pop(key, None)

def save_case_data():
    """
    Aktualizuje istniejący plik JSON sprawy.

    Zapisuje dane sprawy, dowody i pomiary do istniejącego JSON-a.
    """

    if not st.session_state.get("case_file"):
        return

    case_file = Path(st.session_state.case_file)

    if not case_file.exists():
        return

    with open(case_file, "r", encoding="utf-8") as f:
        case_data = json.load(f)

    case_data["caseNumber"] = st.session_state.get("case_number", "")
    case_data["internalNumber"] = st.session_state.get("internal_number", "")
    case_data["forWhom"] = st.session_state.get("for_whom", "")
    case_data["case"] = st.session_state.get("case_description", "")
    # Przechowujemy sformatowany opis niezależnie
    # od dotychczasowego pola tekstowego.
    case_data["caseMarkdown"] = st.session_state.get(
        "case_markdown", ""
    )
    case_data["questions"] = st.session_state.get("questions", "")
    # Zapisujemy pytania z zachowaniem formatowania.
    case_data["questionsMarkdown"] = st.session_state.get(
        "questions_markdown", ""
    )
    case_data["evidence"] = st.session_state.evidence

    # Zachowujemy próbki i ostrzeżenia przy każdym zapisie sprawy.
    case_data["biologicalSamples"] = st.session_state.get("biological_samples", [])
    case_data["fieldIssues"] = st.session_state.get("field_issues", [])

    with open(case_file, "w", encoding="utf-8") as f:
        json.dump(
            case_data,
            f,
            ensure_ascii=False,
            indent=2
        )

def save_measurement(index, measurement):
    """
    Zapisuje zatwierdzone dane pomiarowe dla konkretnego dowodu.

    Dane trafiają najpierw do stanu aplikacji,
    a następnie cały aktualny stan dowodów zapisujemy
    do pliku case.json.
    """

    st.session_state.evidence[index]["measurement"] = measurement

    save_case_data()

def save_progress():
    """
    Zapisuje aktualny etap kreatora i indeksy dowodów.
    Nie modyfikuje danych merytorycznych sprawy.
    """
    case_file = st.session_state.get("case_file")

    if not case_file:
        return

    case_file = Path(case_file)

    with open(case_file, "r", encoding="utf-8") as f:
        case_data = json.load(f)

    case_data["progress"] = {
        "step": st.session_state.step,
        "evidenceIndex": st.session_state.get("evidence_index", 0),
        "measurementIndex": st.session_state.get("measurement_index", 0),
    }

    with open(case_file, "w", encoding="utf-8") as f:
        json.dump(case_data, f, ensure_ascii=False, indent=2)

def show_sidebar():
    """
    Nawigacja JARVIS-a.

    - Powrót do listy spraw.
    - Wyświetlanie postępu.
    - Przechodzenie do dostępnych etapów.
    - Blokowanie etapów jeszcze niedostępnych.
    """

    current_step = st.session_state.step
    evidence = st.session_state.get("evidence", [])

    has_case = bool(st.session_state.get("case_file"))

    all_evidence_approved = bool(evidence) and all(
        item.get("approved", False)
        for item in evidence
    )

    all_measurements_approved = bool(evidence) and all(
        item.get("measurement", {}).get("approved", False)
        for item in evidence
    )

    steps = [
        (1, "Dane sprawy"),
        (2, "Dowody"),
        (3, "Podsumowanie dowodów"),
        (4, "Dane pomiarowe"),
        (5, "Zdjęcia"),
        (6, "FID"),
        (7, "Podsumowanie"),
        (8, "Raport"),
    ]

    # Dostępność ekranów
    available = {
        1: True,
        2: has_case and bool(evidence),
        3: all_evidence_approved,
        4: all_evidence_approved,
        5: False,
        6: False,
        7: False,
        8: False,
    }

    # Faktycznie ukończone etapy
    completed = {
        1: has_case,
        2: all_evidence_approved,
        3: all_evidence_approved,
        4: all_measurements_approved,
        5: False,
        6: False,
        7: False,
        8: False,
    }

    with st.sidebar:

        if st.button(
            "← Lista spraw",
            key="sidebar_back_to_cases",
            use_container_width=True
        ):
            save_current_form()
            save_progress()

            # Czyścimy stan sesji, nie zapisane pliki JSON.
            for key in list(st.session_state.keys()):
                del st.session_state[key]

            st.rerun()

        st.divider()

        st.subheader("Sprawa")

        case_number = st.session_state.get(
            "case_number", "Nowa sprawa"
        )

        st.write(f"**{case_number}**")
        st.divider()

        for step_number, step_name in steps:

            if step_number == current_step:
                label = f"▶ {step_name} (aktualny)"

            elif completed[step_number]:
                label = f"✓ {step_name}"

            else:
                label = f"○ {step_name}"

            if st.button(
                label,
                key=f"sidebar_step_{step_number}",
                disabled=(
                    not available[step_number]
                    or step_number == current_step
                ),
                use_container_width=True
            ):

                save_current_form()

                if step_number == 2:
                    st.session_state.evidence_index = 0
                    st.session_state.edit_return_to = None
                    st.session_state.edit_from_summary = False

                elif step_number == 4:
                    st.session_state.measurement_index = 0

                if step_number != 2:
                    st.session_state.edit_return_to = None
                st.session_state.step = step_number
                save_progress()
                st.rerun()

        st.divider()

        if st.button(
            "Ignoruj sprawę",
            key="sidebar_ignore_case",
            use_container_width=True
        ):
            st.warning(
                "Sprawa zostanie pominięta. "
                "Pliki źródłowe pozostaną bez zmian."
            )

# ---------------------------------------------------------
# Stan kreatora
# ---------------------------------------------------------

if "step" not in st.session_state:
    st.session_state.step = 1


# Każda rozpoczęta sprawa dostaje własne stałe ID techniczne.
# Nie zmienia się ono po poprawieniu sygnatury.
if "case_id" not in st.session_state:
    st.session_state.case_id = uuid4().hex


# ---------------------------------------------------------
# Testowe dane dowodów
# ---------------------------------------------------------
#
# Później tę listę przygotuje agent na podstawie dokumentów,
# zdjęć i pozostałych źródeł.
# ---------------------------------------------------------

if "evidence" not in st.session_state:
    st.session_state.evidence = [
        {
            "number": "1",
            "category": "susz",
            "description": "susz roślinny w folii plastikowej",
            "approved": False
        },
        {
            "number": "2",
            "category": "amfa",
            "description": "substancja proszkowa",
            "approved": False
        },
        {
            "number": "3",
            "category": "",
            "description": "materiał do identyfikacji",
            "approved": False
        }
    ]


if "evidence_index" not in st.session_state:
    st.session_state.evidence_index = 0


if "measurement_index" not in st.session_state:
    st.session_state.measurement_index = 0

def import_key(case):
    """Tworzy identyfikator dokumentu źródłowego dla importowanej sprawy."""

    if not isinstance(case, dict):
        return None

    # Pobieramy nazwę dokumentu z odpowiedniego skanera.
    name = case.get("sourceDocument") or case.get("document")

    # Alternatywne źródło dla spraw biologicznych.
    if not name:
        files = case.get("sourceFiles") or {}
        name = files.get("docx") or files.get("pdf")

    if not isinstance(name, str) or not name.strip():
        return None

    # Usuwamy ścieżkę i rozszerzenie pliku, ale zachowujemy
    # oryginalną nazwę dokumentu jako podstawę identyfikacji.
    name = Path(name).name.strip()

    if name.lower().endswith((".docx", ".pdf")):
        name = name.rsplit(".", 1)[0]

    # Jeden dokument źródłowy = jeden identyfikator.
    # Nie rozróżniamy skanera rzeczowego i biologicznego.
    # Nazwa pliku jest podstawą identyfikacji, a nie sygnatura sprawy.
    return name.casefold()

# ---------------------------------------------------------
# Wybór zapisanej sprawy
# ---------------------------------------------------------

if "case_file" not in st.session_state:

    st.title("JARVIS — Kreator raportów")

    # ---------------------------------------------------------
    # Propozycje spraw przygotowane przez skanery JARVIS
    # ---------------------------------------------------------

    # Podgląd zawierający wyniki lokalnych skanerów oraz OpenAI.
    ai_preview = BASE_DIR / "case_import_ai_preview.json"

    # Dotychczasowy podgląd pochodzący wyłącznie z lokalnych skanerów.
    local_preview = BASE_DIR / "case_import_preview.json"

    # Preferujemy wynik połączony z AI, jeśli plik istnieje.
    # W przeciwnym razie używamy danych lokalnych.
    preview_file = ai_preview if ai_preview.is_file() else local_preview

    if preview_file.is_file():

        # Wczytujemy wynik importera.
        with preview_file.open("r", encoding="utf-8") as f:
            preview = json.load(f)

        # Zbieramy identyfikatory dokumentów, dla których
        # zostały już utworzone sprawy w kreatorze.
        started_keys = set()

        for case_path in CASES_DIR.glob("*.json"):
            try:
                with case_path.open("r", encoding="utf-8") as f:
                    saved = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue

            # Interesują nas tylko rzeczywiste sprawy utworzone
            # przez kreator na podstawie importera.
            if not isinstance(saved, dict) or not saved.get("caseId"):
                continue

            source = saved.get("importSource")
            key = import_key(source)

            if key:
                started_keys.add(key)

        # Przygotowujemy listę propozycji bez rozpoczętych spraw.
        # Jeden dokument źródłowy = jedna propozycja w GUI.
        merged_candidates = {}

        for kind, group in (
                ("Rzeczowa", preview.get("cases", [])),
                ("Biologiczna", preview.get("biologicalCases", []))
        ):
            for record in group:
                # Identyfikujemy dokument przez nazwę źródłową.
                key = import_key(record)

                # Nie pokazujemy dokumentów, których sprawy już rozpoczęto.
                if key and key in started_keys:
                    continue

                # Nie łączymy dokumentów bez identyfikatora.
                if not key:
                    key = f"unknown:{kind}:{len(merged_candidates)}"

                # Pierwszy rekord dokumentu zachowujemy jako podstawę.
                if key not in merged_candidates:
                    merged = deepcopy(record)

                    # Zachowujemy oryginał do audytu i późniejszej weryfikacji.
                    merged["sourceRecords"] = {kind: deepcopy(record)}
                    merged_candidates[key] = (kind, merged)
                    continue

                # Drugi rekord pochodzi z innego skanera.
                previous_kind, merged = merged_candidates[key]

                # Zachowujemy cały oryginalny rekord drugiego skanera.
                merged["sourceRecords"][kind] = deepcopy(record)

                # Łączymy listy bez usuwania istniejących danych.
                for field in (
                        "biologicalSamples",
                        "sampleIdentifiers",
                        "postSampleIdentifiers",
                        "fieldIssues",
                        "ocrWarnings",
                ):
                    existing = merged.get(field) or []
                    incoming = record.get(field) or []

                    if not isinstance(existing, list) or not isinstance(incoming, list):
                        continue

                    for value in incoming:
                        if value not in existing:
                            existing.append(deepcopy(value))

                    if existing:
                        merged[field] = existing

                # Uzupełniamy brakujące pola, ale nie nadpisujemy
                # rozpoznanych wcześniej wartości.
                for field in (
                        "caseNumber",
                        "internalNumber",
                        "source",
                        "sourceDocument",
                        "sourceFiles",
                        "evidenceFromOcr",
                        "procedureVariant",
                        "ocrReview",
                        "sourceOcrText",
                        "aiReview",
                        "fid",
                ):
                    if merged.get(field) in (None, "", [], {}):
                        value = record.get(field)

                        if value not in (None, "", [], {}):
                            merged[field] = deepcopy(value)

                # Zachowujemy obie wersje sygnatury do kontroli.
                first_number = (
                    merged["sourceRecords"]
                    .get("Rzeczowa", {})
                    .get("caseNumber")
                )
                second_number = record.get("caseNumber")

                if first_number and second_number and first_number != second_number:
                    merged.setdefault("mergeWarnings", []).append(
                        f"Różne zapisy sygnatury: {first_number} / {second_number}"
                    )

                # Sprawdzamy rzeczywistą zawartość połączonego rekordu.
                has_evidence = bool(merged.get("evidenceFromOcr"))

                # Wystarczy obecność próbek lub ich identyfikatorów.
                has_biological = bool(
                    merged.get("biologicalSamples")
                    or merged.get("sampleIdentifiers")
                )

                # Klasyfikujemy według danych, nie liczby skanerów.
                if has_evidence and has_biological:
                    case_kind = "Rzeczowa + Biologiczna"
                elif has_biological:
                    case_kind = "Biologiczna"
                elif has_evidence:
                    case_kind = "Rzeczowa"
                else:
                    # Brak rozpoznanych dowodów nie oznacza,
                    # że dokument rzeczywiście ich nie zawiera.
                    case_kind = "Do weryfikacji"

                merged_candidates[key] = (case_kind, merged)

        # Przygotowujemy listę dla istniejącego selectboxa.
        candidates = list(merged_candidates.values())

        if candidates:
            st.subheader("Sprawy rozpoznane przez JARVIS")


            # Tworzymy etykiety wyświetlane na liście.
            def candidate_label(index):
                # Pobieramy rodzaj sprawy i dane importu.
                kind, case = candidates[index]

                # Odczytujemy nazwę dokumentu źródłowego.
                # Obsługujemy zarówno sprawy rzeczowe, jak i biologiczne.
                filename = (
                        (case.get("sourceFiles") or {}).get("docx")
                        or case.get("sourceDocument")
                        or case.get("document")
                        or "Nieznany dokument"
                )

                # Pobieramy sygnaturę.
                number = case.get("caseNumber") or "Bez sygnatury"

                # Pobieramy numery próbek ze skanera lokalnego.
                samples = case.get("sampleIdentifiers") or []
                sample_text = ", ".join(samples) if samples else "—"

                # Pokazujemy również nazwę dokumentu.
                return (
                    f"{index + 1}. {kind} | {filename} | "
                    f"{number} | próbki: {sample_text}"
                )


            # Wybieramy propozycję, ale jeszcze jej nie importujemy.
            selected = st.selectbox(
                "Wybierz sprawę do podglądu",
                options=range(len(candidates)),
                format_func=candidate_label,
                key="import_candidate"
            )

            kind, selected_case = candidates[selected]

            # Informujemy o różnicach między skanerami.
            for warning in selected_case.get("mergeWarnings", []):
                st.warning(warning)

            # Pobieramy wynik OpenAI przypisany do wybranego dokumentu.
            ai = selected_case.get("aiReview")

            if ai:
                # Wyświetlamy dane AI w osobnym panelu.
                with st.expander("Analiza OpenAI", expanded=True):

                    st.write("**Status AI:**", ai.get("status", "REVIEW"))

                    # Wyświetlamy konflikty między AI i lokalnym skanerem.
                    for conflict in ai.get("conflicts") or []:
                        st.warning(conflict)

                    # Pobieramy informacje rozpoznane przez model.
                    extracted = ai.get("extracted") or {}

                    # Pokazujemy próbki i materiały biologiczne.
                    st.write("**Rozpoznane próbki:**")

                    for sample in extracted.get("samples", []):
                        st.write(
                            f"• {sample.get('identifier')} "
                            f"— {sample.get('material')}"
                        )

                        # Ostrzegamy, jeśli cytat nie został potwierdzony.
                        if not sample.get("quoteVerified"):
                            st.warning("Niepotwierdzony fragment źródłowy próbki")

                    # Pokazujemy rodzaje zleconych badań.
                    st.write("**Zlecone badania:**")

                    for test in extracted.get("requestedTests", []):
                        st.write(f"• {test.get('kind')}")

                        # Każde badanie kontrolujemy osobno.
                        if not test.get("quoteVerified"):
                            st.warning(
                                f"Brak potwierdzenia cytatu: {test.get('kind')}"
                            )

                    # Przypominamy, że AI nie zatwierdza danych.
                    st.info("Dane AI wymagają weryfikacji przed zatwierdzeniem.")

            else:
                # Brak analizy OpenAI nie blokuje lokalnego importu.
                st.info("Brak analizy AI — dostępne dane ze skanerów lokalnych.")

            # Pokazujemy podstawowe informacje do weryfikacji.
            st.write(f"**Rodzaj:** {kind}")
            st.write(
                f"**Dowody rzeczowe:** "
                f"{len(selected_case.get('evidenceFromOcr', []))}"
            )
            st.write(
                f"**Próbki biologiczne:** "
                f"{len(selected_case.get('biologicalSamples', []))}"
            )

            # Liczba problemów do późniejszego pokazania
            # przy odpowiednich polach formularza.
            # Pobieramy problemy wykryte przez importer.
            issues = selected_case.get("fieldIssues", [])

            st.write(f"**Pola wymagające weryfikacji:** {len(issues)}")

            # Pokazujemy próbki także dla dokumentów połączonych.
            if kind in ("Biologiczna", "Rzeczowa + Biologiczna"):

                # Numery próbek zachowujemy w oryginalnym formacie.
                samples = selected_case.get("sampleIdentifiers") or []

                st.text_input(
                    "Numery próbek",
                    value=", ".join(samples),
                    disabled=True,  # Na tym etapie tylko podgląd.
                    key=f"preview_samples_{selected}"
                )

                # Komunikaty dotyczące numerów próbek.
                for issue in issues:
                    if issue.get("field") == "sampleIdentifiers":
                        st.error(f"{issue['status']}: {issue['message']}")

                # Komunikaty dotyczące procedury narkotykowej.
                procedure_issues = [
                    issue for issue in issues
                    if issue.get("field") == "procedureVariant"
                ]

                if procedure_issues:
                    st.write("**Wariant procedury narkotykowej**")

                    for issue in procedure_issues:
                        st.error(f"{issue['status']}: {issue['message']}")

        # Utworzenie sprawy na podstawie propozycji importera.
        if st.button("Rozpocznij sprawę", type="primary", key="start_imported_case"):

            # Odbiorca raportu musi być jednoznacznie ustalony.
            receiver = selected_case.get("source")

            if receiver not in ("BES", "ZLO"):
                st.error("Nie rozpoznano odbiorcy BES/ZLO. Sprawdź dane importu.")

            else:
                # Każdy import tworzy osobną sprawę roboczą.
                case_id = uuid4().hex
                case_file = CASES_DIR / f"{case_id}.json"

                # Przekształcamy dowody rzeczowe na format kreatora.
                # Nie przypisujemy kategorii, jeśli nie została rozpoznana.
                evidence = [
                    {
                        "number": row.get("number") or "",
                        "category": row.get("category") or "",
                        "description": row.get("description") or "",
                        "approved": False
                    }
                    for row in selected_case.get("evidenceFromOcr", [])
                ]

                # Przygotowujemy dane nowej sprawy.
                case_data = {
                    "caseId": case_id,
                    "status": "IN_REVIEW",
                    "caseNumber": selected_case.get("caseNumber") or "",
                    "internalNumber": selected_case.get("internalNumber") or "",
                    "forWhom": receiver,
                    "case": "",
                    "questions": "",
                    "evidence": evidence,

                    # Zachowujemy wszystkie rozpoznane próbki biologiczne.
                    "biologicalSamples": selected_case.get("biologicalSamples", []),

                    # Zachowujemy problemy przypisane do pól.
                    "fieldIssues": selected_case.get("fieldIssues", []),

                    # Oryginalna propozycja pozostaje dostępna do weryfikacji.
                    "importSource": selected_case,

                    # Nową sprawę rozpoczynamy od danych podstawowych.
                    "progress": {
                        "step": 1,
                        "evidenceIndex": 0,
                        "measurementIndex": 0
                    }
                }

                # Zapisujemy nową sprawę, nie modyfikując wyniku importera.
                with case_file.open("w", encoding="utf-8") as f:
                    json.dump(case_data, f, ensure_ascii=False, indent=2)

                # Wczytujemy nową sprawę do aktualnej sesji Streamlit.
                load_case_data(case_file)

                # Otwieramy pierwszy ekran kreatora.
                st.session_state.step = 1
                save_progress()
                st.rerun()

        st.divider()

    st.subheader("Rozpocznij pracę")

    saved_cases = sorted(
        CASES_DIR.glob("*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    if saved_cases:

        case_options = {}

        for case_path in saved_cases:
            try:
                with open(case_path, "r", encoding="utf-8") as f:
                    data = json.load(f)

                # Pomijamy techniczne pliki JSON skanerów.
                # Prawdziwa zapisana sprawa musi posiadać identyfikator caseId.
                if not isinstance(data, dict) or not data.get("caseId"):
                    continue

                # Aktualny kreator wymaga listy dowodów rzeczowych.
                # Przyszłe sprawy biologiczne obsłużymy osobną ścieżką.
                if not isinstance(data.get("evidence"), list):
                    continue

                case_number = data.get("caseNumber", "Bez sygnatury")
                internal_number = data.get("internalNumber", "")

                # Pobieramy oryginalną propozycję, z której utworzono sprawę.
                import_source = data.get("importSource") or {}

                # Szukamy nazwy dokumentu źródłowego.
                source_files = import_source.get("sourceFiles") or {}

                source_name = (
                        import_source.get("sourceDocument")
                        or source_files.get("docx")
                        or import_source.get("document")
                )

                # Oznaczenie dokumentu to np. "BES 26k4" lub "ZLO 26-10-2026-KRO".
                if source_name:
                    filename = Path(source_name).stem
                    parts = filename.split()

                    # Bierzemy dwa pierwsze człony nazwy dokumentu.
                    document_label = " ".join(parts[:2])
                else:
                    # Starsze lub ręcznie utworzone sprawy mogą nie mieć importSource.
                    document_label = "Bez oznaczenia"

                # Pozostałe informacje zapisanej sprawy.
                case_number = data.get("caseNumber") or "Bez sygnatury"
                internal_number = data.get("internalNumber") or "—"

                # Etykieta sprawy widoczna przy wznawianiu pracy.
                label = (
                    f"{document_label} | {case_number} | "
                    f"{internal_number} | {case_path.stem[:8]}"
                )

                case_options[label] = case_path

            except (OSError, json.JSONDecodeError):
                continue

        if case_options:
            selected_case = st.selectbox(
                "Wybierz zapisaną sprawę",
                options=list(case_options.keys())
            )

            if st.button("Wznów sprawę", type="primary"):
                load_case_data(case_options[selected_case])
                st.rerun()

    st.divider()

    if st.button("Nowa sprawa"):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.session_state.case_id = uuid4().hex
        st.session_state.case_file = None
        st.session_state.step = 1
        st.rerun()

    st.stop()

# ---------------------------------------------------------
# Sidebar aktywnej sprawy
# ---------------------------------------------------------

show_sidebar()

# =========================================================
# KROK 1 — DANE SPRAWY
# =========================================================

if st.session_state.step == 1:

    st.subheader("Dane sprawy")

    # Oddzielamy trwałe dane sprawy od tymczasowych kluczy widgetów.
    # Streamlit usuwa klucze niewidocznych widgetów między ekranami.
    defaults = {
        "form_case_number": st.session_state.get("case_number", "4170-0.Ds.985.2025"),
        "form_internal_number": st.session_state.get("internal_number", "0151/CHR/26"),
        "form_for_whom": st.session_state.get("for_whom", "BES"),
        "form_case_description": st.session_state.get("case_description", ""),
        "form_questions": st.session_state.get("questions", ""),
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

    case_number = st.text_input("Sygnatura sprawy", key="form_case_number")
    internal_number = st.text_input("Numer wewnętrzny", key="form_internal_number")
    for_whom = st.selectbox("Odbiorca raportu", ["BES", "ZLO"], key="form_for_whom")

    # Dotychczasowy opis zachowujemy dla zgodności
    # ze starszą strukturą danych sprawy.
    case_description = st.session_state.get("case_description", "")

    st.markdown("**Opis sprawy**")

    # Edytor WYSIWYG zapisujący treść jako Markdown.
    editor_result = st_tui_editor(
        initial_value=st.session_state.get(
            "case_markdown", case_description
        ),
        height="350px",
        initial_edit_type="wysiwyg",
        theme="dark",
        usage_statistics=False,
        key=f"jarvis_case_editor_{st.session_state.case_id}",
    )

    # Komponent zwraca wynik w strukturze:
    # {"content": {"markdown": "..."}}
    content = (
        editor_result.get("content")
        if isinstance(editor_result, dict)
        else None
    )

    # Aktualizujemy stan bez automatycznego zatwierdzania treści.
    if isinstance(content, dict):
        markdown_value = content.get("markdown")

        if isinstance(markdown_value, str):
            st.session_state.case_markdown = markdown_value

    # Umożliwiamy zapis bez przechodzenia do kolejnego ekranu.
    if st.button("Zapisz opis sprawy", key="save_case_markdown"):
        if st.session_state.get("case_file"):
            save_current_form()
            st.success("Sformatowany opis zapisano w JSON sprawy.")
        else:
            st.warning("Najpierw utwórz sprawę, aby zapisać opis.")

    # Zachowujemy dotychczasową treść dla zgodności ze starszymi sprawami.
    questions = st.session_state.get("questions", "")

    st.markdown("**Pytania do biegłego**")

    # Edytor wizualny z obsługą list, pogrubienia i kursywy.
    questions_result = st_tui_editor(
        initial_value=st.session_state.get(
            "questions_markdown", questions
        ),
        height="350px",
        initial_edit_type="wysiwyg",
        theme="dark",
        usage_statistics=False,
        key=f"jarvis_questions_editor_{st.session_state.case_id}",
    )

    # Odczytujemy treść Markdown z odpowiedzi komponentu.
    content = (
        questions_result.get("content")
        if isinstance(questions_result, dict)
        else None
    )

    if isinstance(content, dict):
        markdown_value = content.get("markdown")

        if isinstance(markdown_value, str):
            st.session_state.questions_markdown = markdown_value

    # Umożliwiamy zapis bez opuszczania formularza.
    if st.button("Zapisz pytania", key="save_questions_markdown"):
        if st.session_state.get("case_file"):
            save_current_form()
            st.success("Pytania zapisano w JSON sprawy.")
        else:
            st.warning("Najpierw utwórz sprawę.")

    # ---------------------------------------------------------
    # Próbki biologiczne
    # ---------------------------------------------------------

    samples = st.session_state.get("biological_samples", [])
    issues = st.session_state.get("field_issues", [])

    # ---------------------------------------------------------
    # Weryfikacja rodzaju materiału biologicznego
    # ---------------------------------------------------------

    # Pobieramy problemy dotyczące rodzaju materiału.
    material_issues = [
        issue for issue in issues
        if issue.get("field") == "material"
    ]

    if material_issues:
        st.subheader("Rodzaj materiału biologicznego")

        # Szukamy problemu, który nie został jeszcze zatwierdzony.
        unresolved = [
            issue for issue in material_issues
            if issue.get("status") != "RESOLVED"
        ]

        if unresolved:
            for issue in unresolved:
                st.error(issue.get("message", "Nie rozpoznano materiału"))

            # Użytkownik musi świadomie wybrać rodzaj materiału.
            selected_material = st.selectbox(
                "Wybierz materiał",
                [
                    "— wybierz —",
                    "krew",
                    "mocz",
                    "osocze",
                    "surowica",
                    "ciałko szkliste",
                    "tkanka",
                    "mięsień"
                ],
                key=f"material_select_{st.session_state.case_id}"
            )

            if st.button(
                    "Zatwierdź materiał",
                    disabled=selected_material == "— wybierz —",
                    key="approve_material"
            ):
                case_file = st.session_state.get("case_file")

                if not case_file:
                    st.error("Najpierw zapisz sprawę.")
                else:
                    # Wczytujemy aktualny JSON sprawy.
                    with open(case_file, "r", encoding="utf-8") as f:
                        case_data = json.load(f)

                    # Zachowujemy strukturę listy stosowaną przez skaner.
                    case_data["material"] = [selected_material]

                    # Zatwierdzamy pole, ale nie usuwamy historii problemu.
                    for issue in unresolved:
                        issue["status"] = "RESOLVED"
                        issue["resolvedValue"] = selected_material
                        issue["resolutionSource"] = "manual"

                    # Aktualizujemy stan ostrzeżeń.
                    case_data["fieldIssues"] = issues
                    st.session_state.field_issues = issues

                    # Zapisujemy zatwierdzenie bez utraty pozostałych pól.
                    with open(case_file, "w", encoding="utf-8") as f:
                        json.dump(case_data, f, ensure_ascii=False, indent=2)

                    st.rerun()

        else:
            # Wyświetlamy wcześniej potwierdzoną wartość.
            confirmed = material_issues[0].get("resolvedValue", "")
            st.success(f"Materiał zatwierdzony: {confirmed}")

    sample_issues = [
        issue for issue in issues
        if issue.get("field") == "sampleIdentifiers"
    ]

    # Pokazujemy sekcję tylko dla spraw z próbkami biologicznymi
    # albo z nierozpoznanym numerem próbki.
    if samples or sample_issues:

        st.subheader("Próbki biologiczne")

        # Przy braku rozpoznanych próbek pokazujemy jedno puste pole.
        for index in range(max(len(samples), 1)):

            number = samples[index].get("number", "") if index < len(samples) else ""

            # Unikalny klucz przypisany do sprawy i próbki.
            widget_key = f"biological_sample_{st.session_state.case_id}_{index}"

            # Wartość początkowa z danych importera.
            if widget_key not in st.session_state:
                st.session_state[widget_key] = number

            # Edytowalne pole numeru próbki.
            st.text_input(
                f"Numer próbki {index + 1}",
                key=widget_key,
                on_change=update_biological_sample,
                args=(index, widget_key)
            )

        # Problemy wyświetlamy bezpośrednio pod polami próbek.
        for issue in sample_issues:
            st.error(
                f"{issue.get('status', 'REVIEW')}: "
                f"{issue.get('message', 'Wymagana weryfikacja')}"
            )

    # ---------------------------------------------------------
    # Ręczne dodawanie dowodów rzeczowych
    # ---------------------------------------------------------

    with st.expander("➕ Dodaj dowód rzeczowy ręcznie"):

        # Formularz grupuje pola i zapisuje je dopiero po zatwierdzeniu.
        with st.form("manual_evidence_form", clear_on_submit=True):

            manual_number = st.text_input("Numer dowodu")

            # Dowód może mieć dowolny rodzaj materiału.
            # Nie wymuszamy kategorii susz/amfa/dop.
            manual_material = st.text_input(
                "Rodzaj materiału",
                placeholder="Np. popłuczyny, tabletki"
            )

            manual_description = st.text_area(
                "Opis dowodu",
                height=120
            )

            submitted = st.form_submit_button(
                "Dodaj dowód",
                type="primary"
            )

        if submitted:

            # Wymagamy wcześniejszego utworzenia sprawy.
            if not st.session_state.get("case_file"):
                st.error("Najpierw utwórz i zapisz sprawę.")

            elif not manual_number.strip():
                st.error("Podaj numer dowodu.")

            else:
                evidence = st.session_state.setdefault("evidence", [])

                # Nie dopuszczamy przypadkowego powtórzenia numeru.
                duplicate = any(
                    str(item.get("number", "")).strip() == manual_number.strip()
                    for item in evidence
                )

                if duplicate:
                    st.warning("Dowód o tym numerze już istnieje.")

                else:
                    # Nowy dowód pozostaje niezatwierdzony.
                    evidence.append({
                        "number": manual_number.strip(),
                        "category": "",
                        "materialType": manual_material.strip(),
                        "description": manual_description.strip(),
                        "source": "manual",
                        "approved": False
                    })

                    # Zapisujemy bieżące dane formularza i listę
                    # dowodów do istniejącego JSON-a sprawy.
                    save_current_form()

                    st.success(
                        f"Dodano dowód nr {manual_number.strip()}. "
                        "Wymaga weryfikacji."
                    )

    st.divider()

    # Na pierwszym ekranie nie ma dokąd się cofnąć.
    col_back, col_next = st.columns([1, 1])

    with col_back:
        st.button(
            "← Wstecz",
            disabled=True,
            use_container_width=True,
            key="step1_back"
        )

    with col_next:
        if st.button(
            "Dalej →",
            use_container_width=True,
            key="step1_next"
        ):

            # Zapamiętujemy zaakceptowane dane.
            st.session_state.case_number = case_number
            st.session_state.internal_number = internal_number
            st.session_state.for_whom = for_whom
            st.session_state.case_description = case_description
            st.session_state.questions = questions

            # Sprawdzamy, czy edytujemy istniejącą sprawę.
            existing_file = st.session_state.get("case_file")

            if existing_file:
                # Aktualizujemy istniejącą sprawę.
                # Zachowujemy dowody, pomiary i pozostałe dane.
                case_file = Path(existing_file)

                with open(case_file, "r", encoding="utf-8") as f:
                    case_data = json.load(f)

            else:
                # Tworzymy nową sprawę.
                case_file = CASES_DIR / f"{st.session_state.case_id}.json"

                case_data = {
                    "caseId": st.session_state.case_id,
                    "status": "IN_REVIEW",
                    "evidence": st.session_state.evidence
                }

            # Aktualizujemy tylko dane podstawowe.
            case_data["caseNumber"] = case_number
            case_data["internalNumber"] = internal_number
            case_data["forWhom"] = for_whom
            case_data["case"] = case_description
            # Zapis pytań sformatowanych przy przejściu dalej.
            case_data["questionsMarkdown"] = st.session_state.get(
                "questions_markdown", ""
            )

            # Zapisujemy sformatowaną treść także przy przejściu dalej.
            case_data["caseMarkdown"] = st.session_state.get(
                "case_markdown", ""
            )

            with open(case_file, "w", encoding="utf-8") as f:
                json.dump(
                    case_data,
                    f,
                    ensure_ascii=False,
                    indent=2
                )

            st.session_state.case_file = str(case_file)

            # Pierwszy dowód.
            st.session_state.evidence_index = 0

            # Do istniejącego formularza dowodów przechodzimy
            # wyłącznie wtedy, gdy sprawa ma dowody rzeczowe.
            if st.session_state.evidence:
                st.session_state.step = 2
                save_progress()
                st.rerun()
            else:
                # Sprawa biologiczna pozostaje na ekranie danych sprawy,
                # dopóki nie dodamy formularza próbek biologicznych.
                save_progress()
                st.warning("Dane sprawy zapisano. Formularz próbek biologicznych przygotujemy w następnym kroku.")


# =========================================================
# KROK 2 — DOWODY RZECZOWE
# =========================================================

elif st.session_state.step == 2:

    st.subheader("Dowody rzeczowe")

    show_ocr_review()

    # Pobieramy dowody rzeczowe i aktualny indeks.
    evidence = st.session_state.evidence
    index = st.session_state.evidence_index

    # Nie pozwalamy otworzyć formularza dowodów,
    # jeżeli sprawa nie posiada dowodów rzeczowych.
    if not evidence:
        st.warning(
            "Ta sprawa nie zawiera dowodów rzeczowych. "
            "Formularz próbek biologicznych nie jest jeszcze dostępny."
        )
        st.stop()

    # Zabezpieczamy się przed indeksem spoza listy dowodów.
    if not 0 <= index < len(evidence):
        st.error(
            f"Nieprawidłowy indeks dowodu: {index}. "
            "Sprawdź zapisany stan sprawy."
        )
        st.stop()

    # Dopiero po sprawdzeniu odczytujemy wybrany dowód.
    item = evidence[index]

    # -----------------------------------------------------
    # Dane sprawy — tylko do podglądu
    # -----------------------------------------------------

    with st.expander(
        "Dane sprawy",
        expanded=False
    ):

        st.write(
            f"**Sygnatura:** "
            f"{st.session_state.case_number}"
        )

        st.write(
            f"**Numer wewnętrzny:** "
            f"{st.session_state.internal_number}"
        )

        st.write(
            f"**Odbiorca raportu:** "
            f"{st.session_state.for_whom}"
        )

        st.write("**Opis sprawy:**")

        st.write(
            st.session_state.case_description
            if st.session_state.case_description
            else "—"
        )

        st.write("**Pytania:**")

        st.write(
            st.session_state.questions
            if st.session_state.questions
            else "—"
        )

    st.divider()

    # -----------------------------------------------------
    # Aktualny dowód
    # -----------------------------------------------------

    approved_count = sum(
        1
        for evidence_item in evidence
        if evidence_item["approved"]
    )

    st.write(
        f"**Dowód {index + 1} z {len(evidence)}** "
        f"— zatwierdzono "
        f"{approved_count}/{len(evidence)}"
    )

    number = st.text_input(
        "Numer dowodu",
        value=item["number"],
        key=f"evidence_number_{index}"
    )

    category_options = [
        "",
        "susz",
        "hasz",
        "krzaki",
        "amfa",
        "dop",
        "mdma",
        "flaszki",
        "burn",
        "proch",
        "inne"
    ]

    current_category = (
        item["category"]
        if item["category"] in category_options
        else ""
    )

    category = st.selectbox(
        "Kategoria",
        category_options,
        index=category_options.index(
            current_category
        ),
        key=f"evidence_category_{index}"
    )

    # Dla kategorii "inne" oraz dowodów dodanych ręcznie
    # wyświetlamy dodatkowe pole rodzaju materiału.
    if category == "inne" or item.get("source") == "manual":

        material_type = st.text_input(
            "Rodzaj materiału",
            value=item.get("materialType", ""),
            placeholder="Np. popłuczyny, tabletki, płyn",
            key=f"evidence_material_{index}"
        )

    else:
        # Dla standardowych dowodów nie pokazujemy
        # dodatkowego pola, ale zachowujemy dotychczasową wartość.
        material_type = item.get("materialType", "")

    description = st.text_area(
        "Opis dowodu",
        value=item["description"],
        height=120,
        key=f"evidence_description_{index}"
    )

    if item["approved"]:
        st.success(
            "Ten dowód został zatwierdzony."
        )

    st.divider()

    # -----------------------------------------------------
    # Nawigacja
    # -----------------------------------------------------

    col_back, col_next = st.columns([1, 1])

    with col_back:

        if st.button(
            "← Wstecz",
            use_container_width=True,
            key="step2_back"
        ):

            save_current_form()

            # Jeżeli weszliśmy tutaj z podsumowania
            # przez "Edytuj", wracamy do podsumowania.
            if st.session_state.get(
                "edit_from_summary",
                False
            ):
                st.session_state.edit_from_summary = False
                st.session_state.step = 3

            # Poprzedni dowód.
            elif index > 0:
                st.session_state.evidence_index -= 1

            # Pierwszy dowód -> dane sprawy.
            else:
                st.session_state.step = 1

            save_progress()
            st.rerun()

    with col_next:

        if st.button(
            "Dalej →",
            use_container_width=True,
            key="step2_next"
        ):

            # Jeśli zmieniono kategorię, dotychczasowe pomiary
            # mogą nie odpowiadać nowemu rodzajowi dowodu.
            if item["category"] != category:
                item.pop("measurement", None)
                clear_measurement_widgets(index)

            # Zapisujemy zaakceptowane dane dowodu.
            item["number"] = number
            item["category"] = category
            item["description"] = description
            # Zachowujemy nazwę nietypowego materiału w JSON-ie.
            item["materialType"] = material_type.strip()
            item["approved"] = True

            # Aktualizujemy JSON.
            save_case_data()

            # Jeżeli weszliśmy do edycji z innego ekranu,
            # po zapisaniu wracamy dokładnie tam, skąd przyszliśmy.
            edit_return_to = st.session_state.get(
                "edit_return_to"
            )

            if edit_return_to == "summary":

                st.session_state.edit_return_to = None
                st.session_state.step = 3

            elif edit_return_to == "measurements":

                st.session_state.edit_return_to = None

                # Wracamy do tego samego dowodu
                # na ekranie danych pomiarowych.
                st.session_state.measurement_index = index
                st.session_state.step = 4

            elif index < len(evidence) - 1:

                st.session_state.evidence_index += 1

            else:

                st.session_state.step = 3

            save_progress()
            st.rerun()


# =========================================================
# KROK 3 — PODSUMOWANIE DOWODÓW
# =========================================================

elif st.session_state.step == 3:

    st.subheader("Podsumowanie dowodów")

    evidence = st.session_state.evidence

    approved_count = sum(
        1
        for item in evidence
        if item["approved"]
    )

    st.write(
        f"Zatwierdzono **{approved_count} "
        f"z {len(evidence)}** dowodów."
    )

    st.divider()

    # -----------------------------------------------------
    # Lista dowodów
    # -----------------------------------------------------

    for index, item in enumerate(evidence):

        status = (
            "✓"
            if item["approved"]
            else "⚠"
        )

        col_info, col_edit = st.columns(
            [5, 1]
        )

        with col_info:

            st.write(
                f"**{status} Dowód {item['number']}** — "
                f"{item['category'] if item['category'] else 'brak kategorii'}"
            )

            st.caption(item["description"])

        with col_edit:

            if st.button(
                "Edytuj",
                key=f"edit_evidence_{index}",
                use_container_width=True
            ):
                # Po edycji wracamy do podsumowania dowodów.
                st.session_state.edit_return_to = "summary"

                st.session_state.evidence_index = index
                st.session_state.step = 2

                save_progress()
                st.rerun()

    st.divider()

    # -----------------------------------------------------
    # Nawigacja
    # -----------------------------------------------------

    col_back, col_next = st.columns([1, 1])

    with col_back:

        if st.button(
            "← Wstecz",
            use_container_width=True,
            key="step3_back"
        ):

            # Wracamy do ostatniego dowodu.
            st.session_state.evidence_index = (
                len(evidence) - 1
            )

            st.session_state.step = 2
            save_progress()
            st.rerun()

    with col_next:

        if st.button(
            "Dalej →",
            use_container_width=True,
            key="step3_next"
        ):

            all_approved = all(
                item["approved"]
                for item in evidence
            )

            if all_approved:

                # Dane pomiarowe zaczynamy
                # od pierwszego dowodu.
                st.session_state.measurement_index = 0

                st.session_state.step = 4
                save_progress()
                st.rerun()

            else:

                st.error(
                    "Nie wszystkie dowody "
                    "zostały zatwierdzone."
                )


# =========================================================
# KROK 4 — DANE POMIAROWE
# =========================================================

elif st.session_state.step == 4:

    st.subheader("Dane pomiarowe")

    evidence = st.session_state.evidence
    index = st.session_state.measurement_index
    item = evidence[index]

    # ---------------------------------------------------------
    # Nietypowe dowody — bez automatycznego formularza pomiarów
    # ---------------------------------------------------------

    # ---------------------------------------------------------
    # Nietypowe dowody — indywidualne parametry pomiarowe
    # ---------------------------------------------------------

    if item.get("category") == "inne":

        st.info("Indywidualne dane pomiarowe")

        st.write("**Numer dowodu:**", item.get("number", "—"))
        st.write("**Materiał:**", item.get("materialType") or "—")
        st.write("**Opis:**", item.get("description") or "—")

        # Wczytujemy wcześniej zapisane pomiary danego dowodu.
        previous = item.get("measurement") or {}

        # Przygotowujemy tabelę wartości do edycji.
        rows = previous.get("customParameters") or [
            {"parametr": "", "wartosc": "", "jednostka": ""}
        ]

        with st.form(f"custom_measurement_form_{index}"):

            st.markdown("**Parametry badania**")

            # Użytkownik może dodawać i usuwać dowolne wiersze.
            edited = st.data_editor(
                rows,
                num_rows="dynamic",
                hide_index=True,
                use_container_width=True,
                column_config={
                    "parametr": st.column_config.TextColumn(
                        "Parametr", required=True
                    ),
                    "wartosc": st.column_config.TextColumn(
                        "Wartość", required=True
                    ),
                    "jednostka": st.column_config.TextColumn(
                        "Jednostka"
                    ),
                },
                key=f"custom_parameters_{index}"
            )

            # Dodatkowy opis pozwala zapisać wyniki jakościowe.
            notes = st.text_area(
                "Uwagi / interpretacja wyników",
                value=previous.get("notes", ""),
                height=130
            )

            # Zatwierdzenie musi być świadomą decyzją użytkownika.
            confirmed = st.checkbox(
                "Potwierdzam poprawność wprowadzonych danych"
            )

            submitted = st.form_submit_button(
                "Zapisz i zatwierdź pomiary",
                type="primary"
            )

        if submitted:

            parameters = []
            incomplete = False

            # Usuwamy wyłącznie całkowicie puste wiersze.
            for row in edited:
                name = str(row.get("parametr") or "").strip()
                value = str(row.get("wartosc") or "").strip()
                unit = str(row.get("jednostka") or "").strip()

                if not name and not value and not unit:
                    continue

                # Nie zapisujemy parametrów bez nazwy lub wartości.
                if not name or not value:
                    incomplete = True
                    continue

                parameters.append({
                    "parametr": name,
                    "wartosc": value,
                    "jednostka": unit
                })

            if incomplete:
                st.error("Uzupełnij nazwę i wartość każdego parametru.")

            elif not parameters and not notes.strip():
                st.error("Wprowadź przynajmniej jeden wynik lub opis.")

            elif not confirmed:
                st.warning("Potwierdź poprawność danych.")

            else:
                # Zapisujemy indywidualne pomiary.
                # Nie przypisujemy im standardowego schematu.
                measurement = {
                    "mode": "custom",
                    "customParameters": parameters,
                    "notes": notes.strip(),
                    "approved": True
                }

                # Istniejąca funkcja zapisuje dane w JSON sprawy.
                save_measurement(index, measurement)

                # Przechodzimy do kolejnego dowodu, jeżeli istnieje.
                if index < len(evidence) - 1:
                    st.session_state.measurement_index += 1
                    save_progress()
                    st.rerun()
                else:
                    st.success("Zapisano ostatni dowód.")

        # Powrót do edycji dowodu.
        if st.button("← Edytuj dowód", key=f"custom_back_{index}"):
            st.session_state.evidence_index = index
            st.session_state.step = 2
            save_progress()
            st.rerun()

        # Nie pokazujemy standardowego formularza.
        st.stop()

    # Brak kategorii nadal blokuje zatwierdzenie pomiarów.
    if not item.get("category"):
        st.warning("Najpierw wybierz kategorię dowodu.")
        if st.button("← Edytuj dowód", key=f"missing_category_{index}"):
            st.session_state.evidence_index = index
            st.session_state.step = 2
            save_progress()
            st.rerun()
        st.stop()

    # Pobieramy wcześniej zapisane dane pomiarowe.
    # Przy pierwszej wizycie na tym dowodzie będzie to pusty słownik
    measurement = item.get("measurement", {})

    # Informacje o aktualnym dowodzie oraz możliwość
    # poprawienia jego danych bez wychodzenia z tego etapu.
    col_info, col_edit = st.columns([5, 1])

    # -----------------------------------------------------
    # Podsumowanie aktualnego dowodu
    # -----------------------------------------------------
    #
    # Pokazujemy dane zatwierdzone na wcześniejszym etapie.
    # Dzięki temu przed wpisaniem pomiarów użytkownik
    # ponownie weryfikuje, którego dowodu dotyczą dane.
    # -----------------------------------------------------

    st.write(
        f"**Dowód {index + 1} z {len(evidence)}**"
    )

    with st.container(border=True):

        col_info, col_edit = st.columns([5, 1])

        with col_info:
            st.write(
                f"**Numer dowodu:** {item['number']}"
            )

            st.write(
                f"**Kategoria:** "
                f"{item['category'] if item['category'] else 'brak kategorii'}"
            )

            st.write("**Opis dowodu:**")

            st.write(
                item["description"]
                if item["description"]
                else "—"
            )

        with col_edit:
            if st.button(
                    "Edytuj dowód",
                    key=f"edit_evidence_from_measurement_{index}",
                    use_container_width=True
            ):
                # Zapamiętujemy, że po edycji mamy wrócić
                # do danych pomiarowych tego samego dowodu.
                save_current_form()
                st.session_state.edit_return_to = "measurements"

                st.session_state.evidence_index = index
                st.session_state.step = 2

                save_progress()
                st.rerun()

    st.divider()

    # -----------------------------------------------------
    # KRZAKI -> docelowo arkusz genBushes
    # -----------------------------------------------------

    if item["category"] == "krzaki":

        gross_flower = st.number_input(
            "grossFlower",
            min_value=0.0,
            value=float(measurement.get("grossFlower", 0.0)),
            step=0.01,
            key=f"gross_flower_{index}"
        )

        net_stalk = st.number_input(
            "netStalk",
            min_value=0.0,
            value=float(measurement.get("netStalk", 0.0)),
            step=0.01,
            key=f"net_stalk_{index}"
        )

        net_root = st.number_input(
            "netRoot",
            min_value=0.0,
            value=float(measurement.get("netRoot", 0.0)),
            step=0.01,
            key=f"net_root_{index}"
        )

    # -----------------------------------------------------
    # Pozostałe kategorie -> docelowo arkusz generator
    # -----------------------------------------------------

    else:

        gross_weight = st.number_input(
            "grossWeight",
            min_value=0.0,
            value=float(measurement.get("grossWeight", 0.0)),
            step=0.01,
            key=f"gross_weight_{index}"
        )

    # -----------------------------------------------------
    # Dane wspólne
    # -----------------------------------------------------

    substance_concentration = st.number_input(
        "Stężenie",
        min_value=0.0,
        value=float(measurement.get("substanceConcentration", 0.0)),
        step=0.01,
        key=f"concentration_{index}"
    )

    # Domyślnie dowód jest badany.
    tested_checked = st.checkbox(
        "Badany",
        value=(
            measurement.get("tested") == "y"
            if measurement
            else True
        ),
        key=f"tested_{index}"
    )

    # Dokładny format wymagany później przez Excel:
    # zaznaczony   -> "y"
    # odznaczony   -> pusta komórka
    tested = "y" if tested_checked else ""

    st.divider()

    # -----------------------------------------------------
    # Nawigacja
    # -----------------------------------------------------

    col_back, col_next = st.columns([1, 1])

    with col_back:

        if st.button(
            "← Wstecz",
            use_container_width=True,
            key="step4_back"
        ):

            save_current_form()

            # Poprzedni dowód pomiarowy.
            if index > 0:
                st.session_state.measurement_index -= 1

            # Pierwszy dowód -> podsumowanie dowodów.
            else:
                st.session_state.step = 3

            save_progress()
            st.rerun()

    with col_next:

        if st.button(
                "Dalej →",
                use_container_width=True,
                key="step4_next"
        ):

            # -------------------------------------------------
            # Budujemy dane pomiarowe zależnie od kategorii.
            # -------------------------------------------------

            if item["category"] == "krzaki":

                measurement = {
                    "grossFlower": gross_flower,
                    "netStalk": net_stalk,
                    "netRoot": net_root,
                    "substanceConcentration": substance_concentration,
                    "tested": tested,
                    "approved": True
                }

            else:

                measurement = {
                    "grossWeight": gross_weight,
                    "substanceConcentration": substance_concentration,
                    "tested": tested,
                    "approved": True
                }

            # Zapisujemy pomiary do konkretnego dowodu
            # oraz aktualizujemy case.json.
            save_measurement(
                index,
                measurement
            )

            # -------------------------------------------------
            # Nawigacja
            # -------------------------------------------------

            if index < len(evidence) - 1:

                st.session_state.measurement_index += 1
                save_progress()
                st.rerun()

            else:

                save_progress()
                st.success(
                    "Wszystkie dane pomiarowe zostały zatwierdzone."
                )

#!/usr/bin/env python3
"""JARVIS: sterowanie lokalnym importem i opcjonalną analizą OpenAI.

Domyślnie: plan (bez uruchamiania poleceń, bez API, bez zapisu).
Przykłady:
  ./venv/bin/python jarvis_pipeline.py
  ./venv/bin/python jarvis_pipeline.py --run --with-ai --limit 1 --match 'BES 26k1'
  ./venv/bin/python jarvis_pipeline.py --run --refresh-local --with-ai --limit 3

Istotne zasady:
- Dane lokalne i FID zawsze są podstawą. AI jest wyłącznie warstwą propozycji.
- Przy awarii API kontynuujemy tworzenie podglądu na podstawie lokalnych danych.
- Błąd skanera/importera lokalnego zatrzymuje proces (nie używamy starego JSON).
- Nie modyfikujemy istniejących skryptów ani zatwierdzonych spraw.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path


# Skrypty lokalne uruchamiamy w tej kolejności.
LOCAL_STEPS = (
    "document_scanner.py",
    "biological_scanner.py",
    "fid_scanner.py",
    "case_importer.py",
)
AI_BATCH = "ai_batch_runner.py"
AI_BRIDGE = "ai_import_bridge.py"
LOCAL_PREVIEW = Path("case_import_preview.json")
AI_PREVIEW = Path("case_import_ai_preview.json")


def run_command(command: list[str], description: str) -> bool:
    """Wykonuje polecenie bez powłoki; zwraca True tylko przy kodzie wyjścia 0."""
    print(f"\n[START] {description}", flush=True)
    completed = subprocess.run(command, check=False)
    print(f"[{'OK' if completed.returncode == 0 else 'BŁĄD'}] "
          f"{description}; kod={completed.returncode}", flush=True)
    return completed.returncode == 0


def valid_local_preview() -> bool:
    """Odróżnia podstawowy, poprawny podgląd od brakującego/uszkodzonego JSON."""
    try:
        data = json.loads(LOCAL_PREVIEW.read_text(encoding="utf-8"))
        return (isinstance(data, dict)
                and isinstance(data.get("cases"), list)
                and isinstance(data.get("biologicalCases"), list))
    except (OSError, ValueError, TypeError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true",
                        help="Wykonaj plan; bez tej flagi tylko DRY-RUN")
    parser.add_argument("--refresh-local", action="store_true",
                        help="Ponownie wykonaj skanery i importer lokalny")
    parser.add_argument("--with-ai", action="store_true",
                        help="Uruchom opcjonalną analizę OpenAI (wymaga --run)")
    parser.add_argument("--limit", type=int, default=3,
                        help="Maksymalna liczba nowych analiz API (domyślnie 3)")
    parser.add_argument("--match", default="",
                        help="Filtr nazwy dokumentu dla analizy AI")
    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit musi być >= 1")

    # Wykorzystujemy ten sam interpreter co środowisko JARVIS-a (venv).
    python = sys.executable
    steps = list(LOCAL_STEPS) if args.refresh_local else []
    ai_command = [python, AI_BATCH, "--run", "--limit", str(args.limit)]
    if args.match:
        ai_command += ["--match", args.match]

    print("=== JARVIS PIPELINE: " + ("RUN" if args.run else "DRY-RUN") + " ===")
    print("Lokalne skanery:", "odświeżenie" if args.refresh_local else "użyj istniejącego importu")
    print("AI:", "włączone" if args.with_ai else "wyłączone")
    print("Limit nowych analiz AI:", args.limit)
    print("Filtr AI:", args.match or "brak")
    print("Plan:", ", ".join(steps + ([AI_BATCH] if args.with_ai else [])
                               + [AI_BRIDGE]) or "brak")

    # Bez --run niczego nie zapisujemy i nie wysyłamy do API.
    if not args.run:
        print("[DRY-RUN] Brak wywołań skryptów, API i zmian plików.")
        return 0

    # Nie uruchamiamy procesu, jeśli brakuje któregoś niezbędnego skryptu.
    required = steps + [AI_BRIDGE] + ([AI_BATCH] if args.with_ai else [])
    missing = [name for name in required if not Path(name).is_file()]
    if missing:
        print("[STOP] Brak skryptów:", ", ".join(missing))
        return 2

    # Skanery lokalne są podstawą: ich awaria to STOP, nie pozorny sukces.
    for script in steps:
        if not run_command([python, script], script):
            print("[STOP] Import lokalny nie został poprawnie odświeżony.")
            return 2

    if not valid_local_preview():
        print("[STOP] Brak poprawnego case_import_preview.json. "
              "Nie uruchamiam AI ani mostu na niepewnych danych.")
        return 2

    # API jest opcjonalne. Jego awaria nie blokuje zbudowanego importu lokalnego.
    api_failed = False
    if args.with_ai and not run_command(ai_command, "Analiza OpenAI (opcjonalna)"):
        api_failed = True
        print("[FALLBACK_LOCAL] API nie dostarczyło pełnej serii. "
              "Zachowujemy lokalne skany i dotychczasowe poprawne wyniki AI.")

    # Most zawsze pracuje na istniejącym lokalnym podglądzie i aktualnym cache AI.
    if not run_command([python, AI_BRIDGE], "Połączenie wyników lokalnych i AI"):
        print("[STOP] Nie udało się odświeżyć podglądu AI. "
              "Lokalny podgląd pozostaje dostępny:", LOCAL_PREVIEW)
        return 2

    print("\n=== PODSUMOWANIE ===")
    print("Podgląd lokalny:", LOCAL_PREVIEW)
    print("Podgląd łączony:", AI_PREVIEW)
    print("Stan API:", "FALLBACK_LOCAL" if api_failed else
          ("OK" if args.with_ai else "pominięte"))
    print("Zatwierdzenia spraw: bez zmian")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

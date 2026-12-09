
import streamlit as st
from st_tui_editor import st_tui_editor

# Konfiguracja osobnej strony testowej.
st.set_page_config(page_title="JARVIS - edytor", layout="wide")

st.title("JARVIS — test edytora opisu sprawy")

# Przykładowa treść bez rzeczywistych danych osobowych.
initial_text = """W sprawie dotyczącej **podejrzenia popełnienia czynu**.

## Pytania do biegłego

1. Czy w próbce stwierdzono obecność alkoholu?
2. Jakie było jego stężenie?

*Treść wymaga weryfikacji.*
"""

# Edytor uruchamiamy w trybie wizualnym WYSIWYG.
result = st_tui_editor(
    initial_value=initial_text,
    height="400px",
    initial_edit_type="wysiwyg",
    theme="dark",
    usage_statistics=False,
    key="jarvis_editor_test",
)


# Sprawdzamy, co rzeczywiście zwraca edytor TUI.
st.subheader("Diagnostyka edytora")
st.write("Odpowiedź komponentu:", result)

# Pobieramy dane zwrócone przez edytor.
content = result.get("content") if isinstance(result, dict) else None

# Markdown znajduje się wewnątrz obiektu "content".
markdown_text = (
    content.get("markdown")
    if isinstance(content, dict)
    else None
)

if markdown_text is not None:
    # Renderujemy tekst z formatowaniem.
    st.subheader("Podgląd sformatowanego tekstu")
    st.markdown(markdown_text)

    # Pokazujemy surową zawartość Markdown.
    with st.expander("Zobacz zapis Markdown", expanded=True):
        st.code(markdown_text, language="markdown")
else:
    # Komponent nie przekazał jeszcze treści do Pythona.
    st.warning("Edytor nie zwrócił jeszcze danych Markdown.")


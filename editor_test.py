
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
    theme="light",
    usage_statistics=False,
    key="jarvis_editor_test",
)

# Wyświetlamy Markdown zwracany przez komponent.
# Nie zapisujemy jeszcze niczego w JSON-ie sprawy.
if result and isinstance(result, dict):
    markdown_text = result.get("markdown", "")

    st.subheader("Podgląd sformatowanego tekstu")
    st.markdown(markdown_text)

    with st.expander("Zobacz zapis Markdown"):
        st.code(markdown_text, language="markdown")

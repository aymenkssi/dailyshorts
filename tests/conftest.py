import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture
def tmp_state(tmp_path, monkeypatch):
    """state/boutique/ et output/boutique/ dans un dossier temporaire."""
    from boutique import persona, products, store
    st, out = tmp_path / "state" / "boutique", tmp_path / "output" / "boutique"
    monkeypatch.setattr(store, "STATE", st)
    monkeypatch.setattr(store, "OUTPUT", out)
    monkeypatch.setattr(store, "SETTINGS_FILE", st / "settings.json")
    monkeypatch.setattr(products, "DIR", st / "products")
    monkeypatch.setattr(persona, "FILE", st / "persona.json")
    monkeypatch.setattr(persona, "DIR", st / "persona")
    monkeypatch.setattr(persona, "REF", st / "persona" / "ref.jpg")
    st.mkdir(parents=True)
    out.mkdir(parents=True)
    return tmp_path

import pytest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from tara.config import Settings


@pytest.fixture(autouse=True)
def own_data_folder(tmp_path, monkeypatch):
    """Tests never touch real photos, voice notes or databases."""
    monkeypatch.setattr(Settings, "data", tmp_path)

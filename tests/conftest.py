import pytest


@pytest.fixture(autouse=True)
def _private_memory(tmp_path, monkeypatch):
    """Tests never write to the real memory file (%APPDATA%\\triple\\memory.json)."""
    import triple.memory as memory

    monkeypatch.setattr(memory, "memory_path", lambda: tmp_path / "memory.json")

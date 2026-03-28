import inspect
from deerflow.agents.memory.storage import FileMemoryStorage, MemoryStorage


def test_load_accepts_user_id():
    sig = inspect.signature(MemoryStorage.load)
    assert "user_id" in sig.parameters


def test_save_accepts_user_id():
    sig = inspect.signature(MemoryStorage.save)
    assert "user_id" in sig.parameters


def test_reload_accepts_user_id():
    sig = inspect.signature(MemoryStorage.reload)
    assert "user_id" in sig.parameters


def test_file_storage_works_without_user_id():
    import tempfile, os
    with tempfile.TemporaryDirectory() as tmpdir:
        storage = FileMemoryStorage(base_dir=tmpdir)
        data = storage.load(user_id=None, agent_name=None)
        assert isinstance(data, dict)

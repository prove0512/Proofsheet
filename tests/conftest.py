"""모든 테스트에서 SSD 쪽 저장 위치(작업 DB, 캐시, 설정)를 임시 폴더로."""
import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("BURSTCULL_HOME", str(tmp_path / "_proofsheet_home"))
    monkeypatch.delenv("BURSTCULL_CONFIG", raising=False)
    return tmp_path / "_proofsheet_home"

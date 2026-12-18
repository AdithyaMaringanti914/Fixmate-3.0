import pytest
import time
from app import app

@pytest.mark.unit
def test_system_info_endpoint():
    client = app.test_client()
    start = time.time()
    response = client.get('/system-info')
    elapsed = time.time() - start

    assert response.status_code == 200
    assert elapsed < 15.0
    data = response.get_json()
    assert data["success"] is True
    assert "platform" in data

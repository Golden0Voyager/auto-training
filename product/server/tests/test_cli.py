from boxgrid.cli import format_sync_result


def test_format_sync_result():
    text = format_sync_result({"activities": 2, "gear": 2, "errors": []})
    assert "2" in text
    assert "2" in text
    assert "错误" in text

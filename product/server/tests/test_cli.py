from boxgrid.cli import format_sync_result


def test_format_sync_result():
    text = format_sync_result({"activities": 2, "gear": 2, "errors": []})
    assert "同步完成" in text
    assert "2 次跑步" in text
    assert "错误 0 条" in text

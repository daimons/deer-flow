"""Test LangGraph proxy user_id injection logic."""


def test_thread_search_injects_user_id_metadata():
    from app.gateway.routers.langgraph_proxy import _inject_user_context

    body = {"limit": 50, "offset": 0}
    result = _inject_user_context(body, "test_user", "/threads/search")
    assert result["metadata"]["user_id"] == "test_user"


def test_run_stream_injects_configurable():
    from app.gateway.routers.langgraph_proxy import _inject_user_context

    body = {"input": {"messages": [{"type": "human", "content": "hi"}]}}
    result = _inject_user_context(body, "test_user", "/threads/abc/runs/stream")
    assert result["config"]["configurable"]["user_id"] == "test_user"
    assert result["metadata"]["user_id"] == "test_user"


def test_thread_create_injects_metadata():
    from app.gateway.routers.langgraph_proxy import _inject_user_context

    body = {}
    result = _inject_user_context(body, "test_user", "/threads")
    assert result["metadata"]["user_id"] == "test_user"
    # Should NOT inject configurable for non-run requests
    assert "config" not in result


def test_preserves_existing_metadata():
    from app.gateway.routers.langgraph_proxy import _inject_user_context

    body = {"metadata": {"custom_key": "value"}}
    result = _inject_user_context(body, "test_user", "/threads")
    assert result["metadata"]["user_id"] == "test_user"
    assert result["metadata"]["custom_key"] == "value"


def test_preserves_existing_configurable():
    from app.gateway.routers.langgraph_proxy import _inject_user_context

    body = {"config": {"configurable": {"model_name": "gpt-4"}}}
    result = _inject_user_context(body, "test_user", "/threads/abc/runs/stream")
    assert result["config"]["configurable"]["user_id"] == "test_user"
    assert result["config"]["configurable"]["model_name"] == "gpt-4"

import pytest

from rahl.agent.web_tools import (
    RAHLWebTools,
    WebSecurityError,
    _PageParser,
)


def test_rejects_localhost():
    with pytest.raises(WebSecurityError):
        RAHLWebTools.validate_url("http://localhost")


def test_rejects_private_ip():
    with pytest.raises(WebSecurityError):
        RAHLWebTools.validate_url("http://127.0.0.1")


def test_rejects_unsupported_scheme():
    with pytest.raises(WebSecurityError):
        RAHLWebTools.validate_url("file:///etc/passwd")


def test_rejects_credentials():
    with pytest.raises(WebSecurityError):
        RAHLWebTools.validate_url("https://user:pass@example.com")


def test_extracts_page_title_and_text():
    parser = _PageParser()
    parser.feed(
        "<html><head><title>RAHL Test</title></head>"
        "<body><h1>Hello RAHL</h1>"
        "<script>secret()</script><p>Web research works.</p>"
        "</body></html>"
    )

    assert parser.title == "RAHL Test"
    assert "Hello RAHL" in parser.result()
    assert "Web research works." in parser.result()
    assert "secret()" not in parser.result()


def test_rejects_invalid_result_limit():
    tools = RAHLWebTools()

    with pytest.raises(ValueError):
        tools.web_search("RAHL", max_results=100)


def test_rejects_invalid_page_limit():
    tools = RAHLWebTools()

    with pytest.raises(ValueError):
        tools.open_web_page("https://example.com", max_chars=100)

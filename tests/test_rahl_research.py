import json

import pytest

from rahl.agent.research import RAHLResearchIntelligence


class FakeWeb:
    def web_search(self, query, max_results=5):
        return {
            "query": query,
            "result_count": 2,
            "results": [
                {"title": "Source A", "url": "https://alpha.example/page"},
                {"title": "Source B", "url": "https://beta.example/page"},
            ],
        }

    def open_web_page(self, url, max_chars=12000):
        if "alpha" in url:
            content = (
                "The research system collects public information from "
                "multiple websites. This sentence is shared evidence."
            )
            title = "Alpha"
        else:
            content = (
                "The research system collects public information from "
                "multiple websites. A different independent observation."
            )
            title = "Beta"

        return {
            "url": url,
            "title": title,
            "content": content,
            "truncated": False,
        }


def test_research_collects_multiple_sources(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    report = agent.research_web("research systems", 5, 2)
    assert report["source_count"] == 2
    assert len(report["sources"]) == 2


def test_research_report_persists(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    report = agent.research_web("persistent research")
    recovered = agent.get_report(report["id"])
    assert recovered["query"] == "persistent research"


def test_research_history(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    agent.research_web("history test")
    assert len(agent.list_reports()) == 1


def test_research_rejects_empty_query(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    with pytest.raises(ValueError):
        agent.research_web(" ")


def test_research_rejects_invalid_source_limit(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    with pytest.raises(ValueError):
        agent.research_web("test", 99)


def test_research_rejects_invalid_query_limit(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    with pytest.raises(ValueError):
        agent.research_web("test", 5, 99)


def test_research_report_contains_source_references(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    report = agent.research_web("source references")
    assert all(source["url"].startswith("https://") for source in report["sources"])


def test_research_comparison_discloses_method(tmp_path):
    agent = RAHLResearchIntelligence(tmp_path, FakeWeb())
    report = agent.research_web("comparison")
    assert "method" in report["cross_source_analysis"]


def test_research_registry_tool_is_read_only(tmp_path):
    from rahl.agent.registry import ToolRegistry
    from rahl.agent.research import register_research_tool

    registry = ToolRegistry()
    register_research_tool(registry, tmp_path, FakeWeb())
    tool = registry.get("research_web")
    assert tool is not None
    assert tool.permission == "read"
    assert tool.requires_approval is False

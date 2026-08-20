from src.agents.example_agent import ExampleAgent


def test_example_agent_run():
    agent = ExampleAgent()
    res = agent.run({"a": 123})
    assert isinstance(res, dict)
    assert res["echo"] == {"a": 123}
    assert "note" in res

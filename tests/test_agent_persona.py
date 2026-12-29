from src.agent import AgentLoop, ModelResponse
from src.chat_config import ChatConfig
from src.executor import ToolExecutor


class DummyProvider:
    def __init__(self):
        self.last_messages = []

    def generate(self, messages, tools=None):
        self.last_messages = messages
        return ModelResponse(content="I am Frea, ready to assist.", tool_calls=[])


def test_agent_loop_default_prompt_contains_frea_persona():
    provider = DummyProvider()
    executor = ToolExecutor(auto_approve=True)
    agent = AgentLoop(provider=provider, executor=executor)

    assert "Frea" in agent.system_prompt
    assert "Azzar" in agent.system_prompt


def test_agent_loop_run_passes_persona_in_system_message():
    provider = DummyProvider()
    executor = ToolExecutor(auto_approve=True)
    agent = AgentLoop(provider=provider, executor=executor)

    result = agent.run("Who are you?")
    assert result.success is True
    assert len(provider.last_messages) >= 2
    assert provider.last_messages[0]["role"] == "system"
    assert "Frea" in provider.last_messages[0]["content"]
    assert "Azzar" in provider.last_messages[0]["content"]


def test_chat_config_instruction_fallback_loads_canonical_persona():
    # Calling chat_instruction on nonexistent file should fall back to load_frea_persona()
    instruction = ChatConfig.chat_instruction("/nonexistent/file.txt")
    assert "Frea" in instruction
    assert "Azzar" in instruction


def test_configured_persona_survives_provider_change(tmp_path, monkeypatch):
    from src.config import load_frea_config

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("FREA_PERSONA_DIR", raising=False)
    load_frea_config()
    identity = tmp_path / "frea/persona/IDENTITY.md"
    assert "Frea" in identity.read_text()
    identity.write_text("Personal identity v1")
    load_frea_config()
    agent = AgentLoop(provider=DummyProvider(), executor=ToolExecutor())
    for _ in range(2):
        agent.provider = DummyProvider()
        agent.run("Hi")
        assert "Personal identity v1" in agent.provider.last_messages[0]["content"]
    identity.write_text("Personal identity v2")
    agent.load_persona()
    assert "Personal identity v2" in agent.system_prompt
    assert "Personal identity v1" not in agent.system_prompt

import hashlib

from openarm_agent.llm import prompt_modules
from openarm_agent.recovery.repair import REPAIR_API, system_prompt


def test_repair_prompt_bytes_and_api(tmp_path):
    prompt = prompt_modules.compose("repair")
    assert hashlib.md5(prompt.encode()).hexdigest() == "5240b58913974a809b322421b7f081da"
    assert system_prompt() == prompt
    assert prompt_modules.lint_api("repair", REPAIR_API) == ([], ["repair: unmentioned tool api.shake_check"])
    custom = tmp_path / "custom.md"
    custom.write_text("custom\n")
    assert system_prompt(custom, extra=["card"]) == "custom\n\n\n## Reference cards\n\ncard"


def test_variant_order_extra_and_unknown_tool(tmp_path, monkeypatch):
    monkeypatch.setattr(prompt_modules, "PROMPTS", tmp_path)
    path = tmp_path / "surface"
    path.mkdir()
    (path / "world.md").write_bytes(b"world\r\n")
    (path / "world.short.md").write_text("short")
    (path / "api.md").write_text("api.pose() api.unknown()")
    assert prompt_modules.compose("surface") == "world\r\napi.pose() api.unknown()"
    (path / "manifest.json").write_text('{"order": ["api", "world"]}')
    assert prompt_modules.compose("surface", "short", extra=["one", "two"]) == (
        "api.pose() api.unknown()short\n\n## Reference cards\n\none\n\ntwo")
    assert prompt_modules.lint_api("surface", ["pose", "unused"]) == (
        ["api.md: unknown tool api.unknown"], ["surface: unmentioned tool api.unused"])

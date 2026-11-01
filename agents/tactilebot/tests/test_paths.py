import pytest
import paths


def test_repo_root_contains_workspace_yaml():
    assert (paths.repo_root() / "workspace.yaml").is_file()


def test_resolve_univtac_keys():
    assert paths.resolve("univtac") == paths.repo_root() / "engines/sim/UniVTAC"
    assert paths.resolve("univtac45") == paths.repo_root() / "engines/sim/UniVTAC-isaac45"
    assert paths.resolve("tactilebot") == paths.repo_root() / "agents/tactilebot"


def test_resolve_unknown_key_raises():
    with pytest.raises(KeyError):
        paths.resolve("no_such_key")

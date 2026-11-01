import manifest as M


def test_build_records_commands_and_hashes():
    outputs = {"nvidia-smi": "RTX 4090, 580.178.04", "uname": "Linux 6.8",
               "conda-list": "@EXPLICIT\nhttps://x/pkg.conda\n", "git": "d541e55"}

    def fake(argv):
        key = "conda-list" if argv[:2] == ["conda", "list"] else ("git" if argv[0] == "git" else argv[0])
        return outputs[key]

    m = M.build(fake, envs=["UniVTAC-isaac51"], repos={"univtac": "/x"})
    assert m["gpu"] == "RTX 4090, 580.178.04" and m["repos"]["univtac"] == "d541e55"
    assert len(m["envs"]["UniVTAC-isaac51"]["explicit_sha256"]) == 64
    assert "univtac-isaac51-0001-nvcc-version-check.patch" in m["patches"]

import shlex
import subprocess

from bench.players import over_ssh


def test_ssh_command_keeps_awkward_arguments_and_stdin(tmp_path, monkeypatch):
    """Run what ssh would hand to the remote shell and check the arguments arrive unchanged."""
    monkeypatch.setenv("HOME", str(tmp_path))
    args = ["", 'say "hi" & $HOME `id`', "line 1\nline 2", "it's"]
    cmd = over_ssh("host", ["python3", "-c", "import sys; print(sys.argv[1:], sys.stdin.read())", *args], 5)
    assert cmd[0] == "ssh" and cmd[-2] == "host"
    out = subprocess.run(["sh", "-c", cmd[-1]], input="prompt", capture_output=True, text=True, check=True).stdout
    assert out.strip() == f"{args} prompt"
    assert shlex.split(cmd[-1])[:2] == ["bash", "-c"]

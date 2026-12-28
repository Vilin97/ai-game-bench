import json

from bench import vault


def test_push_then_pull_restores_the_same_secret(tmp_path, monkeypatch):
    """Runs against a stand-in for `az` that keeps secrets in a dict."""
    store = {}

    def az(action, *args):
        opt = dict(zip(args[::2], args[1::2]))
        if action == "set":
            store[opt["--name"]] = open(opt["--file"]).read()
        return "\n".join(store) if action == "list" else store.get(opt.get("--name"), "") + "\n"

    monkeypatch.setattr(vault, "_az", az)
    monkeypatch.setattr(vault, "CONFIG_DIR", tmp_path / "a")
    (tmp_path / "a").mkdir()
    value = json.dumps({"k": "v"}, indent=1)
    (tmp_path / "a/youtube_client.json").write_text(value)
    vault.push()
    assert store == {"ai-game-bench-youtube-client": value}

    monkeypatch.setattr(vault, "CONFIG_DIR", tmp_path / "b")
    vault.pull()
    restored = tmp_path / "b/youtube_client.json"
    assert json.loads(restored.read_text()) == {"k": "v"} and restored.stat().st_mode & 0o77 == 0
    restored.write_text("local edit")
    vault.pull()
    assert restored.read_text() == "local edit"

import json
from datetime import UTC, datetime, timedelta

import pytest

from bench import youtube
from bench.youtube import _code_from


def test_only_the_final_address_of_this_sign_in_is_accepted():
    assert _code_from(" http://localhost:8765/?state=s1&code=4/abc&scope=x\n", "s1") == "4/abc"
    assert _code_from("localhost:8765/?state=s1&code=4%2Fabc", "s1") == "4/abc"
    assert _code_from("http://localhost:8765/?state=other&code=4/abc", "s1") is None
    assert _code_from("https://accounts.google.com/signin/oauth/v3/warning?state=s1&code=x", "s1") is None
    assert _code_from("http://localhost:8765/?error=access_denied&state=s1", "s1") is None
    assert _code_from("", "s1") is None


class FakeApi:
    """Stands in for YouTube and records what it was asked to do."""

    def __init__(self):
        self.calls = []

    def videos(self):
        return self

    def playlistItems(self):
        return self

    def insert(self, **kw):
        self.calls.append(kw)
        return self

    def next_chunk(self, num_retries):
        return None, {"id": "vid1", "status": {"privacyStatus": "private"}, "snippet": {"channelTitle": "Me"}}

    def execute(self, num_retries):
        return {}


@pytest.mark.parametrize("can_manage", [True, False])
def test_upload_joins_the_playlist_only_when_the_sign_in_allows_it(tmp_path, monkeypatch, capsys, can_manage):
    api = FakeApi()
    monkeypatch.setattr("googleapiclient.discovery.build", lambda *a, **k: api)
    monkeypatch.setattr("googleapiclient.http.MediaFileUpload", lambda *a, **k: "media")
    monkeypatch.setattr(youtube, "metadata", lambda run, privacy: {})
    scopes = youtube.SCOPES if can_manage else youtube.SCOPES[:1]
    expiry = (datetime.now(UTC) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    token = {"token": "t", "refresh_token": "r", "client_id": "c", "client_secret": "s", "expiry": expiry, "scopes": scopes}
    (tmp_path / "token.json").write_text(json.dumps(token))
    (tmp_path / "playlist").write_text("PL1\n")
    monkeypatch.setattr(youtube, "TOKEN", tmp_path / "token.json")
    monkeypatch.setattr(youtube, "PLAYLIST", tmp_path / "playlist")

    assert youtube.upload(tmp_path) == "https://youtu.be/vid1"
    assert youtube.upload(tmp_path) == "https://youtu.be/vid1"  # already uploaded: no second call
    added = [c["body"]["snippet"] for c in api.calls if c["part"] == "snippet"]
    if can_manage:
        assert added == [{"playlistId": "PL1", "resourceId": {"kind": "youtube#video", "videoId": "vid1"}}]
        assert json.loads((tmp_path / "youtube.json").read_text())["playlist"] == "PL1"
    else:
        assert added == [] and "Not added to the playlist" in capsys.readouterr().out
    assert len(api.calls) == 1 + can_manage

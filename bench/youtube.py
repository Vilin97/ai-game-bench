"""Upload a finished run to YouTube. Uploads are private unless told otherwise."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .players import CONFIG_DIR
from .render import match_data

MANAGE = "https://www.googleapis.com/auth/youtube"  # adding to a playlist needs this; uploading alone doesn't
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", MANAGE]
CLIENT = CONFIG_DIR / "youtube_client.json"  # OAuth "Desktop app" client from Google Cloud
TOKEN = CONFIG_DIR / "youtube_token.json"
PLAYLIST = CONFIG_DIR / "youtube_playlist"  # id of the playlist every upload joins; optional


def metadata(run: Path, privacy: str) -> dict:
    """Title and description. The result is kept out of both, so viewers aren't spoiled."""
    a = match_data(run)
    A, B = (p["label"] for p in a["players"])
    description = f"""{A} plays {B} at Can't Stop, the push-your-luck dice game: roll four dice, climb the columns, \
and stop before you bust. First to finish three columns wins.

Every move and every comment on screen was written by the models during the match. Each saw only the board \
and a short summary of recent turns, with no tools and no human help. The board is a recording of the match log with the waiting time cut out.

Win chances are estimates from {a["rollouts"]} simulated play-outs per option. One game is mostly luck and does \
not show which model is better.

Fan project, not affiliated with the game's publisher or the AI companies."""
    return {
        "snippet": {
            "title": f"{A} vs {B}: Can't Stop, AI vs AI"[:100],
            "description": description,
            "tags": ["AI vs AI", "LLM benchmark", "Can't Stop", "board games", A, B],
            "categoryId": "20",  # Gaming
        },
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }


def _code_from(address: str, state: str) -> str | None:
    """The sign-in code in the address Google redirected to, if it belongs to this sign-in."""
    address = address.strip()
    url = urlparse(address if "://" in address else f"http://{address}")
    query = parse_qs(url.query)
    return query.get("code", [None])[0] if url.netloc == "localhost:8765" and query.get("state") == [state] else None


def login() -> None:
    """One-time consent. Works over SSH: approve in any browser, then paste the address it lands on."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not CLIENT.exists():
        raise SystemExit(f"Put the OAuth client JSON from Google Cloud at {CLIENT} first (see README).")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT), SCOPES, redirect_uri="http://localhost:8765/")
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    print(f"1. Open this link and allow access for the channel to upload to:\n\n{url}\n")
    print('   Google warns that the app is unverified. It is your own: choose "Advanced", then "Go to AI Game Bench".')
    print("2. Keep going until you land on a page that can't load. Its address starts with localhost:8765.")
    while not (code := _code_from(input("3. Paste the full address of that page here: "), state)):
        print("   That isn't the final page. Its address starts with localhost:8765 and comes after the last Continue.")
    flow.fetch_token(code=code)
    _save(flow.credentials)
    print(f"Signed in. Saved {TOKEN}")


def _save(creds) -> None:
    TOKEN.touch(mode=0o600)
    TOKEN.write_text(creds.to_json())


def upload(run: Path, privacy: str = "private") -> str:
    """Upload once: a run that already has a video id is not uploaded again."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    done = run / "youtube.json"
    if done.exists():
        return json.loads(done.read_text())["url"]
    if not TOKEN.exists():
        raise SystemExit("Not signed in to YouTube. Run: uv run bench youtube-login")
    creds = Credentials.from_authorized_user_file(str(TOKEN))  # with the access that sign-in granted
    if not creds.valid:
        creds.refresh(Request())
        _save(creds)
    api = build("youtube", "v3", credentials=creds)
    request = api.videos().insert(
        part="snippet,status",
        body=metadata(run, privacy),
        media_body=MediaFileUpload(str(run / "video.mp4"), mimetype="video/mp4", resumable=True, chunksize=8 << 20),
    )
    response = None
    while response is None:
        _, response = request.next_chunk(num_retries=5)
    result = {
        "url": f"https://youtu.be/{response['id']}",
        "requested_privacy": privacy,
        "actual_privacy": response["status"]["privacyStatus"],
        "channel": response["snippet"]["channelTitle"],
    }
    done.write_text(json.dumps(result, indent=1))  # before the playlist, so a failure there can't cause a second upload
    if PLAYLIST.exists():
        if MANAGE in (creds.scopes or []):
            playlist = PLAYLIST.read_text().strip()
            _add_to_playlist(api, playlist, response["id"])
            done.write_text(json.dumps(result | {"playlist": playlist}, indent=1))
        else:
            print("Not added to the playlist: this sign-in only allows uploads. Run: uv run bench youtube-login")
    return result["url"]


def _add_to_playlist(api, playlist: str, video: str) -> None:
    item = {"playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": video}}
    api.playlistItems().insert(part="snippet", body={"snippet": item}).execute(num_retries=5)

import json
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from app import jobs, projects
from app.server import app
from pipeline import srt
from tests.test_master_cut import DATA

Cue = srt.Cue


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_PROJECTS", str(tmp_path / "projects"))
    projects._cut_cache.clear()
    jobs._jobs.clear()
    return TestClient(app)


def stage(detail, sid):
    return next(s for s in detail["stages"] if s["id"] == sid)


def new_project(client, name="My Video"):
    return client.post("/api/projects", json={"name": name}).json()["slug"]


def with_transcript(client, master=None):
    slug = new_project(client)
    cut = projects.root() / slug / "cut"
    (cut / "words.json").write_text(json.dumps(DATA))
    if master is not None:
        (cut / "master.srt").write_text(srt.render(master))
    return slug


def test_new_project_starts_at_stage_00(client):
    assert new_project(client) == "my-video"
    assert new_project(client) == "my-video-2"
    d = client.get("/api/projects/my-video").json()
    assert stage(d, "00")["action"] == "footage"
    assert stage(d, "01")["status"] == "waiting"
    assert stage(d, "03")["status"] == "waiting"
    assert stage(d, "04")["status"] == "later"
    assert [p["slug"] for p in client.get("/api/projects").json()] == ["my-video-2", "my-video"]


def test_unknown_or_malformed_project_is_404(client):
    assert client.get("/api/projects/nope").status_code == 404
    assert client.get("/api/projects/..%2Fetc").status_code == 404


def test_footage_link_upload_and_one_recording_per_project(client, tmp_path):
    slug = new_project(client)
    clip = tmp_path / "talk.mov"
    clip.write_bytes(b"not really video")
    assert client.post(f"/api/projects/{slug}/footage/link", json={"path": str(tmp_path / "x.txt")}).status_code == 400
    d = client.post(f"/api/projects/{slug}/footage/link", json={"path": str(clip)}).json()
    assert d["footage"]["name"] == "talk.mov" and d["footage"]["linked"] is True
    assert stage(d, "00")["status"] == "done" and stage(d, "01")["status"] == "ready"
    again = client.post(f"/api/projects/{slug}/footage", files={"file": ("b.mp4", b"x", "video/mp4")})
    assert again.status_code == 409

    other = new_project(client, "Other")
    up = client.post(f"/api/projects/{other}/footage", files={"file": ("my clip!.mp4", b"abc", "video/mp4")})
    assert up.json()["footage"]["name"] == "my_clip_.mp4"


def test_only_media_files_are_served(client):
    slug = new_project(client)
    p = projects.root() / slug
    (p / "proxy/proxy.mp4").write_bytes(b"0123456789")
    (p / "cut/words.json").write_text("{}")
    assert client.get(f"/api/projects/{slug}/files/cut/words.json").status_code == 404
    assert client.get(f"/api/projects/{slug}/files/proxy/../project.json").status_code == 404
    r = client.get(f"/api/projects/{slug}/files/proxy/proxy.mp4", headers={"Range": "bytes=2-5"})
    assert r.status_code == 206 and r.content == b"2345"


def test_stage_03_waits_for_claude_code_then_review(client):
    slug = with_transcript(client)
    s = stage(client.get(f"/api/projects/{slug}").json(), "03")
    assert s["status"] == "claude" and s["command"] == f"Make the master cut for {projects.display_path(projects.root() / slug)}"

    (projects.root() / slug / "cut/master.srt").write_text(srt.render([Cue(0.0, 1.0, "Hi, I'm Andy.")]))
    d = client.get(f"/api/projects/{slug}").json()
    assert stage(d, "03")["status"] == "review"
    assert [c["status"] for c in d["cut"]["source"]] == ["kept", "dropped", "dropped", "dropped"]


def test_bad_master_cut_needs_fixing(client):
    slug = with_transcript(client, [Cue(0.0, 1.0, "Hi, I am Andy.")])
    d = client.get(f"/api/projects/{slug}").json()
    assert stage(d, "03")["status"] == "fix" and d["cut"]["errors"]
    assert client.post(f"/api/projects/{slug}/cut/approve").status_code == 400


def test_drop_restore_and_approval_tracks_the_exact_file(client):
    slug = with_transcript(client, [Cue(0.0, 1.0, "Hi, I'm Andy."), Cue(5.3, 6.2, "this is end-to-end.")])
    base = f"/api/projects/{slug}/cut"

    d = client.post(f"{base}/restore/3").json()  # "Let me show you the kitchen." goes between the two
    assert [c["text"] for c in d["cut"]["master"]] == ["Hi, I'm Andy.", "Let me show you the kitchen.",
                                                     "this is end-to-end."]
    assert client.post(f"{base}/restore/3").status_code == 409  # already in the cut
    assert client.post(f"{base}/restore/4").status_code == 409  # partly in the cut (trimmed)

    d = client.post(f"{base}/approve").json()
    assert stage(d, "03")["status"] == "approved"

    d = client.post(f"{base}/drop/1").json()
    assert [c["text"] for c in d["cut"]["master"]][0] == "Let me show you the kitchen."
    assert stage(d, "03")["status"] == "review"  # the approved file changed, so approval no longer holds
    assert client.post(f"{base}/drop/9").status_code == 400


def test_storyboard_is_cleaned_on_save(client):
    slug = new_project(client)
    asset = client.post(f"/api/projects/{slug}/assets", data={"shot": "s1"},
                        files={"file": ("frame.png", b"\x89PNG", "image/png")}).json()["asset"]
    assert asset.startswith("create/assets/s1-") and asset.endswith(".png")
    body = {"aspect": "4:3", "shots": [
        {"id": "s1", "title": "Hook", "kind": "nonsense", "duration": 9999, "asset": asset},
        {"title": "No id", "asset": "../../project.json", "duration": "abc"},
    ]}
    d = client.put(f"/api/projects/{slug}/storyboard", json=body).json()
    s1, s2 = d["storyboard"]["shots"]
    assert d["storyboard"]["aspect"] == "16:9"
    assert (s1["kind"], s1["duration"], s1["asset"]) == ("generated", 600.0, asset)
    assert s1["assetUrl"].startswith(f"/api/projects/{slug}/files/{asset}")
    assert s2["id"] and s2["asset"] is None and s2["duration"] == 0.0
    assert client.post(f"/api/projects/{slug}/assets", data={"shot": "s1"},
                       files={"file": ("x.exe", b"x", "application/octet-stream")}).status_code == 400


def test_brief_round_trip(client):
    slug = new_project(client)
    client.put(f"/api/projects/{slug}/brief", json={"text": "45 s launch video"})
    assert client.get(f"/api/projects/{slug}").json()["brief"] == "45 s launch video"


def test_stages_that_are_not_ready_refuse_to_run(client):
    slug = new_project(client)
    assert client.post(f"/api/projects/{slug}/stages/01/run").status_code == 400  # no footage
    assert client.post(f"/api/projects/{slug}/stages/04/run").status_code == 400  # not built


def test_stage_01_makes_every_file_from_a_real_clip(client, tmp_path):
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=30:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip)], check=True)
    slug = new_project(client)
    client.post(f"/api/projects/{slug}/footage/link", json={"path": str(clip)})
    client.post(f"/api/projects/{slug}/stages/01/run")
    deadline = time.time() + 90
    while (job := jobs.current(slug))["status"] == "running" and time.time() < deadline:
        time.sleep(0.2)
    assert job["status"] == "done", job
    d = client.get(f"/api/projects/{slug}").json()
    assert stage(d, "01")["status"] == "done" and stage(d, "02")["status"] == "ready"
    assert d["probe"]["width"] == 1080 and d["probe"]["fps"] == 30
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=codec_name,width,height", "-of", "csv=p=0",
                          str(projects.root() / slug / "proxy/proxy.mp4")], capture_output=True, text=True)
    assert out.stdout.strip() == "h264,720,1280"  # vertical clip: longest side capped at 1280
    for url in d["media"].values():
        assert client.get(url).status_code == 200

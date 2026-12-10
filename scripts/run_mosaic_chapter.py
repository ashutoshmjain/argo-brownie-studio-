#!/usr/bin/env python3
"""Run one chapter through Mosaic once, then download the result.

Idempotent: an existing mosaic_run_id in the job manifest is polled/downloaded,
never re-run. Credentials come from Muse's dynamic credential surrogate for
custom.mosaic; no key is read or stored here.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response  # noqa: E402

BASE = "https://api.mosaic.so"
HOSTS = ["api.mosaic.so"]
ROOT = Path(__file__).resolve().parents[1]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def api(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(req, "custom.mosaic", allowed_hosts=HOSTS)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=60) as r:
            return read_json_response(r)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"Mosaic {method} {path} failed HTTP {e.code}: {raw[:500]}") from e


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_draft(job_dir: Path, chapter: dict) -> Path:
    out_dir = job_dir / "mosaic-input"
    out_dir.mkdir(exist_ok=True)
    draft = out_dir / f"{chapter['id']}-draft.mp4"
    audio = job_dir / chapter["audio_path"]
    duration = float(chapter["duration_secs"])
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", f"color=c=black:s=1080x1080:r=30:d={duration}",
            "-i", str(audio),
            "-map", "0:v", "-map", "1:a",
            "-t", str(duration),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-shortest", str(draft),
        ],
        check=True,
    )
    return draft


def upload(draft: Path) -> str:
    import requests

    up = api("POST", "/uploads/video/get_upload_url", {})
    upload_url = up["upload_url"]
    video_id = up["video_id"]
    with draft.open("rb") as fh:
        res = requests.post(
            upload_url,
            data=up.get("upload_fields", {}),
            files={"file": (draft.name, fh, "video/mp4")},
            timeout=300,
        )
    if res.status_code not in (200, 201, 204):
        raise RuntimeError(f"S3 upload failed HTTP {res.status_code}: {res.text[:500]}")
    api("POST", "/uploads/video/finalize_upload", {"video_id": video_id})
    return video_id


def chapter_prompt(chapter: dict, params: dict) -> str:
    transcript = " ".join(
        f"{turn['speaker']}: {turn['text']}" for turn in chapter["turns"]
    )
    return (
        f"{params['prompt']}\n\n"
        "Cover the entire timeline with full-screen motion graphics from 0:00 "
        "to the final second, including the closing instrumental sting. Zero "
        "blank frames. No captions or subtitles. Square 1:1 composition on a "
        "black background. Visual changes or step reveals every 2-4 seconds; "
        "no static holds beyond 6 seconds.\n\n"
        f"Chapter title: {chapter['title']}\n"
        f"Visual brief: {chapter['mosaic_brief']}\n"
        f"Spoken dialogue: {transcript}"
    )


def save_manifest(job_dir: Path, manifest: dict, chapter_id: str) -> None:
    """Locked merge-on-save: re-read manifest under lock and merge only
    this chapter's mosaic fields, so parallel chapter runs cannot
    clobber each other's video_id/run_id."""
    mine = next(c for c in manifest["chapters"] if c["id"] == chapter_id)
    fields = {k: mine[k] for k in
              ("mosaic_video_id", "mosaic_run_id", "mosaic_path", "mosaic_sha256")
              if k in mine}
    lock_path = job_dir / ".manifest.lock"
    with lock_path.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
        for c in current["chapters"]:
            if c["id"] == chapter_id:
                c.update(fields)
        (job_dir / "manifest.json").write_text(
            json.dumps(current, indent=2) + chr(10), encoding="utf-8")
        manifest.clear(); manifest.update(current)


def main() -> int:
    job_dir = Path(sys.argv[1])
    chapter_id = sys.argv[2]
    manifest = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
    chapter = next(c for c in manifest["chapters"] if c["id"] == chapter_id)
    config_path = ROOT / "mosaic_config.json"
    config = (
        json.loads(config_path.read_text(encoding="utf-8"))
        if config_path.exists()
        else {}
    )
    # Environment wins over the local (gitignored) config file, so a fresh
    # clone never inherits someone else's Mosaic agent/node IDs.
    for key, env in (
        ("agent_id", "MOSAIC_AGENT_ID"),
        ("asset_input_node_id", "MOSAIC_ASSET_INPUT_NODE_ID"),
        ("motion_graphics_node_id", "MOSAIC_MOGR_NODE_ID"),
    ):
        if os.environ.get(env):
            config[key] = os.environ[env]
    config.setdefault(
        "motion_graphics_params_file",
        "prompts/mosaic_motion_graphics_params.json",
    )
    missing = [
        key
        for key in ("agent_id", "motion_graphics_node_id")
        if not config.get(key) or str(config[key]).startswith("YOUR_")
    ]
    if missing:
        raise SystemExit(
            "Mosaic is not configured: copy mosaic_config.example.json to "
            "mosaic_config.json and fill in your own IDs, or set "
            "MOSAIC_AGENT_ID and MOSAIC_MOGR_NODE_ID. Missing: "
            + ", ".join(missing)
        )
    params = json.loads(
        (ROOT / config["motion_graphics_params_file"]).read_text(encoding="utf-8")
    )

    # Harmless read first, per connector instructions.
    api("GET", "/whoami")

    run_id = chapter.get("mosaic_run_id")
    if not run_id:
        draft = build_draft(job_dir, chapter)
        print(f"draft ready: {draft} ({draft.stat().st_size} bytes)", flush=True)
        video_id = upload(draft)
        chapter["mosaic_video_id"] = video_id
        save_manifest(job_dir, manifest, chapter_id)
        print(f"uploaded video_id={video_id}", flush=True)
        update_params = dict(params)
        update_params["prompt"] = chapter_prompt(chapter, params)
        body = {
            "video_ids": [video_id],
            "update_params": {config["motion_graphics_node_id"]: update_params},
        }
        result = api("POST", f"/agent/{config['agent_id']}/run", body)
        run_id = result.get("run_id")
        if not run_id:
            raise RuntimeError(f"no run_id returned: {result}")
        chapter["mosaic_run_id"] = run_id
        save_manifest(job_dir, manifest, chapter_id)
        print(f"run started: {run_id}", flush=True)
    else:
        print(f"resuming existing run: {run_id}", flush=True)

    deadline = time.time() + 45 * 60
    last_status = None
    while time.time() < deadline:
        data = api("GET", f"/agent_run/{run_id}")
        status = data.get("status")
        if status != last_status:
            print(f"status: {status}", flush=True)
            last_status = status
        if status == "completed":
            outputs = data.get("outputs") or []
            video_url = outputs[0].get("video_url") if outputs else None
            if not video_url:
                raise RuntimeError(f"completed without video_url: {data}")
            out_dir = job_dir / "mosaic"
            out_dir.mkdir(exist_ok=True)
            out = out_dir / f"{chapter['id']}-mosaic-{run_id}.mp4"
            with urllib.request.urlopen(video_url, timeout=300) as r, out.open("wb") as fh:
                while True:
                    chunk = r.read(1024 * 256)
                    if not chunk:
                        break
                    fh.write(chunk)
            chapter["mosaic_path"] = str(out.relative_to(job_dir))
            chapter["mosaic_sha256"] = sha256(out)
            save_manifest(job_dir, manifest, chapter_id)
            print(f"downloaded: {out} ({out.stat().st_size} bytes)", flush=True)
            return 0
        if status in ("failed", "cancelled", "canceled"):
            raise RuntimeError(
                f"run {status}: {data.get('status_message')} {data.get('errors')}"
            )
        time.sleep(15)
    raise TimeoutError(f"run {run_id} did not complete within 45 minutes")


if __name__ == "__main__":
    raise SystemExit(main())

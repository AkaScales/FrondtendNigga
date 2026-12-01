"""Reel Repurposer website.

Upload one reel -> five 1080x1920 (9:16) versions are rendered with ffmpeg
in the background. Requires ffmpeg and ffprobe on the server's PATH.
"""
import json
import os
import shutil
import subprocess
import threading
import uuid
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
JOBS_DIR = Path(os.environ.get("JOBS_DIR", BASE_DIR / "jobs"))
JOBS_DIR.mkdir(exist_ok=True)
MAX_UPLOAD_MB = 500

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
CORS_ORIGIN = os.environ.get("CORS_ORIGIN", "*")


@app.after_request
def add_cors(response):
    response.headers["Access-Control-Allow-Origin"] = CORS_ORIGIN
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


@app.route("/api/<path:anything>", methods=["OPTIONS"])
@app.route("/download/<path:anything>", methods=["OPTIONS"])
def preflight(anything):
    return ("", 204)

# Five edits. Each one changes speed, framing, color, trim, mirror and audio.
PRESETS = [
    {"name": "Version 1", "desc": "Clean color lift, original direction",
     "mirror": False, "zoom": 1.00, "speed": 1.00, "trim_start": 0.0, "trim_end": 0.0,
     "volume": 1.00, "eq": "contrast=1.05:saturation=1.1:brightness=0.02"},
    {"name": "Version 2", "desc": "Mirrored, 5% faster, cooler tone",
     "mirror": True, "zoom": 1.08, "speed": 1.05, "trim_start": 0.0, "trim_end": 0.0,
     "volume": 0.95, "eq": "saturation=0.95:contrast=1.08"},
    {"name": "Version 3", "desc": "Slower pace, richer color, trimmed intro",
     "mirror": False, "zoom": 1.00, "speed": 0.95, "trim_start": 0.3, "trim_end": 0.0,
     "volume": 1.00, "eq": "saturation=1.15:brightness=0.02"},
    {"name": "Version 4", "desc": "10% faster, higher contrast, trimmed outro",
     "mirror": False, "zoom": 1.00, "speed": 1.10, "trim_start": 0.0, "trim_end": 0.4,
     "volume": 1.00, "eq": "contrast=1.1"},
    {"name": "Version 5", "desc": "Mirrored, tighter crop, softer audio",
     "mirror": True, "zoom": 1.12, "speed": 1.00, "trim_start": 0.0, "trim_end": 0.0,
     "volume": 0.90, "eq": "saturation=1.12"},
]

jobs_lock = threading.Lock()


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def video_filter(p: dict) -> str:
    parts = []
    if p["mirror"]:
        parts.append("hflip")
    parts += ["scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase",
              "crop=1080:1920", "setsar=1"]
    if p["zoom"] != 1:
        parts += [f"crop=iw/{p['zoom']}:ih/{p['zoom']}", "scale=1080:1920:flags=lanczos"]
    if p["speed"] != 1:
        parts.append(f"setpts=PTS/{p['speed']}")
    parts += [f"eq={p['eq']}", "unsharp=5:5:0.5:5:5:0"]
    return ",".join(parts)


def audio_filter(p: dict) -> str:
    parts = []
    if p["speed"] != 1:
        parts.append(f"atempo={p['speed']}")
    if p["volume"] != 1:
        parts.append(f"volume={p['volume']}")
    return ",".join(parts) if parts else "anull"


def build_command(p: dict, src: Path, dst: Path, duration: float) -> list:
    length = max(0.5, duration - p["trim_start"] - p["trim_end"])
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if p["trim_start"] > 0:
        cmd += ["-ss", str(p["trim_start"])]
    cmd += ["-i", str(src), "-t", f"{length:.3f}",
            "-filter_complex",
            f"[0:v]{video_filter(p)}[v];[0:a]{audio_filter(p)}[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "slow", "-crf", "17",
            "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", str(dst)]
    return cmd


def set_job(job_id: str, **updates):
    path = JOBS_DIR / job_id / "job.json"
    with jobs_lock:
        data = json.loads(path.read_text())
        data.update(updates)
        path.write_text(json.dumps(data))


def read_job(job_id: str) -> dict:
    path = JOBS_DIR / job_id / "job.json"
    if not path.exists():
        abort(404)
    return json.loads(path.read_text())


def run_job(job_id: str, src: Path):
    job_dir = JOBS_DIR / job_id
    try:
        duration = probe_duration(src)
        versions = []
        for i, p in enumerate(PRESETS):
            set_job(job_id, status="rendering", current=i + 1)
            out = job_dir / f"reel-version-{i + 1}.mp4"
            subprocess.run(build_command(p, src, out, duration), check=True)
            versions.append({"index": i + 1, "name": p["name"], "desc": p["desc"],
                             "file": out.name})
            set_job(job_id, versions=versions)
        set_job(job_id, status="done", current=len(PRESETS))
    except Exception as exc:  # noqa: BLE001 - report any failure to the page
        set_job(job_id, status="error", error=str(exc))
    finally:
        src.unlink(missing_ok=True)


@app.route("/")
def index():
    return jsonify(service="reel-repurposer", status="ok")


@app.route("/api/presets")
def presets():
    return jsonify(PRESETS)


@app.route("/api/upload", methods=["POST"])
def upload():
    job_id = uuid.uuid4().hex
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True)

    if "video" in request.files and request.files["video"].filename:
        upload_file = request.files["video"]
        original = upload_file.filename
    else:
        original = request.args.get("name", "reel.mp4")

    safe_name = secure_filename(original) or "reel.mp4"
    src = job_dir / ("source_" + safe_name)

    if "video" in request.files and request.files["video"].filename:
        request.files["video"].save(src)
    else:
        data = request.get_data(cache=False)
        if not data:
            shutil.rmtree(job_dir, ignore_errors=True)
            return jsonify(error="Choose a video file first."), 400
        src.write_bytes(data)

    (job_dir / "job.json").write_text(json.dumps({
        "status": "queued", "current": 0, "versions": [], "error": None,
        "original_name": original,
    }))
    threading.Thread(target=run_job, args=(job_id, src), daemon=True).start()
    return jsonify(job_id=job_id), 202


@app.route("/api/jobs/<job_id>")
def job_status(job_id):
    data = read_job(job_id)
    data["total"] = len(PRESETS)
    return jsonify(data)


@app.route("/download/<job_id>/<int:index>")
def download(job_id, index):
    data = read_job(job_id)
    match = next((v for v in data["versions"] if v["index"] == index), None)
    if not match:
        abort(404)
    return send_file(JOBS_DIR / job_id / match["file"], as_attachment=True,
                     download_name=f"reel-version-{index}.mp4", mimetype="video/mp4")


@app.route("/api/cleanup/<job_id>", methods=["POST"])
def cleanup(job_id):
    shutil.rmtree(JOBS_DIR / job_id, ignore_errors=True)
    return jsonify(ok=True)


if __name__ == "__main__":
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise SystemExit("ffmpeg and ffprobe must be installed and on PATH.")
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)

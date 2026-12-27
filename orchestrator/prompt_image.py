"""Private local, single-image ComfyUI integration.

Only an existing SD1.5 checkpoint and the fixed local graph are used.
No downloads, remote calls, uploaded workflows, or remote URL inputs.
"""
from pathlib import Path
import argparse
import fcntl
import json
import os
import secrets
import struct
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

ROOT = Path.home() / "AI_Business_Stack"
REPO = ROOT / "repos" / "Comfy-Org--ComfyUI"
PYTHON = ROOT / "comfy-venv" / "bin" / "python"
OUTPUT = ROOT / "prompt_images"
CHECKPOINT = "v1-5-pruned-emaonly-fp16.safetensors"
BASE_URL = "http://127.0.0.1:8188/api"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _request(path, payload=None, timeout=8, raw=False):
    url = BASE_URL + path
    headers = {"Accept": "application/json" if not raw else "image/png"}
    encoded = None
    if payload is not None:
        encoded = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=encoded, headers=headers)
    with OPENER.open(req, timeout=timeout) as resp:
        content = resp.read(12 * 1024 * 1024 + 1)
    if len(content) > 12 * 1024 * 1024:
        raise ValueError("Local response exceeds size limit")
    return content if raw else json.loads(content)


def local_image_status():
    try:
        data = _request("/system_stats", timeout=2)
        ready = isinstance(data, dict) and "system" in data and "devices" in data
    except (OSError, ValueError):
        ready = False
    return {"ready": ready, "checkpoint": CHECKPOINT,
            "checkpoint_present": (REPO / "models" / "checkpoints" / CHECKPOINT).is_file()}


def _ensure_service():
    status = local_image_status()
    if not status["checkpoint_present"]:
        raise RuntimeError("Existing local checkpoint is missing; no downloads attempted.")
    if status["ready"]:
        return
    if not PYTHON.exists() or not (REPO / "main.py").is_file():
        raise RuntimeError("Local ComfyUI installation not found.")
    logdir = ROOT / "logs"
    logdir.mkdir(exist_ok=True)
    with (logdir / "prompt-image-comfy.log").open("ab") as logfile:
        p = subprocess.Popen([str(PYTHON), "main.py", "--listen", "127.0.0.1",
                              "--port", "8188", "--disable-auto-launch", "--lowvram",
                              "--disable-all-custom-nodes"], cwd=REPO,
                             stdin=subprocess.DEVNULL, stdout=logfile,
                             stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(45):
        if local_image_status()["ready"]:
            return
        if p.poll() is not None:
            raise RuntimeError("ComfyUI failed to start. See prompt-image-comfy.log.")
        time.sleep(1)
    raise TimeoutError("Local ComfyUI startup timed out; see prompt-image-comfy.log.")


def _graph(prompt, negative_prompt, width, height, steps, seed, prefix):
    # Fixed graph based on ComfyUI script_examples/basic_api_example.py.
    return {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CHECKPOINT}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 1], "text": prompt}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 1], "text": negative_prompt}},
        "3": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": steps, "cfg": 7, "sampler_name": "euler", "scheduler": "normal", "denoise": 1, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["8", 0]}},
    }


def generate_image(prompt, *, negative_prompt="blurry, low quality, text, watermark", portrait=False, steps=16, seed=None, timeout=180):
    """Return a JSON-safe dict containing output path, seed, dimensions, model and prompt ID."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 1000:
        raise ValueError("Prompt must contain 1–1000 characters.")
    if not isinstance(negative_prompt, str) or len(negative_prompt) > 500:
        raise ValueError("Negative prompt may contain up to 500 characters.")
    if not isinstance(portrait, bool):
        raise ValueError("portrait must be boolean.")
    if type(steps) is not int or not 8 <= steps <= 24:
        raise ValueError("steps must be an integer between 8 and 24.")
    if seed is None:
        seed = secrets.randbits(48)
    if type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError("seed must be a nonnegative integer below 2**63.")
    if type(timeout) is not int or not 30 <= timeout <= 300:
        raise ValueError("timeout must be 30–300 seconds.")
    width, height = (512, 768) if portrait else (512, 512)
    OUTPUT.mkdir(mode=0o700, exist_ok=True)
    prefix = "reywick_prompt_" + uuid.uuid4().hex
    with (OUTPUT / ".generation.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another local image is being generated. Try again when it finishes.") from None
        _ensure_service()
        queue = _request("/queue")
        if queue.get("queue_running") or queue.get("queue_pending"):
            raise RuntimeError("Local ComfyUI is working on another image. Try again later.")
        submitted = _request("/prompt", {"prompt": _graph(prompt.strip(), negative_prompt, width, height, steps, seed, prefix), "client_id": uuid.uuid4().hex})
        prompt_id = submitted.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise RuntimeError("ComfyUI did not return a prompt ID.")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            row = _request("/history/" + urllib.parse.quote(prompt_id, safe="")).get(prompt_id)
            if row:
                status = row.get("status", {})
                if status.get("status_str") == "error":
                    raise RuntimeError("ComfyUI could not complete this image.")
                images = row.get("outputs", {}).get("9", {}).get("images", [])
                if images and status.get("completed", False):
                    img = images[0]
                    filename = img.get("filename", "")
                    if not isinstance(filename, str) or not filename.startswith(prefix) or img.get("type") != "output":
                        raise RuntimeError("Unexpected image response.")
                    query = urllib.parse.urlencode({"filename": filename, "subfolder": img.get("subfolder", ""), "type": "output"})
                    data = _request("/view?" + query, raw=True)
                    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR" or struct.unpack(">II", data[16:24]) != (width, height) or data[-8:-4] != b"IEND":
                        raise RuntimeError("Local image is not a complete PNG of the expected size.")
                    path = OUTPUT / (prefix + ".png")
                    with path.open("xb") as target:
                        target.write(data)
                    return {"ok": True, "path": str(path), "seed": seed, "width": width, "height": height, "model": CHECKPOINT, "prompt_id": prompt_id, "bytes": len(data)}
            time.sleep(1)
    raise TimeoutError("Image generation timed out. ComfyUI may still be processing it; check local status.")


def generate_from_payload(payload):
    """Server integration entry point. Accepts only known, bounded fields."""
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object.")
    allowed = {"prompt", "negative_prompt", "portrait", "steps", "seed", "timeout"}
    if set(payload) - allowed:
        raise ValueError("Unsupported image generation inputs.")
    return generate_image(**payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate a single image on local ComfyUI")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--portrait", action="store_true")
    parser.add_argument("--steps", type=int, default=16)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    print(json.dumps(generate_image(args.prompt, portrait=args.portrait, steps=args.steps, seed=args.seed), indent=2))


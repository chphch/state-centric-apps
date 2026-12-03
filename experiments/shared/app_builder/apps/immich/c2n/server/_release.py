"""What the extension's server-side bodies share (a helper, not a body: ../../../../../exoapp/server_worker.py
load_bodies): the base's helper, ../../1.6.0_10-dev/server/_release.py, run here as it is, with one change: the app
container the bodies reach the server's disk and the network through is this environment's (../pg_env.py, key imc3),
not the base's. Everything else (the release's node and modules, the upload volume's paths, Bull's three tries) is the
base's, so the base's tag_image, detect_object and delete_asset_files run unchanged here (each file of that name runs
the base's body, whose `import _release` finds this module) and the new bodies use the same tools.

It adds what the new bodies need beside it: ML_URL, where the machine-learning service answers on the environment's
network; predict(), one POST /predict of that service's HTTP API made from the app container, with an image read from
the server's disk; and read_file, write_file and remove_file, the server's disk through the app container.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_BASE = Path(__file__).resolve().parents[2] / "1.6.0_10-dev" / "server" / "_release.py"
exec(compile(_BASE.read_text(encoding="utf-8"), str(_BASE), "exec"))  # noqa: S102 - the base helper, in this module

CONTAINER = "imc3-app"  # ../pg_env.py: KEY's app container, on the network the ML service is on
ML_URL = "http://immich-machine-learning:3003/predict"  # immich_env.ml_container's alias, the service's own port

# POST /predict as the service's OpenAPI schema gives it: multipart/form-data with modelName, modelType ("clip" or
# "facial-recognition"), options (a JSON text) and either text or image (a file). The answer is JSON: a list of 512
# numbers for clip, a list of faces ({imageWidth, imageHeight, boundingBox {x1, y1, x2, y2}, score, embedding}) for
# facial-recognition. Node 16 has no FormData, so the body is put together by hand.
PREDICT_SCRIPT = r"""
const fs = require('fs');
const http = require('http');
const [url, fields, imagePath] = process.argv.slice(1).map((a) => JSON.parse(a));
(async () => {
  const boundary = 'imc3' + Math.random().toString(16).slice(2);
  const parts = [];
  for (const [k, v] of Object.entries(fields)) {
    parts.push(Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="${k}"\r\n\r\n${v}\r\n`));
  }
  if (imagePath !== null) {
    const data = await fs.promises.readFile(imagePath);
    parts.push(Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="image"; filename="image"\r\n` +
      'Content-Type: application/octet-stream\r\n\r\n'), data, Buffer.from('\r\n'));
  }
  parts.push(Buffer.from(`--${boundary}--\r\n`));
  const body = Buffer.concat(parts);
  const u = new URL(url);
  const req = http.request({ hostname: u.hostname, port: u.port, path: u.pathname, method: 'POST',
    headers: { 'Content-Type': `multipart/form-data; boundary=${boundary}`, 'Content-Length': body.length } },
    (res) => {
      let text = '';
      res.on('data', (d) => (text += d));
      res.on('end', () => {
        if (res.statusCode !== 200) {
          process.stderr.write(`the ML service answered ${res.statusCode}: ${text.slice(0, 300)}`);
          process.exit(3);
        }
        process.stdout.write(text);
      });
    });
  req.on('error', (e) => { process.stderr.write(String(e.message || e)); process.exit(3); });
  req.setTimeout(300000, () => req.destroy(new Error('the ML service did not answer in 300 s')));
  req.end(body);
})().catch((e) => { process.stderr.write(String((e && e.message) || e)); process.exit(3); });
"""


def predict(fields: dict[str, Any], image_path: str | None) -> Any:
    """One POST /predict: `fields` as form fields (options as a JSON text), the file at `image_path` (relative to the
    app's working directory, as the asset rows hold it) as the image, or none for a text. The service's answer, or
    AttemptFailed when the file cannot be read or the service does not answer 200."""
    sent = {k: (v if isinstance(v, str) else json.dumps(v)) for k, v in fields.items()}
    return node(PREDICT_SCRIPT, ML_URL, sent, image_path, timeout=330)  # noqa: F821 - node is the base helper's


# ── the server's disk, through the app container ──────────────────────────────────────────────────────────────────
# The upload volume is root's on casablanca and mounted in the app container at WORKDIR/upload (_release.py of the
# base), so a body reads and writes its files there with the container's own sh. The image and video work itself runs
# on casablanca, where the server and its worker run: Pillow and ffmpeg are there, and the release's app image has
# neither (no sharp, no ffmpeg in its node modules or PATH).
def _in_container(args: list[str], stdin: bytes | None = None, timeout: float = TIMEOUT) -> bytes:  # noqa: F821
    command = ["docker", "exec", "-i", "-w", WORKDIR, CONTAINER, *args]  # noqa: F821
    if not immich_env.ON_HOST:  # noqa: F821
        command = ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", immich_env.HOST,  # noqa: F821
                   shlex.join(command)]  # noqa: F821
    done = subprocess.run(command, input=stdin, capture_output=True, timeout=timeout, check=False)  # noqa: F821
    if done.returncode == FAILED:  # noqa: F821
        raise AttemptFailed(done.stderr.decode(errors="replace").strip() or "the file step failed")  # noqa: F821
    if done.returncode != 0:
        raise RuntimeError(f"{CONTAINER}: exit {done.returncode}: "  # noqa: F821
                           f"{done.stderr.decode(errors='replace').strip()[:500]}")
    return done.stdout


def read_file(path: str) -> bytes:
    """The bytes of the file at `path` (relative to the app's working directory); AttemptFailed when it cannot be
    read."""
    return _in_container(["sh", "-c", 'cat -- "$1" 2>/dev/null || { echo "cannot read $1" >&2; exit 3; }', "sh", path])


def write_file(path: str, data: bytes) -> None:
    """`data` into the file at `path`, its folder made when missing. A path that leads outside the upload folder is
    refused (AttemptFailed), as delete_asset_files refuses to delete one."""
    if not path.startswith("upload/") or "/../" in f"/{path}/":
        raise AttemptFailed(f"not written, outside the upload folder: {path}")  # noqa: F821
    _in_container(["sh", "-c", 'mkdir -p -- "$(dirname -- "$1")" && cat > "$1"', "sh", path], stdin=data)


def remove_file(path: str) -> bool:
    """Delete the file at `path` inside the upload folder; whether there was one."""
    if not path.startswith("upload/") or "/../" in f"/{path}/":
        return False
    out = _in_container(["sh", "-c", 'if [ -e "$1" ]; then rm -f -- "$1" && echo 1; else echo 0; fi', "sh", path])
    return out.strip() == b"1"

"""`detect_object` · server: the base's body, ../../1.6.0_10-dev/server/detect_object.py, run here unchanged. Its
`import _release` finds this folder's helper, which is the base's over this environment's app container."""
from pathlib import Path

_BODY = Path(__file__).resolve().parents[2] / "1.6.0_10-dev" / "server" / "detect_object.py"
exec(compile(_BODY.read_text(encoding="utf-8"), str(_BODY), "exec"))  # noqa: S102 - the base body, in this module

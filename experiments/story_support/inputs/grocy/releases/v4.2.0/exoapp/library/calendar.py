"""Pass-through to Python's standard ``calendar`` module.

The Grocy calendar functions are in ``calendar_feed.py``. This file only
exists so that, when this folder is on ``sys.path``, ``import calendar``
(which ``datetime.strptime`` does internally) still gets the standard module.
It may be deleted.
"""

import importlib.util as _ilu
import os as _os
import sysconfig as _sysconfig

_path = _os.path.join(_sysconfig.get_paths()["stdlib"], "calendar.py")
_spec = _ilu.spec_from_file_location("_stdlib_calendar", _path)
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
globals().update({k: v for k, v in vars(_mod).items() if not k.startswith("__")})
__all__ = getattr(_mod, "__all__", [])

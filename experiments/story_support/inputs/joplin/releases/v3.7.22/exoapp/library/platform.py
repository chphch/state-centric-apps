"""NOT PART OF THE LIBRARY — delete this file.

It was written by mistake under a name that shadows Python's standard
`platform` module; its content moved to effects.py. Until it is deleted it
loads and re-exports the standard module so imports of `platform` from this
directory keep working.
"""

import importlib.util as _ilu
import os as _os
import sysconfig as _sysconfig

_spec = _ilu.spec_from_file_location("platform", _os.path.join(_sysconfig.get_paths()["stdlib"], "platform.py"))
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
globals().update({k: v for k, v in _mod.__dict__.items() if not k.startswith("__")})

"""Desktop keyboard shortcut file (keymap-desktop.json) checks of Joplin v1.4.10.

Basis: packages/lib/services/KeymapService.ts. Standard library only.
"""

import re
from typing import Dict, List, Optional, Sequence

_KEYS = re.compile(r"^([0-9A-Z)!@#$%^&*(:+<_>?~{|}\";=,\-./`[\\\]']|F1*[1-9]|F10|F2[0-4]|Plus|Space|Tab|Backspace|"
                   r"Delete|Insert|Return|Enter|Up|Down|Left|Right|Home|End|PageUp|PageDown|Escape|Esc|VolumeUp|"
                   r"VolumeDown|VolumeMute|MediaNextTrack|MediaPreviousTrack|MediaStop|MediaPlayPause|PrintScreen|"
                   r"Numlock|Scrolllock|Capslock|num([0-9]|dec|add|sub|mult|div))$")
_MODIFIERS = {"darwin": re.compile(r"^(Ctrl|Option|Shift|Cmd)$"), "default": re.compile(r"^(Ctrl|Alt|AltGr|Shift|Super)$")}


def is_valid_accelerator(accelerator: str, platform: str) -> bool:
    """Tell whether an accelerator such as 'CmdOrCtrl+Shift+N' (after platform
    conversion, e.g. 'Cmd+Shift+N') is accepted.

    Basis: KeymapService.ts#validateAccelerator - '+'-separated parts, each a
    key or a modifier of the platform (macOS: Ctrl, Option, Shift, Cmd; others:
    Ctrl, Alt, AltGr, Shift, Super), exactly one key, the key last.
    """
    mods = _MODIFIERS["darwin" if platform == "darwin" else "default"]
    parts = accelerator.split("+")
    key_found = False
    for i, part in enumerate(parts):
        is_key = bool(_KEYS.match(part))
        is_mod = bool(mods.match(part))
        if is_key:
            if key_found:
                return False
            key_found = True
        if i == len(parts) - 1 and not key_found:
            return False
        if not (is_key or is_mod):
            return False
    return True


def convert_to_platform(accelerator: str, platform: str) -> str:
    """Basis: KeymapService.ts#convertToPlatform (CmdOrCtrl -> Cmd/Ctrl, Option/Alt by platform)."""
    mac = platform == "darwin"
    a = accelerator.replace("CmdOrCtrl", "Cmd" if mac else "Ctrl")
    a = a.replace("Option", "Option" if mac else "Alt")
    return a.replace("Alt", "Option" if mac else "Alt")


def apply_custom_keymap(default_items: Sequence[dict], custom_items: Sequence[dict], platform: str) -> Dict[str, Optional[str]]:
    """Return command -> accelerator after loading keymap-desktop.json.

    Basis: KeymapService.ts#overrideKeymap: every item needs `command` and
    `accelerator` (null allowed, else a valid accelerator); unknown commands are
    registered; then no two commands may share a non-null accelerator. Any
    error discards the whole custom file (keymap reset to defaults) and raises.
    """
    keymap = {d["command"]: d.get("accelerator") for d in default_items}
    for item in custom_items:
        if "command" not in item:
            raise ValueError(f'"{item}" is missing the required "command" property.')
        if "accelerator" not in item:
            raise ValueError(f'"{item}" is missing the required "accelerator" property.')
        acc = item["accelerator"]
        if acc is not None and not is_valid_accelerator(acc, platform):
            raise ValueError(f"Invalid accelerator: {item['command']}.")
        if item["command"] not in keymap:
            keymap[item["command"]] = convert_to_platform(acc, platform) if acc else None
        else:
            keymap[item["command"]] = acc
    used = {}
    for command, acc in keymap.items():
        if acc in used:
            raise ValueError(f'Accelerator "{acc}" is used for "{used[acc]}" and "{command}" commands. '
                             "This may lead to unexpected behaviour.")
        if acc:
            used[acc] = command
    return keymap


def custom_items_to_save(default_items: Sequence[dict], keymap: Dict[str, Optional[str]]) -> List[dict]:
    """Return what saveCustomKeymap writes: items differing from the defaults, then
    commands not in the defaults. Basis: KeymapService.ts#getCustomKeymapItems."""
    defaults = {d["command"]: d.get("accelerator") for d in default_items}
    out = [{"command": c, "accelerator": keymap.get(c)} for c, a in defaults.items() if keymap.get(c) != a]
    out += [{"command": c, "accelerator": a} for c, a in keymap.items() if c not in defaults]
    return out

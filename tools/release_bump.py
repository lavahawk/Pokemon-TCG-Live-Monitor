"""Next patch version + its release notes (run by release-on-merge.yml).

  python tools/release_bump.py "note one" ["note two" ...]

Bumps version.py (2.15.21 -> 2.15.22), adds a "What's new in" section to
RELEASE_NOTES_v<major.minor>.md with the bullets waiting under "## Unreleased"
(changes shipped outside a fix PR) and then the notes given; its title and
installer name follow the new version. Prints the new version.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bump(version):
    major, minor, patch = (int(x) for x in version.split("."))
    return f"{major}.{minor}.{patch + 1}"


UNRELEASED = re.compile(r"## Unreleased\n(.*?)(?=\n## |\Z)", re.S)


def take_unreleased(text):
    """(text without its "## Unreleased" section, that section's bullets).
    Changes that ship outside a fix PR are written there by hand and go out
    with the next release."""
    m = UNRELEASED.search(text)
    if not m:
        return text, []
    bullets = [l[2:].strip() for l in m.group(1).splitlines() if l.startswith("- ")]
    return text[:m.start()] + text[m.end():].lstrip("\n"), bullets


def update_notes(text, old, new, notes):
    text, pending = take_unreleased(text)
    notes = list(pending) + [n for n in notes if n.strip() and n.strip() not in pending]
    text = text.replace(f"# Pokemon TCG Live Monitor v{old}", f"# Pokemon TCG Live Monitor v{new}", 1)
    text = text.replace(f"PokemonTCGLiveMonitor-{old}-Free-Setup.exe", f"PokemonTCGLiveMonitor-{new}-Free-Setup.exe", 1)
    section = f"## What's new in {new}\n" + "".join(f"- {n.strip()}\n" for n in notes if n.strip()) + "\n"
    marker = f"## What's new in {old}"
    if marker in text:
        return text.replace(marker, section + marker, 1)
    return text.rstrip("\n") + "\n\n" + section


def main(notes):
    path = os.path.join(ROOT, "version.py")
    with open(path, encoding="utf-8") as f:
        src = f.read()
    old = re.search(r'APP_VERSION = "(\d+\.\d+\.\d+)"', src).group(1)
    new = bump(old)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(src.replace(f'APP_VERSION = "{old}"', f'APP_VERSION = "{new}"', 1))
    notes_path = os.path.join(ROOT, f"RELEASE_NOTES_v{'.'.join(new.split('.')[:2])}.md")
    text = open(notes_path, encoding="utf-8").read() if os.path.exists(notes_path) else (
        f"# Pokemon TCG Live Monitor v{new}\n\n")
    with open(notes_path, "w", encoding="utf-8", newline="") as f:
        f.write(update_notes(text, old, new, notes or ["Bug fixes."]))
    print(new)


if __name__ == "__main__":
    main(sys.argv[1:])

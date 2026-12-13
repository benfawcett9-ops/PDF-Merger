"""One shared save directory for the file list and both page exports."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def preference_file():
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "PDF Merger" / "last-folder.txt"


def available(folder):
    try:
        return bool(folder and folder.is_absolute() and folder.is_dir())
    except (ValueError, OSError):
        return False


class SaveFolder:
    def __init__(self, preference=None):
        self.preference = preference or preference_file()
        self.last = None
        try:
            self.last = Path(self.preference.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def initial(self, docs):
        if available(self.last):
            return self.last
        for doc in docs:
            if doc.image_data is None and available(Path(doc.path).parent):
                return Path(doc.path).parent
        home = Path.home()
        return home / "Documents" if available(home / "Documents") else home

    def remember(self, output):
        """Call only after the verified output has been renamed successfully."""
        self.last = Path(output).parent
        tmp = None
        try:
            self.preference.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                "w", encoding="utf-8", delete=False, dir=self.preference.parent
            ) as f:
                tmp = Path(f.name)
                f.write(str(self.last))
            tmp.replace(self.preference)
            return True
        except OSError:
            if tmp:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            return False

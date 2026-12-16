"""Read-only NTFS link audit of the entire Tela package, including its local test builds."""
import os
from pathlib import Path
import stat
import sys


def audit(root: Path) -> dict:
    pending = [root]
    files = 0
    hardlinks, other, errors = [], [], []
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for item in entries:
                    try:
                        info = item.stat(follow_symlinks=False)
                        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                            other.append(item.path)
                        elif stat.S_ISDIR(info.st_mode):
                            pending.append(Path(item.path))
                        elif stat.S_ISREG(info.st_mode):
                            files += 1
                            # On Windows DirEntry.stat can omit inode and link count.
                            metadata = os.stat(item.path, follow_symlinks=False)
                            if not metadata.st_ino or metadata.st_nlink < 1:
                                errors.append(f"No link count for {item.path}")
                            elif metadata.st_nlink > 1:
                                hardlinks.append((item.path, metadata.st_nlink))
                    except OSError as error:
                        errors.append(str(error))
        except OSError as error:
            errors.append(str(error))
    return dict(files=files, hardlinks=sorted(hardlinks), reparse=sorted(other), errors=errors)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    result = audit(root)
    print(root)
    print(f"Files checked: {result['files']}")
    print(f"Files with multiple hard links: {len(result['hardlinks'])}")
    print(f"Reparse points (not followed): {len(result['reparse'])}")
    print(f"Access or metadata errors: {len(result['errors'])}")
    for path, count in result["hardlinks"]:
        print(f"{count} names: {path}")
    for item in result["reparse"] + result["errors"]:
        print(item)
    return 2 if result["errors"] else int(bool(result["hardlinks"]))


if __name__ == "__main__":
    sys.exit(main())

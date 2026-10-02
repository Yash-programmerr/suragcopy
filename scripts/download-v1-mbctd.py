"""Resume the pinned model download when Google Drive stalls a connection."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys

FILE_ID = "1gmgXso2AApWIScVrRt17tuNpVee8h9ka"
EXPECTED = "b6e53c6c7aced3cf25a4109e4788c48933a160591ea116eb286e992f1e0c8fbb"


def valid(path: Path) -> bool:
    if not path.is_file():
        return False
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == EXPECTED


def main() -> None:
    target = Path(sys.argv[1]).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if valid(target):
        print("Verified existing MBCTD checkpoint")
        return
    for attempt in range(20):
        process = subprocess.Popen(
            [sys.executable, "-m", "gdown", "--continue", "--no-cookies", FILE_ID, "-O", str(target)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            process.wait(timeout=45)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait()
        if valid(target):
            print("Verified MBCTD checkpoint")
            return
        partial = max((part.stat().st_size for part in target.parent.glob("*.part")), default=0)
        print(f"Download retry {attempt + 1}: {partial} bytes received", flush=True)
    raise RuntimeError("MBCTD checkpoint download incomplete or checksum mismatch")


if __name__ == "__main__":
    main()

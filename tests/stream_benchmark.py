"""Run from the repo root on Windows with desktop dependencies installed."""
import io
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import zipfile


def main(revision="140e7a4"):
    root = Path(__file__).resolve().parents[1]
    cache = root / ".pytest_cache"
    cache.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="stream-", dir=cache))
    print(folder, flush=True)
    baseline = subprocess.check_output(
        ["git", "archive", "--format=zip", revision + ":desktop/renderer"], cwd=root)
    with zipfile.ZipFile(io.BytesIO(baseline)) as archive:
        archive.extractall(folder / "old")
    shutil.copytree(root / "desktop/renderer", folder / "new")
    for renderer in (folder / "old", folder / "new"):
        index = renderer / "index.html"
        html = index.read_text(encoding="utf8")
        script = '<script src="app.js">'
        assert html.count(script) == 1
        index.write_text(html.replace(script, '<script src="workspace_fixture.js"></script>' + script),
                         encoding="utf8")
        shutil.copy2(root / "tests/workspace_fixture.js", renderer)
    subprocess.run([root / "desktop/node_modules/electron/dist/electron.exe",
                    root / "tests/stream_benchmark.cjs", folder],
                   check=True, timeout=75, creationflags=subprocess.CREATE_NO_WINDOW)
    results = json.loads((folder / "metrics.json").read_text())
    passed = True
    for metric in ("measureTurn", "measureFrames"):
        old, new = (median(results[key][metric]) for key in ("old", "new"))
        print(f"{metric}: {old:.2f} -> {new:.2f} ms ({new / old - 1:+.2%})")
        passed &= new <= old * 1.10
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

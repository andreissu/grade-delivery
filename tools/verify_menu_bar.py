"""Check the real installed app through Launch Services with no student records."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def verify(bundle):
    bundle = Path(bundle).resolve(strict=True)
    with tempfile.TemporaryDirectory() as directory:
        report = Path(directory) / "report"
        errors = Path(directory) / "errors"
        report.touch()
        errors.touch()
        subprocess.run(["/usr/bin/open", "-n", "-W", "-a", str(bundle),
                        "--stdout", str(report), "--stderr", str(errors),
                        "--args", "--diagnose-menu-bar"], timeout=45, check=True)
        try:
            result = json.loads(report.read_text())
        except (ValueError, OSError):
            raise RuntimeError("The installed Finder app did not return its menu bar diagnostic.") from None
        print(result)
        assert result["bundle"] == "org.grade-delivery.desktop", result
        assert result["running_bundle"] == "org.grade-delivery.desktop", result
        assert result["item_created"], result
        assert result["item_visible"], result
        assert result["button_window"], result
        for action in ("hide", "show", "check", "quit"):
            assert result[action], (action, result)


if __name__ == "__main__":
    verify(sys.argv[1])

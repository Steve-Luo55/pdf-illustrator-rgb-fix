"""Install a self-contained Agent Skill without touching other Codex settings."""
import argparse
import os
from pathlib import Path
import shutil

NAME = "pdf-illustrator-rgb-fix"
FILES = ("SKILL.md", "agents/openai.yaml", "pdf-illustrator", "agent.py", "repair.py",
         "text_repair.py", "illustrator.jsx", "requirements.txt")


def install(parent):
    source = Path(__file__).resolve().parent
    dest = Path(parent).expanduser() / NAME
    if dest.exists():
        if all((dest/f).is_file() and (dest/f).read_bytes() == (source/f).read_bytes() for f in FILES):
            return dest
        raise FileExistsError(f"Existing skill differs. Back it up before replacing it: {dest}")
    dest.mkdir(parents=True)
    try:
        for f in FILES:
            (dest/f).parent.mkdir(exist_ok=True)
            shutil.copy2(source/f, dest/f)
    except BaseException:
        shutil.rmtree(dest)
        raise
    return dest


if __name__ == "__main__":
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-dir", type=Path, default=home/"skills")
    try:
        print(install(parser.parse_args().skills_dir))
    except OSError as exc:
        parser.exit(1, f"{exc}\n")

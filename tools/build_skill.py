"""Makes the Claude skill: dist/dossier/ and a ZIP of it to upload to Claude. See docs/skill.md.

python tools/build_skill.py

It puts together skill/, the parts of app/ that its script uses, and the writing guidelines from app/writer.py, so that nothing is kept twice.
"""
import ast
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import writer  # noqa: E402

VERSION = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))["version"]
STAMP = (2026, 1, 1, 0, 0, 0)  # the same files always make the same ZIP


def uses(path, inside):
    """The modules of app/ that a file imports."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if (node.level == 1 and inside and not node.module) or (not node.level and node.module == "app"):
                found |= {a.name for a in node.names}
            elif node.level == 1 and inside:
                found.add(node.module)
            elif not node.level and (node.module or "").startswith("app."):
                found.add(node.module[4:])
    return found


def modules():
    found, new = {"__init__"}, uses(ROOT / "skill" / "scripts" / "dossier.py", False)
    while new:
        found |= new
        new = set().union(*(uses(ROOT / "app" / f"{name}.py", True) for name in new)) - found
    return sorted(found)


def part(text, start, end=None):
    text = text[text.index(start):]
    return (text[:text.index(end)] if end else text).strip()


def writing():
    """The same guidelines every AI in Dossier gets, without what is about the format of its reply."""
    return "\n\n".join((
        "# Writing resumes, letters and answers",
        "FACTS is the profile, as `dossier profile` prints it. Write as the person, in the first person, and in the language of the post or question.",
        "## Truth", writer.TRUTH, "## Wording", writer.WORDING, "## Voice", writer.VOICE,
        "## Answers on forms", part(writer.ANSWER, "- Never claim to have used", "\n\n"), part(writer.ANSWER, "What makes a good answer:", "If the FACTS don't hold"),
        "If the FACTS don't hold what the question asks for, ask the person.",
        "## Letters", "`dossier check` looks at a letter the way it looks at an answer.",
        part(writer.LETTER, "What makes a good letter:").replace(" as in the CURRENT LETTER", "").replace("- Keep the greeting, the links and the sign-off of the CURRENT LETTER.", "- Greet the team by the company's name, or a person if the post names one. Add the links from the profile that show the work."),
        "## Resumes", "`dossier resume ID` picks and orders what fits, and numbers the lines that may be reworded. Put new wording in a JSON file and run it again with `--edit`:",
        '```json\n{"headline": "Network engineer", "summary": "Two or three sentences.",\n "lines": [{"n": 1, "text": "Set up VLANs for guests and phones in two offices"}],\n "hide": ["Bus stop display"]}\n```',
        "Leave out what you don't change. `hide` takes out a skill, project, job, school or language by its name, and `show` puts back one that was left out.",
        part(writer.CV, "- Each line may only use", "\n\n"), part(writer.CV, "What makes a good CV line:"))) + "\n"


def build(out=ROOT / "dist" / "dossier"):
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "skill", out, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (out / "references" / "writing.md").write_text(writing(), encoding="utf-8", newline="\n")
    (out / "scripts" / "app").mkdir()
    for name in modules():
        shutil.copy(ROOT / "app" / f"{name}.py", out / "scripts" / "app")
    for name in ("LICENSE", "NOTICES.md"):
        shutil.copy(ROOT / name, out)
    return out


def pack(folder):
    """The ZIP holds the folder itself, because Claude looks for dossier/SKILL.md in it."""
    target = folder.parent / f"dossier-skill-{VERSION}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                info = zipfile.ZipInfo(f"{folder.name}/{f.relative_to(folder).as_posix()}", STAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, f.read_bytes())
    return target


if __name__ == "__main__":
    made = build()
    print(made, pack(made), sep="\n")

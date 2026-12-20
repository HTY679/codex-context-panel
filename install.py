"""Build and install only the local Summary attachment. Does not modify Codex."""
from pathlib import Path
import shutil
import os
import subprocess
import tempfile

source = Path(__file__).resolve().parent
target = Path.home() / ".codex" / "skills" / "context-panel"
marker = target / ".installed-context-panel"
if target.is_symlink() or (target.exists() and not marker.is_file()):
    raise SystemExit("已有同名技能，已保留原目录。")
if (target / "scripts/runtime").exists():
    raise SystemExit("已安装独立版。请使用新版应用更新面板。")
with tempfile.TemporaryDirectory(prefix="codex-summary-") as temp:
    binary = Path(temp)/"ContextSummary"
    update = Path(temp)/"PanelUpdate"
    files = [source/"native"/f for f in ("Anchor.swift","SummaryView.swift","Checks.swift","UpdateState.swift","main.swift")]
    subprocess.run(["/usr/bin/swiftc","-O",*files,"-o",binary],check=True)
    subprocess.run([binary,"--test"],check=True)
    update_files = [source/"native"/f for f in ("PanelUpdate.swift","ReleaseKey.swift","UpdateState.swift")]
    subprocess.run(["/usr/bin/swiftc","-O",*update_files,"-o",update],check=True)
    subprocess.run([update,"--test"],check=True)
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    marker.touch()
    scripts = target / "scripts"
    scripts.mkdir(exist_ok=True)
    # The source build uses Apple's compiler-provided Python.
    ctl = scripts / "panelctl"
    ctl.write_text((source/"scripts/panelctl").read_text().replace('"$base/runtime/bin/python3.13"', '"/usr/bin/python3"'))
    ctl.chmod(0o700)
    for filename in ("SKILL.md", "agents/openai.yaml"):
        to = target / filename
        to.parent.mkdir(exist_ok=True)
        shutil.copyfile(source / "context-panel" / filename, to)
    shutil.copytree(source/"vendor", scripts/"vendor", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for filepath in (source/"attribution.py", source/"detail_counts.py", source/"composition.py", source/"session_data.py", source/"git_branches.py", source/"summary.py", source/"autostart.py", binary, update, source/"VERSION"):
        to = scripts / filepath.name
        tmp = to.with_suffix(".installing")
        shutil.copy2(filepath,tmp)
        os.replace(tmp,to)
    # Remove only files installed by our earlier browser version, if unchanged.
    for old in ("panel.py","web/index.html","web/icon.svg","web/style.css","web/ui.js"):
        src,dst=source/old,scripts/old
        if src.is_file() and dst.is_file() and src.read_bytes()==dst.read_bytes():
            dst.unlink()
    if (scripts/"web").is_dir() and not any((scripts/"web").iterdir()):
        (scripts/"web").rmdir()
print("已安装", target)

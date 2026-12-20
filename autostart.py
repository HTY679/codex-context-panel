"""Build and register the per-user observer for the macOS Codex summary."""
from __future__ import annotations
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import json
import time

ROOT=Path(__file__).resolve().parent
HOME=Path.home()
CACHE=HOME/".codex/cache/context-panel"
LABEL="local.codex.context-panel.autostart"
DOMAIN="gui/"+str(os.getuid())
APP=HOME/"Applications/Codex 上下文助手.app"
BIN=APP/"Contents/MacOS/ContextPanelLauncher"
JOB=HOME/"Library/LaunchAgents"/(LABEL+".plist")
STATE=CACHE/"autostart-state.json"
PROMPT=CACHE/"ask-accessibility-once"
CTL="/bin/launchctl"

def agent_config(binary):
    return {"Label":LABEL,"ProgramArguments":[str(binary)],"LimitLoadToSessionType":"Aqua",
            "RunAtLoad":True,"KeepAlive":{"SuccessfulExit":False},"ThrottleInterval":20,
            "ProcessType":"Background","Umask":0o077}

def run(*argv,check=True):
    return subprocess.run(argv,check=check,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)

def registered():
    return run(CTL,"print",DOMAIN+"/"+LABEL,check=False).returncode==0

def unload():
    if registered():
        run(CTL,"bootout",DOMAIN+"/"+LABEL)
    STATE.unlink(missing_ok=True)
    PROMPT.unlink(missing_ok=True)

def install_text(zh, en):
    # Set by the native installer according to the macOS display language.
    return en if os.environ.get('CONTEXT_PANEL_LANG') == 'en' else zh

def check_existing():
    if JOB.is_symlink() or (JOB.exists() and plistlib.loads(JOB.read_bytes()).get("ProgramArguments")!=[str(BIN)]):
        raise SystemExit(install_text("已有同名后台任务，保留原件。",
            "A different background task uses the same name. It was left untouched."))
    if APP.is_symlink() or (APP.exists() and (not BIN.is_file() or
       plistlib.loads((APP/"Contents/Info.plist").read_bytes()).get("CFBundleIdentifier")!=LABEL)):
        raise SystemExit(install_text("已有同名应用，保留原件。",
            "A different app uses the same name. It was left untouched."))

def build():
    source=ROOT/"native/AutoStart.swift"
    if not source.is_file():
        if BIN.is_file():return
        raise SystemExit(install_text("未安装启动助手。",
            "The startup helper is missing."))
    APP.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=APP.parent,prefix=".codex-summary-") as tmp:
        bundle=Path(tmp)/APP.name
        exe=bundle/"Contents/MacOS"/BIN.name
        exe.parent.mkdir(parents=True)
        info={"CFBundleExecutable":BIN.name,"CFBundleName":APP.stem,"CFBundleDisplayName":APP.stem,
              "CFBundleIdentifier":LABEL,"CFBundlePackageType":"APPL","CFBundleVersion":"1",
              "CFBundleShortVersionString":"1.0","LSUIElement":True,"LSMinimumSystemVersion":"13.0",
              "NSAccessibilityUsageDescription":"在 Codex 的摘要区域定位并显示本地上下文用量。"}
        (bundle/"Contents/Info.plist").write_bytes(plistlib.dumps(info))
        subprocess.run(["/usr/bin/swiftc","-O",source,"-o",exe],check=True)
        subprocess.run([exe,"--test"],check=True)
        run("/usr/bin/codesign","--force","--sign","-","--identifier",LABEL,bundle)
        run("/usr/bin/codesign","--verify","--strict",bundle)
        if APP.exists():
            # Retain the installed application identity on normal enable/disable cycles.
            if not "--rebuild" in sys.argv:return
            APP.rename(Path(tmp)/"previous.app")
        bundle.rename(APP)

def state():
    result={"enabled":JOB.is_file(),"loaded":registered()}
    if result["loaded"] and STATE.exists():
        result.update(json.loads(STATE.read_text()))
    return result

def main(action):
    os.umask(0o077)
    CACHE.mkdir(mode=0o700,parents=True,exist_ok=True)
    if action=="status":
        print(json.dumps(state()));return
    check_existing()
    if action=="disable":
        unload()
        JOB.unlink(missing_ok=True)
        print(json.dumps(state()));return
    if action not in ("enable","reload","authorize"):
        raise SystemExit("使用 enable、status、authorize、reload 或 disable")
    if not BIN.is_file() or "--rebuild" in sys.argv:
        build()
    if registered() and action=="enable" and "--rebuild" not in sys.argv:
        print(json.dumps(state()));return
    unload()
    JOB.parent.mkdir(exist_ok=True,parents=True)
    JOB.write_bytes(plistlib.dumps(agent_config(BIN)))
    run("/usr/bin/plutil","-lint",JOB)
    if action=="authorize":PROMPT.touch()
    run(CTL,"bootstrap",DOMAIN,JOB)
    for _ in range(40):
        if STATE.exists() and state().get("state")!="starting":break
        time.sleep(.12)
    print(json.dumps(state()))

if __name__=="__main__":
    main(sys.argv[1] if len(sys.argv)>1 else "status")

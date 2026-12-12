"""Build a self-contained Windows x64 MSI from Electron's win-unpacked output.

Requires Windows Python 3.12 (the standard-library msilib module). This fallback
does not need NSIS or a network connection. It uses its own MSI upgrade family and
a separate per-user installation directory to avoid modifying existing NSIS installs.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
import uuid
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning, module=".*")
import msilib as m
from msilib import schema, sequence, text

ROOT = Path(__file__).resolve().parent
UPGRADE_UUID = uuid.UUID("180e8e4a-8a3d-4cae-b77b-fa7a50135e61")


def guid(name: str) -> str:
    return "{" + str(uuid.uuid5(UPGRADE_UUID, name)).upper() + "}"


def build(payload: Path, output: Path, version: str) -> None:
    if not m.AMD64:
        raise RuntimeError("Use Windows x64 Python 3.12")
    for path in ["ANNIE.exe", "resources/app.asar",
                 "resources/backend/continuum-backend.exe",
                 "resources/backend/_internal/skills/weekly-report/SKILL.md"]:
        if not (payload / path).is_file():
            raise FileNotFoundError(payload / path)

    product_code = guid("product:" + version)
    upgrade_code = "{" + str(UPGRADE_UUID).upper() + "}"
    db = m.init_database(str(output), schema, "ANNIE", product_code,
                         version, "liutianyu12345")
    summary = db.GetSummaryInformation(10)
    # Compressed original media, long names, UAC-compliant per-user package.
    summary.SetProperty(m.PID_WORDCOUNT, 10)
    summary.SetProperty(m.PID_PAGECOUNT, 500)
    summary.SetProperty(m.PID_COMMENTS, "ANNIE self-contained Windows x64 installer")
    summary.Persist()
    m.add_tables(db, sequence)
    m.add_tables(db, text)

    def add(table, *rows):
        m.add_data(db, table, list(rows))

    add("Property",
        ("UpgradeCode", upgrade_code),
        ("SecureCustomProperties", "ANNIE_OLDER;ANNIE_NEWER;INSTALLDIR"),
        ("ARPPRODUCTICON", "AnnieIcon"),
        ("ARPNOMODIFY", "1"),
        ("DISABLEADVTSHORTCUTS", "1"),
        ("DefaultUIFont", "DefaultFont"))
    add("Icon", ("AnnieIcon", m.Binary(str(ROOT / "desktop/build/icon.ico"))))
    add("TextStyle", ("DefaultFont", "Segoe UI", 9, None, 0),
        ("HeadingFont", "Segoe UI", 13, None, 1))
    add("LaunchCondition", ("VersionNT64", "ANNIE requires 64-bit Windows."),
        ("NOT ANNIE_NEWER", "A newer ANNIE MSI version is installed."))
    # This upgrade family only targets packages built by this script.
    add("Upgrade", (upgrade_code, None, version, None, 1, None, "ANNIE_OLDER"),
        (upgrade_code, version, None, None, 2, None, "ANNIE_NEWER"))
    view = db.OpenView("UPDATE InstallExecuteSequence SET Sequence=1501 WHERE Action='RemoveExistingProducts'")
    view.Execute(None)
    view.Close()

    add("Directory",
        ("TARGETDIR", None, "SourceDir"),
        ("LocalAppDataFolder", "TARGETDIR", "."),
        ("ProgramsDir", "LocalAppDataFolder", "Programs"),
        ("INSTALLDIR", "ProgramsDir", "ANNIEMSI|ANNIE-MSI"),
        ("ProgramMenuFolder", "TARGETDIR", "."),
        ("DesktopFolder", "TARGETDIR", "."))
    add("Feature", ("Main", None, "ANNIE", "Desktop assistant and local backend",
                    1, 1, "INSTALLDIR", 0))

    cab_files = []
    directories = {Path("."): "INSTALLDIR"}
    dir_rows, component_rows, registry_rows, feature_rows = [], [], [], []
    file_rows = []
    exe_id = None

    def shortname(name: str, index: int) -> str:
        # Unique DOS names within each directory, actual names are kept intact.
        return f"F{index:07d}" + (("." + name.rsplit(".", 1)[-1][:3].upper())
                                  if "." in name and name.rsplit(".", 1)[-1][:3].isalnum() else "")

    def dirname(name: str, index: int) -> str:
        if len(name) <= 8 and name.isalnum():
            return name
        return f"D{index:07d}|{name}"

    def add_dir(rel: Path) -> str:
        if rel in directories:
            return directories[rel]
        parent = add_dir(rel.parent)
        n = len(directories)
        ident = f"D{n:05d}"
        directories[rel] = ident
        dir_rows.append((ident, parent, dirname(rel.name, n)))
        return ident

    # Components use a per-user registry key path; MSI tracks files and removes
    # them on uninstall without touching the application's external data folders.
    for file in sorted(payload.rglob("*")):
        if not file.is_file():
            continue
        rel = file.relative_to(payload)
        d = add_dir(rel.parent)
        n = len(file_rows) + 1
        f, c, reg = f"F{n:05d}", f"C{n:05d}", f"R{n:05d}"
        component_rows.append((c, guid("file:" + version + ":" + rel.as_posix()),
                               d, 260, None, reg))
        registry_rows.append((reg, 1, r"Software\ANNIE\MSI\Components",
                              c, version, c))
        feature_rows.append(("Main", c))
        file_rows.append((f, c, shortname(file.name, n) + "|" + file.name,
                          file.stat().st_size, None, None, 512, n))
        cab_files.append((str(file), f))
        if rel.as_posix() == "ANNIE.exe":
            exe_id = f
    assert exe_id

    # Separate managed shortcuts from older NSIS installations.
    component_rows.append(("Shortcuts", guid("shortcuts:" + version),
                           "INSTALLDIR", 260, None, "ShortcutReg"))
    registry_rows.append(("ShortcutReg", 1, r"Software\ANNIE\MSI",
                          "InstalledVersion", version, "Shortcuts"))
    feature_rows.append(("Main", "Shortcuts"))
    add("Shortcut",
        ("DesktopShortcut", "DesktopFolder", "ANNIEMSI|ANNIE (MSI)", "Shortcuts",
         "[#" + exe_id + "]", None, "ANNIE local project assistant", None,
         "AnnieIcon", 0, 1, "INSTALLDIR"),
        ("StartShortcut", "ProgramMenuFolder", "ANNIEMSI|ANNIE (MSI)", "Shortcuts",
         "[#" + exe_id + "]", None, "ANNIE local project assistant", None,
         "AnnieIcon", 0, 1, "INSTALLDIR"))
    for table, rows in [("Directory", dir_rows), ("Component", component_rows),
                        ("Registry", registry_rows), ("FeatureComponents", feature_rows),
                        ("File", file_rows)]:
        m.add_data(db, table, rows)

    # Simple MSI-native setup UI. The install directory can also be overridden
    # with INSTALLDIR=... on the msiexec command line.
    def dlg(name, title, first, default, cancel, attrs=3):
        return m.Dialog(db, name, 50, 50, 370, 225, attrs, title, first, default, cancel)

    welcome = dlg("WelcomeDialog", "ANNIE Setup", "FolderEdit", "Install", "Cancel")
    welcome.text("Header", 18, 15, 336, 22, 3, r"{\HeadingFont}Install ANNIE " + version)
    welcome.text("Desc", 18, 45, 334, 38, 3,
                 "Install the desktop assistant with its self-contained local backend. Existing project data is kept.")
    welcome.text("FolderLabel", 18, 100, 330, 16, 3, "Installation folder:")
    welcome.control("FolderEdit", "PathEdit", 18, 119, 334, 18, 3, "INSTALLDIR", None, "Install", None)
    welcome.line("Line", 0, 195, 370, 1)
    install = welcome.pushbutton("Install", 230, 202, 65, 16, 3, "Install", "Cancel")
    install.event("SetTargetPath", "INSTALLDIR", "1", 1)
    install.event("EndDialog", "Return", "1", 2)
    cancel = welcome.pushbutton("Cancel", 303, 202, 55, 16, 3, "Cancel", "FolderEdit")
    cancel.event("EndDialog", "Exit")

    # Standard terminal dialogs used by the MSI UI sequence.
    for name, title, desc in [
        ("ExitDialog", "ANNIE installed", "Setup has completed successfully."),
        ("FatalError", "Setup failed", "ANNIE setup did not complete. Existing project data is unchanged."),
        ("UserExit", "Setup cancelled", "ANNIE setup was cancelled.")]:
        d = dlg(name, title, "Finish", "Finish", "Finish")
        d.text("Header", 20, 18, 328, 28, 3, r"{\HeadingFont}" + title)
        d.text("Desc", 20, 65, 328, 55, 3, desc)
        btn = d.pushbutton("Finish", 286, 202, 69, 16, 3, "Finish", "Finish")
        btn.event("EndDialog", "Return")

    # Progress dialog is modeless while ExecuteAction runs.
    progress = dlg("ProgressDialog", "ANNIE Setup", "Cancel", "Cancel", "Cancel", 1)
    progress.text("Title", 18, 18, 334, 24, 3, r"{\HeadingFont}Installing ANNIE")
    action = progress.text("Action", 18, 75, 334, 22, 3, "Preparing files...")
    action.mapping("ActionText", "Text")
    bar = progress.control("Bar", "ProgressBar", 18, 108, 334, 12, 65537, None, None, None, None)
    bar.mapping("SetProgress", "Progress")
    p_cancel = progress.pushbutton("Cancel", 302, 202, 55, 16, 3, "Cancel", "Cancel")
    p_cancel.event("EndDialog", "Exit")
    add("InstallUISequence",
        ("WelcomeDialog", "NOT Installed AND UILevel = 5", 1250),
        ("ProgressDialog", "UILevel > 2", 1290))

    print(f"Compressing {len(cab_files)} files into MSI cabinet...", flush=True)
    with tempfile.TemporaryDirectory(prefix="annie-msi-", dir=output.parent) as scratch:
        cab = Path(scratch) / "payload.cab"
        m.FCICreate(str(cab), cab_files)
        add("Media", (1, len(cab_files), None, "#payload.cab", None, None))
        m.add_stream(db, "payload.cab", str(cab))
        db.Commit()
    db.Close()
    print(f"Created {output} ({output.stat().st_size / 1024**2:.1f} MiB)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path, default=ROOT / "desktop/release/win-unpacked")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    version = json.loads((ROOT / "desktop/package.json").read_text(encoding="utf-8"))["version"]
    output = args.output or ROOT / f"desktop/release/ANNIE-Setup-{version}.msi"
    # Build to a neighboring temporary file, preserving any existing installer.
    output = output.resolve()
    temp = output.with_name(output.stem + ".building.msi")
    build(args.payload.resolve(), temp, version)
    temp.replace(output)
    print(output)


if __name__ == "__main__":
    main()


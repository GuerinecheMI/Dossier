# The Windows installer

`Dossier-Setup.exe` holds Dossier and Python, so nothing else has to be installed.

| | |
|---|---|
| Program | `%LOCALAPPDATA%\Programs\Dossier`, for one user, without administrator rights |
| Data | `%LOCALAPPDATA%\Dossier`. An update never touches it, and an uninstall deletes it only if the person says so |
| Python | The official embeddable package from python.org, at one version whose checksum is in `tools/build_installer.py`. Only one line is added to its path file, so that it finds Dossier |
| Icons | Start menu, and by choice the desktop and automatic start |

The installer isn't signed, so Windows warns about it until enough people have used it.

## Build it

On Windows, with [Inno Setup 6](https://jrsoftware.org/isinfo.php):

```
python tools/build_installer.py
```

It writes `dist/Dossier-Setup.exe`. On GitHub, the Installer workflow builds it for every pull request, tests it, and keeps it for download on the run's page. When a release is published, the workflow
adds the installer and the full extension's ZIP to it.

## Test it

`python tests/windows/installer.py dist/Dossier-Setup.exe` installs, starts, updates and removes Dossier for real, and sends a sample application with the installed copy. It uses the real folders and
port 8765, so it only runs on GitHub's machines, or on a spare one with `DOSSIER_SPARE_PC=1`.

## A newer Python

Change the version and the checksum in `tools/build_installer.py`. Both are on the release's page at python.org.

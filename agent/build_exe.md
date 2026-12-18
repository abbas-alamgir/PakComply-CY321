# Building the PakComply agent

The agent is plain Python 3.12+ with the standard library only.

## Windows executable

```powershell
cd agent
py -m pip install pyinstaller
py -m PyInstaller --onefile --name pakcomply-agent --hidden-import checks_windows pakcomply_agent.py
copy ..\docs\agent_privacy.md dist\
copy install_windows.ps1 dist\
```

`dist\` now holds `pakcomply-agent.exe`, `install_windows.ps1` and
`agent_privacy.md`. Ship the three files together.

## Code signing

Release builds are signed with Authenticode. This needs a code-signing
certificate that the owner provides; it is never committed to the repository.

```powershell
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a dist\pakcomply-agent.exe
signtool verify /pa dist\pakcomply-agent.exe
```

## Install on a computer

1. In PakComply, open **Devices** and create an enrolment code (an admin or
   engineer can do this; codes last 24 hours).
2. On the computer, in an elevated PowerShell next to the three files:

   ```powershell
   .\install_windows.ps1 -Server https://pakcomply.example.pk -Code ABCD-EFGH-JKLM
   ```

3. `pakcomply-agent show` prints exactly what is sent, without sending it.
4. To remove it: `.\install_windows.ps1 -Uninstall`, then retire the device
   in PakComply so its token stops working.

## Run from source (development)

```powershell
py agent\pakcomply_agent.py enroll --server http://localhost:8000 --code ABCD-EFGH-JKLM
py agent\pakcomply_agent.py report
```

Plain `http://` is accepted only for a server on the same computer.
## macOS and Linux (Phase 8)

Build on each operating system (PyInstaller does not cross-compile):

```sh
pip install pyinstaller
pyinstaller --onefile --name pakcomply-agent pakcomply_agent.py \
  --hidden-import checks_macos --hidden-import checks_linux --hidden-import checks_posix
```

Install with `sudo ./install_macos.sh --server URL --code CODE` (a launchd job,
every 6 hours) or `sudo ./install_linux.sh --server URL --code CODE` (a
systemd timer, every 6 hours). Both show `agent_privacy.md` first and keep the
token in a folder only root can read. `--uninstall` removes everything.

Release builds for macOS are signed with a Developer ID certificate that the
owner provides (`codesign --sign "Developer ID Application: ..." --options runtime`)
and notarised with `xcrun notarytool`.

| Check | macOS | Linux |
|---|---|---|
| disk_encryption | `fdesetup status` (FileVault) | `lsblk --json` (root inside LUKS/crypt) |
| os | `sw_vers` | `/etc/os-release` |
| last_patch_date | `softwareupdate --history` | dpkg, rpm or pacman database time |
| firewall | `socketfilterfw --getglobalstate` | `ufw status`, else `firewall-cmd --state` |
| antivirus | XProtect (built in) + `spctl --status` | ClamAV daemon and database age |
| screen_lock | `sysadminctl -screenLock status` + screen saver idle time | GNOME `idle-delay` + `lock-enabled` |
| local_admins | `dscl . -read /Groups/admin` | `getent group sudo` / `wheel` |

A check that needs more rights, or a tool that is missing, is sent as
`{"status": "unknown"}` and becomes `needs_evidence`, never `fail`.

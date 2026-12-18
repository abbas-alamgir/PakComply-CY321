# PakComply agent: what it collects

The PakComply agent checks the security settings of this computer so your
organisation can show it protects personal data (Personal Data Protection
Bill 2023, s.9(2)(b), security of equipment). It only **reads settings**. It
changes nothing on the computer.

## What it sends, every 6 hours

| Item | Where it comes from |
|---|---|
| Computer name, Windows version and build | `Win32_OperatingSystem` |
| Whether the C: drive is encrypted (BitLocker or Device Encryption) | `Get-BitLockerVolume`, `Win32_EncryptableVolume` |
| Date of the last installed Windows update | Windows Update history |
| Whether the firewall is on for each network profile | `Get-NetFirewallProfile` |
| Whether antivirus and real-time protection are on, and the date of the last signature update | `Get-MpComputerStatus` |
| The screen-lock timeout and whether a password is needed to unlock | Windows registry (screen-lock policy and screen-saver settings) |
| The names of the accounts in the local Administrators group | `Get-LocalGroupMember` |
| The agent version | the agent |

On **macOS** the same items come from `sw_vers`, `fdesetup status`
(FileVault), `softwareupdate --history`, the application firewall state,
Gatekeeper and the XProtect bundle date, the screen-lock settings, and the
`admin` group. On **Linux** they come from `/etc/os-release`, `lsblk` (LUKS),
the package database's last change time, `ufw` or `firewalld`, ClamAV if
installed, GNOME screen-lock settings, and the `sudo` / `wheel` groups.

If you gave one at installation, your work email address is stored with the
device so tasks can be assigned to you.

## What it never reads

- No files, documents, photos or email.
- No passwords, keys or browser data, and no browsing history.
- No screenshots, keystrokes, location or camera.
- No list of installed programs or running processes.

## How it is protected

- Data is sent over HTTPS only.
- The computer authenticates with its own token. PakComply stores only a hash
  of it. The token file can be read only by SYSTEM and Administrators (Windows) or root (macOS, Linux).
- When your organisation retires the device, the token stops working.

## Seeing and removing it

- `pakcomply-agent show` prints exactly what would be sent, without sending it.
- To uninstall: `install_windows.ps1 -Uninstall` from an elevated PowerShell.
- Questions: contact your organisation's data protection officer.

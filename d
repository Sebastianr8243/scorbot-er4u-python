Read-only job. Don't move the arm, don't run any robot program, and don't edit, delete or install anything. You may write only the one report file named at the end. Collect the facts below and write them into C:\scratch\lab-report.md. Show file contents as text, and mark anything you couldn't find as "not found".

1. Repo: find the openScorbot or scorbot-er4u-python checkout(s). For each one, give the path, git status --short, the branch, git log --oneline -5, and which Python venv it uses.
2. Old lab logs: list every folder named logs\lab-* and every .jsonl or .log file changed on 2026-11-12 or 2026-11-13, anywhere under the user folders, the repo or C:\scratch. Copy them all into C:\scratch\nov-logs\, keeping the folder structure. For the vendor Home run that failed with error 201, paste the last 80 lines of its log into the report.
3. Driver DLL: find every USBC.dll on the PC. For each, give the path, size, date and SHA-256 (Get-FileHash).
4. Vendor config: next to the DLL that is actually used (probably C:\scratch\bin), list the files. Paste the full text of ROB_4u.INI, ER4CONF.INI and every ER4Ax*.ini, plus any other .ini there. List the folders inside Par\. Search all of them for SystemType, Fine, ImpactCond, MaxDistance and HomingSeq.
5. Driver's own log: USBC.dll writes text lines like "Begin of the homing" and "End of the homing". Search the PC for files containing "Begin of the homing" or "Home switch is Off" (check the DLL folder, C:\scratch, %TEMP%, %APPDATA% and ProgramData). For each file found, give its path and paste the last 200 lines. This is the most important item.
6. Tools: give the 32-bit Python path and --version. Is frida installed (frida --version)? Does C:\usbc_capture exist?
7. USB device: run pnputil /enum-devices /connected and filter for VID_09F1. Give the driver name and oem*.inf for it.

Then zip C:\scratch\lab-report.md and C:\scratch\nov-logs\ into C:\scratch\lab-info.zip.

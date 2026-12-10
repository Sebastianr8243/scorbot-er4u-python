param([string]$Device = "\\.\USBPcap1")
# Records the USB traffic of every device on one root hub while SCORBASE homes the arm. Run as Administrator.
# Wireshark's USBPcap extcap is not installed on this PC, so dumpcap cannot see USBPcap; USBPcapCMD writes the file.
$ErrorActionPreference = "Stop"
$usbpcap = "C:\Program Files\USBPcap\USBPcapCMD.exe"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators')
if (-not $admin) { throw "Not running as Administrator: right-click PowerShell, Run as administrator." }
$out = Join-Path (Join-Path (Split-Path $PSScriptRoot -Parent) "logs") ("intelitek-home-{0:yyyyMMddTHHmmss}.pcap" -f (Get-Date))
if (Test-Path $out) { throw "$out already exists; move or rename it first." }
Write-Host "Capturing all devices on $Device  ->  $out"
$p = Start-Process -FilePath $usbpcap -ArgumentList @("-d", $Device, "-A", "--inject-descriptors", "-o", "`"$out`"") -PassThru -WindowStyle Minimized
Start-Sleep -Seconds 2
if ($p.HasExited) { throw "USBPcapCMD exited at once (code $($p.ExitCode)). Try -Device \\.\USBPcap2." }
Write-Host ""
Write-Host "NOW: open SCORBASE, connect, run a full Home (hand on the red stop), wait 5 s, close SCORBASE."
Read-Host "Then press Enter here to stop the capture"
Stop-Process -Id $p.Id
Start-Sleep -Seconds 1
Get-Item $out | Format-List FullName, Length, LastWriteTime
Write-Host "Done. If Length is only a few hundred bytes the controller is on another hub: rerun with -Device \\.\USBPcap2."
Write-Host "Commit the filtered capture (see docs/lab/USB_CAPTURE.md)."

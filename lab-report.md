# Lab report (read-only collection)
Generated 2026-12-04T14:44:52 on SE1-172-04

Found: C:\Users\englab\robot\scorbot-er4u-python (openScorbot\ inside it is a package folder, not a separate checkout). No other checkout found under C:\Users, C:\scratch or C:\ (depth 3).

**Path:** C:\Users\englab\robot\scorbot-er4u-python

**Branch:**

```
stack2
```
**git status --short:**

```
?? logs/
```
**git log --oneline -5:**

```
a605de2 Merge pull request #249 from Sebastianr8243/faithful-home
d4397b8 Merge remote-tracking branch 'origin/stack2' into faithful-home
216da1a Home: bound the post-drive drain by the axis MaxTime
14a45d4 Home: stall check, drain and fine search exactly as USBC.dll does
39acfe9 WIP: Home copies USBC.dll checks only (#246 rows 1-4, 7)
```
**Python venv:** C:\Users\englab\robot\scorbot-er4u-python\.venv

```
Python 3.12.5
```
```
home = C:\Users\englab\AppData\Local\Programs\Python\Python312
include-system-site-packages = false
version = 3.12.5
executable = C:\Users\englab\AppData\Local\Programs\Python\Python312\python.exe
command = C:\Users\englab\AppData\Local\Programs\Python\Python312\python.exe -m venv C:\Users\englab\robot\scorbot-er4u-python\.venv
```
**logs\lab-* folders:**

```
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261112T230749
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261112T230820
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261112T231127
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T011536
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T013323
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T013359
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T014114
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T014314
```
**Other lab-* folders elsewhere (C:\Users, C:\scratch):**

```
C:\scratch\nov-logs\repo\logs\lab-20261112T230749
C:\scratch\nov-logs\repo\logs\lab-20261112T230820
C:\scratch\nov-logs\repo\logs\lab-20261112T231127
C:\scratch\nov-logs\repo\logs\lab-20261113T011536
C:\scratch\nov-logs\repo\logs\lab-20261113T013323
C:\scratch\nov-logs\repo\logs\lab-20261113T013359
C:\scratch\nov-logs\repo\logs\lab-20261113T014114
C:\scratch\nov-logs\repo\logs\lab-20261113T014314
```
**Copied to C:\scratch\nov-logs (repo\ and scratch\ subfolders keep the relative structure):**

```
C:\Users\englab\robot\scorbot-er4u-python\logs\probe-read5s.jsonl -> C:\scratch\nov-logs\repo\logs\probe-read5s.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\probe-reads.jsonl -> C:\scratch\nov-logs\repo\logs\probe-reads.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\probe-reads1.jsonl -> C:\scratch\nov-logs\repo\logs\probe-reads1.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\server-20261112-145247.jsonl -> C:\scratch\nov-logs\repo\logs\server-20261112-145247.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261112T230749\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261112T230749\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261112T230820\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261112T230820\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261112T231127\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261112T231127\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T011536\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261113T011536\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T013323\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261113T013323\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T013359\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261113T013359\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T014114\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261113T014114\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T014114\bring-up\real-20261113T014118-74171845.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261113T014114\bring-up\real-20261113T014118-74171845.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T014314\lab-day.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261113T014314\lab-day.jsonl
C:\Users\englab\robot\scorbot-er4u-python\logs\lab-20261113T014314\bring-up\real-20261113T014317-7f5c87b3.jsonl -> C:\scratch\nov-logs\repo\logs\lab-20261113T014314\bring-up\real-20261113T014317-7f5c87b3.jsonl
C:\scratch\bin\SCBS.LOG -> C:\scratch\nov-logs\scratch\bin\SCBS.LOG
C:\scratch\bin\USBC.LOG -> C:\scratch\nov-logs\scratch\bin\USBC.LOG
```
_Not copied on purpose: unrelated .log/.jsonl files changed on those days under AppData (Chrome, Teams, OneDrive, VS Code, Box, Copilot session events). They are not robot logs and contain browsing/chat data. Say if you want them._

**Vendor Home that failed with error 201:** the only match is a home_failed event (method vendor) in logs\lab-20261113T014114\bring-up\real-20261113T014118-74171845.jsonl. Last 80 lines of that file (each line cut to 700 chars):

```
{"event": "ladder_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089931187000000, "timestamp_utc": "2026-11-13T01:41:18.821790+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "options": {"simulate": false, "transport": "auto", "logs": "C:\\Users\\englab\\robot\\scorbot-er4u-python\\logs\\lab-20261113T014114\\bring-up", "online": true, "joint": "base", "velocity_jog": true, "stream": false, "stream_seconds": 3, "adaptive_pacing": false, "latency_ms": 0, "speed_pct": 25}}
{"event": "step_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089931187000000, "timestamp_utc": "2026-11-13T01:41:18.821790+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "step": "probe"}
{"event": "transport", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089931531000000, "timestamp_utc": "2026-11-13T01:41:19.167097+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "used": "device_file"}
{"event": "command_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089934828000000, "timestamp_utc": "2026-11-13T01:41:22.463763+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "payload": [16, 1, 1]}
{"event": "command_complete", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935375000000, "timestamp_utc": "2026-11-13T01:41:23.004432+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "payload": [16, 1, 1]}
{"event": "connect", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935375000000, "timestamp_utc": "2026-11-13T01:41:23.004432+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "state": {"timestamp_utc": "2026-11-13T01:41:23.004432+00:00", "encoder_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 1, "gripper": 1}, "controller_error_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 0, "gripper": 0}, "home_switch_bits": 1, "connected": true, "enabled": false, "homed": false, "fault": null, "packet_index": 212, "host_monotonic_ns": 208993 ...[cut]
{"event": "probe", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935375000000, "timestamp_utc": "2026-11-13T01:41:23.014175+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "state": {"timestamp_utc": "2026-11-13T01:41:23.014175+00:00", "encoder_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 1, "gripper": 1}, "controller_error_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 0, "gripper": 0}, "home_switch_bits": 1, "connected": true, "enabled": false, "homed": false, "fault": null, "packet_index": null, "host_monotonic_ns": null, " ...[cut]
{"event": "step_pass", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935390000000, "timestamp_utc": "2026-11-13T01:41:23.028602+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "step": "probe", "before": null, "after": {"timestamp_utc": "2026-11-13T01:41:23.028602+00:00", "encoder_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 1, "gripper": 1}, "controller_error_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 0, "gripper": 0}, "home_switch_bits": 1, "connected": true, "enabled": false, "homed": false, "fault": null, "packet_index ...[cut]
{"event": "step_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935390000000, "timestamp_utc": "2026-11-13T01:41:23.028602+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "step": "enable motors"}
{"event": "command_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935421000000, "timestamp_utc": "2026-11-13T01:41:23.058927+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "payload": [17, 1, 1]}
{"event": "command_complete", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935546000000, "timestamp_utc": "2026-11-13T01:41:23.186933+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "payload": [17, 1, 1]}
{"event": "step_pass", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935546000000, "timestamp_utc": "2026-11-13T01:41:23.186933+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "step": "enable motors", "before": {"timestamp_utc": "2026-11-13T01:41:23.042914+00:00", "encoder_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 1, "gripper": 1}, "controller_error_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 0, "gripper": 0}, "home_switch_bits": 1, "connected": true, "enabled": false, "homed": false, "fault": null, "packet_index": 215, ...[cut]
{"event": "step_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089935546000000, "timestamp_utc": "2026-11-13T01:41:23.186933+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "step": "Home"}
{"event": "home_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089949296000000, "timestamp_utc": "2026-11-13T01:41:36.929352+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "method": "vendor", "controller_version": 0, "wrist_homed": true, "gripper_homed": true, "state": {"timestamp_utc": "2026-11-13T01:41:36.929352+00:00", "encoder_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 1, "gripper": 1}, "controller_error_counts": {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 0, "gripper": 0}, "home_switch_bits": 1, "connected": true, "enab ...[cut]
{"event": "command_start", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089949296000000, "timestamp_utc": "2026-11-13T01:41:36.929352+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "payload": [22, "VendorHomeSource", 0]}
{"event": "disable_after_error", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089952187000000, "timestamp_utc": "2026-11-13T01:41:39.825560+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "result": 0}
{"event": "command_error", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089952187000000, "timestamp_utc": "2026-11-13T01:41:39.825560+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "payload": [22, "VendorHomeSource", 0], "error": "Legacy controller returned error code 1"}
{"event": "motion_trace", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089952187000000, "timestamp_utc": "2026-11-13T01:41:39.825560+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "joint": "vendor_home", "kept": "last", "packets": [{"direction": "out", "host_monotonic_ns": 2089949312000000, "hex": "250000004f0254000000000000000000000000000000000000000000010000000100000000000000000000000000000000000000000000000000000000000000"}, {"direction": "in", "host_monotonic_ns": 2089949328000000, "hex": "0a0d0800000100000000000000000000000000ffff7f0000ffff7f0000ffff7f0000ffff7f000000008000000000800000ffff7f0000fff ...[cut]
{"event": "home_failed", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089952187000000, "timestamp_utc": "2026-11-13T01:41:39.825560+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "method": "vendor", "error": "Vendor home failed on the elbow (error 201): 201: impact flag 0x02 while searching elbow. Motors-off was sent but is not confirmed (it needs a live USB link): check the MOTORS LED. The counters may be partly zeroed: create a new Scorbot before continuing, and use the physical stop if the arm is moving", "code": 201, "axis": 2, "messages": 107, "lag_first": 28, "lag_max": 41}
{"event": "stop_requested", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089952187000000, "timestamp_utc": "2026-11-13T01:41:39.825560+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33"}
{"event": "step_fail", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089952187000000, "timestamp_utc": "2026-11-13T01:41:39.825560+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "step": "Home", "error": "Vendor home failed on the elbow (error 201): 201: impact flag 0x02 while searching elbow. Motors-off was sent but is not confirmed (it needs a live USB link): check the MOTORS LED. The counters may be partly zeroed: create a new Scorbot before continuing, and use the physical stop if the arm is moving", "before": {"timestamp_utc": "2026-11-13T01:41:23.197372+00:00", "encoder_counts": {"base": 0, "shoulde ...[cut]
{"event": "ladder_end", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089953078000000, "timestamp_utc": "2026-11-13T01:41:40.708752+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "passed": false}
```
**The full text of the home_failed line:**

```
{"event": "home_failed", "label": "REAL", "data_source": "real", "simulated": false, "host_monotonic_ns": 2089952187000000, "timestamp_utc": "2026-11-13T01:41:39.825560+00:00", "motion_source_sha256": "b50dc85d6ed05a21e2e038541c9825e4c03b71ed4310107852aae7b264799a33", "method": "vendor", "error": "Vendor home failed on the elbow (error 201): 201: impact flag 0x02 while searching elbow. Motors-off was sent but is not confirmed (it needs a live USB link): check the MOTORS LED. The counters may be partly zeroed: create a new Scorbot before continuing, and use the physical stop if the arm is moving", "code": 201, "axis": 2, "messages": 107, "lag_first": 28, "lag_max": 41}
```
**Other lab-day results (summary):** T failed x3 on 2026-11-12 (read_timeout_check), T 'finding' 11-13 01:15, S/P skipped/interrupted, G failed 01:41 (home_failed above) and 01:43 (probe: controller reports position error counts, shoulder 3).

Scan limited because a full-drive scan hung: C:\scratch; C:\Users\englab\robot; C:\Users\englab\Desktop; C:\Users\englab\Documents; C:\Users\englab\Downloads; C:\Users\englab\OneDrive; C:\Intelitek. A USBC.dll elsewhere would be missed.

```
C:\scratch\bin\USBC.dll | 532576 bytes | 06/11/2014 18:39:12 | SHA256 6118465D2AB2AAA33D72BB85FDF63DB9B9CB601DE7185B1FEEEBBA97F7BBD821
C:\Intelitek\SCORBASE\BIN\USBC.dll | 532576 bytes | 06/11/2014 18:39:12 | SHA256 6118465D2AB2AAA33D72BB85FDF63DB9B9CB601DE7185B1FEEEBBA97F7BBD821
C:\Intelitek\SCORBASE\Programming Interface\Demo application2\ToWwwroot\robonet\USBC.dll | 450560 bytes | 01/16/2002 11:16:38 | SHA256 7BA5DBB164A7FEC81C37FC83FCE08636CBBB1B8F9DB9A80F401C3FFAA62091AF
C:\Intelitek\SCORBASE\Programming Interface\Manual Movement\Visual Studio 2008\Debug\USBC.dll | 1138749 bytes | 07/30/2009 19:18:12 | SHA256 71AB9AFA58F5B8FE73DE61BDE0BAACA3F0242B56FA19F96B0FCDE1B4F619710C
C:\Intelitek\SCORBASE\Programming Interface\Manual Movement\Visual Studio 2008\Release\USBC.dll | 471040 bytes | 07/30/2009 19:18:18 | SHA256 1F7A5FCA23799533F7CFD542CA6A87C5180673AD50F8628753AFB935514390F0
C:\Intelitek\SCORBASE\Programming Interface\Manual Movement\Visual Studio 6\Debug\USBC.dll | 1138749 bytes | 07/30/2009 19:18:12 | SHA256 71AB9AFA58F5B8FE73DE61BDE0BAACA3F0242B56FA19F96B0FCDE1B4F619710C
C:\Intelitek\SCORBASE\Programming Interface\Manual Movement\Visual Studio 6\Release\USBC.dll | 471040 bytes | 07/30/2009 19:18:18 | SHA256 1F7A5FCA23799533F7CFD542CA6A87C5180673AD50F8628753AFB935514390F0
```
The DLL actually used: **C:\scratch\bin\USBC.dll** (the lab day / server use --dll-dir C:\scratch\bin).

**Files in C:\scratch\bin (non-.pyd):**

```
         1 10/20/2026 5:18:41 PM CHAR
         1 10/20/2026 5:18:41 PM Demo
         1 10/20/2026 5:18:41 PM Driver
         1 10/20/2026 5:18:41 PM Par
         1 10/20/2026 5:18:42 PM Registration_files
         1 10/20/2026 5:18:42 PM Resource
      1237 9/13/2009 11:10:58 AM ASRS2_36CONF.INI
      1213 9/13/2009 11:10:58 AM ASRS36CONF.INI
    364544 9/13/2009 11:10:58 AM C4DLL.DLL
      1126 9/13/2009 11:10:58 AM Er2conf.ini
      1925 9/13/2009 11:10:58 AM Er3DSim.pol
      1906 9/13/2009 11:10:58 AM Er3DSim.VIT
      1128 11/12/2026 2:52:47 PM ER4CONF.INI
     67968 10/19/2009 11:03:50 AM IEXPLORE.EXE
       299 9/13/2009 11:10:58 AM ilicnet.ini
      1612 5/30/2018 4:20:28 PM LANGUAGE.INI
   3507568 6/11/2025 5:39:28 PM libcrypto-3.dll
     35088 6/11/2025 5:39:16 PM libffi-8.dll
    638456 6/11/2025 5:39:16 PM libssl-3.dll
     33861 6/11/2025 5:39:16 PM LICENSE.txt
    568250 6/11/2025 5:39:16 PM python.cat
    103392 6/11/2025 5:39:16 PM python.exe
     71136 6/11/2025 5:39:16 PM python3.dll
   5499872 6/11/2025 5:39:16 PM python313.dll
   3775881 6/11/2025 5:39:46 PM python313.zip
        80 6/11/2025 5:39:46 PM python313._pth
    101856 6/11/2025 5:39:16 PM pythonw.exe
    221937 1/9/2013 11:44:18 AM Registration.htm
       126 5/30/2018 4:22:43 PM SCBS.BAK
     60741 12/19/2013 2:53:02 PM Scbs.eng
     63817 12/19/2013 2:53:02 PM Scbs.ger
      1535 11/12/2026 2:52:47 PM Scbs.ini
     56845 12/19/2013 2:53:02 PM Scbs.KOR
       126 10/13/2026 3:34:35 PM SCBS.LOG
     62899 12/19/2013 2:53:02 PM Scbs.pol
     64935 12/19/2013 2:53:02 PM Scbs.por
     63340 12/19/2013 2:53:02 PM Scbs.spn
     64012 12/19/2013 2:53:02 PM Scbs.VIT
     27422 3/4/2014 1:49:38 PM SCBS1.ENG
     30995 3/4/2014 1:49:38 PM Scbs1.ger
     24921 3/4/2014 1:49:38 PM Scbs1.KOR
     29488 3/4/2014 1:49:38 PM Scbs1.pol
     31004 3/4/2014 1:49:38 PM Scbs1.por
     30024 3/4/2014 1:49:38 PM Scbs1.spn
     27019 3/4/2014 1:49:38 PM Scbs1.VIT
      7450 12/19/2013 2:53:02 PM ScbsPar.eng
      8530 12/19/2013 2:53:02 PM ScbsPar.ger
      5905 12/19/2013 2:53:02 PM ScbsPar.KOR
      7480 12/19/2013 2:53:02 PM ScbsPar.pol
      8441 12/19/2013 2:53:02 PM ScbsPar.por
      8119 12/19/2013 2:53:02 PM ScbsPar.spn
      7758 12/19/2013 2:53:02 PM ScbsPar.VIT
   3339840 6/11/2014 6:45:52 PM Scorbase.exe
   2711174 3/3/2014 5:14:30 PM ScorbaseUserManual.pdf
   1294816 6/11/2025 5:39:16 PM sqlite3.dll
    532576 6/11/2014 6:39:12 PM USBC.dll
       292 11/12/2026 2:52:47 PM USBC.INI
       132 11/12/2026 2:57:05 PM USBC.LOG
    255552 6/11/2014 6:45:56 PM USBTEST.exe
    495987 9/13/2009 11:11:20 AM VBSCRIP5.CHM
     90192 6/11/2025 5:39:14 PM vcruntime140.dll
     49152 9/13/2009 11:10:58 AM _UnInstall.dll
```
**Folders inside Par\ (and one level down):**

```
ASRS2_36u
   $Default
ASRS36u
   $Default
er2u
   $Default
er4u
   $2kg
   $3kg
   $CURRENT
   $Default
   $MaxSpeed
```
**Search for SystemType, Fine, ImpactCond, MaxDistance, HomingSeq in the er4u files plus top-level .INI files** (the ASRS/er2u robot types are other robots and were left out of this search):

```
Scbs.ini:11: ;SystemType=( 21 - ER2u, 41 - ER4u, 55 - ER5plus, 70 - ER7, 91 - ER9u,  140 - ER14, 36 - ASRS36u )
Scbs.ini:12: SystemType=41
Par\er4u\$2kg\CONV24.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\CONV24.ini:99: ImpactCondEnc   = 0
Par\er4u\$2kg\CONV24.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\CONV24.ini:102: ImpactCondTicks = 0
Par\er4u\$2kg\CONV24.ini:106: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\CONV24.ini:107: MaxDistance  0
Par\er4u\$2kg\ER4Ax1.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\ER4Ax1.ini:94: ImpactCondEnc   = 2
Par\er4u\$2kg\ER4Ax1.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\ER4Ax1.ini:97: ImpactCondTicks = 5
Par\er4u\$2kg\ER4Ax1.ini:102: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\ER4Ax1.ini:103: MaxDistance  = 99999
Par\er4u\$2kg\ER4Ax2.ini:99: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\ER4Ax2.ini:100: ImpactCondEnc   = 2
Par\er4u\$2kg\ER4Ax2.ini:102: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\ER4Ax2.ini:103: ImpactCondTicks = 10
Par\er4u\$2kg\ER4Ax2.ini:105: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\ER4Ax2.ini:111: MaxDistance  = 30000
Par\er4u\$2kg\ER4Ax3.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\ER4Ax3.ini:99: ImpactCondEnc   = 2
Par\er4u\$2kg\ER4Ax3.ini:102: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\ER4Ax3.ini:103: ImpactCondTicks = 10
Par\er4u\$2kg\ER4Ax3.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\ER4Ax3.ini:109: MaxDistance  = 10000
Par\er4u\$2kg\ER4Ax4.ini:94: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\ER4Ax4.ini:95: ImpactCondEnc   = 2
Par\er4u\$2kg\ER4Ax4.ini:97: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\ER4Ax4.ini:98: ImpactCondTicks = 2
Par\er4u\$2kg\ER4Ax4.ini:103: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\ER4Ax4.ini:104: MaxDistance  = 10000
Par\er4u\$2kg\ER4Ax5.ini:100: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\ER4Ax5.ini:101: ImpactCondEnc   = 5
Par\er4u\$2kg\ER4Ax5.ini:103: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\ER4Ax5.ini:104: ImpactCondTicks = 10
Par\er4u\$2kg\ER4Ax5.ini:109: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\ER4Ax5.ini:110: MaxDistance  = 10000
Par\er4u\$2kg\ER4Ax6.ini:86: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\ER4Ax6.ini:87: ImpactCondEnc   = 2
Par\er4u\$2kg\ER4Ax6.ini:89: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\ER4Ax6.ini:90: ;  ImpactCondTicks = 10
Par\er4u\$2kg\ER4Ax6.ini:91: ImpactCondTicks = 2
Par\er4u\$2kg\ER4Ax6.ini:96: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\ER4Ax6.ini:97: MaxDistance  = 10000
Par\er4u\$2kg\LSB100B.INI:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\LSB100B.INI:104: ImpactCondEnc   = 2
Par\er4u\$2kg\LSB100B.INI:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\LSB100B.INI:107: ImpactCondTicks = 5
Par\er4u\$2kg\LSB100B.INI:112: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\LSB100B.INI:113: MaxDistance  = 50000
Par\er4u\$2kg\LSB180B.INI:97: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\LSB180B.INI:98: ImpactCondEnc   = 2
Par\er4u\$2kg\LSB180B.INI:100: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\LSB180B.INI:101: ImpactCondTicks = 5
Par\er4u\$2kg\LSB180B.INI:105: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\LSB180B.INI:106: MaxDistance  = 100000
Par\er4u\$2kg\LT03.ini:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\LT03.ini:104: ImpactCondEnc   = 1
Par\er4u\$2kg\LT03.ini:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\LT03.ini:107: ImpactCondTicks = 3
Par\er4u\$2kg\LT03.ini:111: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\LT03.ini:112: MaxDistance  = 0
Par\er4u\$2kg\MK24_127.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\MK24_127.ini:94: ImpactCondEnc   = 1
Par\er4u\$2kg\MK24_127.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\MK24_127.ini:97: ImpactCondTicks = 0
Par\er4u\$2kg\MK24_127.ini:101: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\MK24_127.ini:102: MaxDistance  0
Par\er4u\$2kg\noc.ini:81: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\noc.ini:82: ImpactCond   = 0
Par\er4u\$2kg\noc.ini:86: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\noc.ini:87: MaxDistance  = 0
Par\er4u\$2kg\Periph.ini:7: SystemType = 41
Par\er4u\$2kg\ROB_4u.INI:61: [HomingSeq_Original]
Par\er4u\$2kg\ROB_4u.INI:71: [HomingSeq]
Par\er4u\$2kg\RT24.ini:105: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\RT24.ini:106: ImpactCondEnc   = 1
Par\er4u\$2kg\RT24.ini:108: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\RT24.ini:109: ImpactCondTicks = 0
Par\er4u\$2kg\RT24.ini:113: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\RT24.ini:114: MaxDistance  0
Par\er4u\$2kg\XYT03X.ini:101: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\XYT03X.ini:102: ImpactCondEnc   = 1
Par\er4u\$2kg\XYT03X.ini:104: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\XYT03X.ini:105: ImpactCondTicks = 3
Par\er4u\$2kg\XYT03X.ini:109: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\XYT03X.ini:110: MaxDistance  = 0
Par\er4u\$2kg\XYT03Y.ini:100: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$2kg\XYT03Y.ini:101: ImpactCondEnc   = 1
Par\er4u\$2kg\XYT03Y.ini:103: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$2kg\XYT03Y.ini:104: ImpactCondTicks = 3
Par\er4u\$2kg\XYT03Y.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$2kg\XYT03Y.ini:109: MaxDistance  = 0
Par\er4u\$3kg\CONV24.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\CONV24.ini:99: ImpactCondEnc   = 0
Par\er4u\$3kg\CONV24.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\CONV24.ini:102: ImpactCondTicks = 0
Par\er4u\$3kg\CONV24.ini:106: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\CONV24.ini:107: MaxDistance  0
Par\er4u\$3kg\ER4Ax1.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\ER4Ax1.ini:94: ImpactCondEnc   = 2
Par\er4u\$3kg\ER4Ax1.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\ER4Ax1.ini:97: ImpactCondTicks = 5
Par\er4u\$3kg\ER4Ax1.ini:102: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\ER4Ax1.ini:103: MaxDistance  = 99999
Par\er4u\$3kg\ER4Ax2.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\ER4Ax2.ini:99: ImpactCondEnc   = 2
Par\er4u\$3kg\ER4Ax2.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\ER4Ax2.ini:102: ImpactCondTicks = 10
Par\er4u\$3kg\ER4Ax2.ini:107: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\ER4Ax2.ini:108: MaxDistance  = 30000
Par\er4u\$3kg\ER4Ax3.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\ER4Ax3.ini:99: ImpactCondEnc   = 2
Par\er4u\$3kg\ER4Ax3.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\ER4Ax3.ini:102: ImpactCondTicks = 10
Par\er4u\$3kg\ER4Ax3.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\ER4Ax3.ini:109: MaxDistance  = 10000
Par\er4u\$3kg\ER4Ax4.ini:91: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\ER4Ax4.ini:92: ImpactCondEnc   = 2
Par\er4u\$3kg\ER4Ax4.ini:94: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\ER4Ax4.ini:95: ImpactCondTicks = 2
Par\er4u\$3kg\ER4Ax4.ini:101: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\ER4Ax4.ini:102: MaxDistance  = 10000
Par\er4u\$3kg\ER4Ax5.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\ER4Ax5.ini:99: ImpactCondEnc   = 5
Par\er4u\$3kg\ER4Ax5.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\ER4Ax5.ini:102: ImpactCondTicks = 10
Par\er4u\$3kg\ER4Ax5.ini:107: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\ER4Ax5.ini:108: MaxDistance  = 10000
Par\er4u\$3kg\ER4Ax6.ini:87: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\ER4Ax6.ini:88: ImpactCondEnc   = 2
Par\er4u\$3kg\ER4Ax6.ini:90: ; ImpactCondTicks = 10
Par\er4u\$3kg\ER4Ax6.ini:92: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\ER4Ax6.ini:93: ImpactCondTicks = 2
Par\er4u\$3kg\ER4Ax6.ini:98: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\ER4Ax6.ini:99: MaxDistance  = 10000
Par\er4u\$3kg\LSB100B.INI:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\LSB100B.INI:104: ImpactCondEnc   = 2
Par\er4u\$3kg\LSB100B.INI:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\LSB100B.INI:107: ImpactCondTicks = 5
Par\er4u\$3kg\LSB100B.INI:112: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\LSB100B.INI:113: MaxDistance  = 50000
Par\er4u\$3kg\LSB180B.INI:97: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\LSB180B.INI:98: ImpactCondEnc   = 2
Par\er4u\$3kg\LSB180B.INI:100: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\LSB180B.INI:101: ImpactCondTicks = 5
Par\er4u\$3kg\LSB180B.INI:105: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\LSB180B.INI:106: MaxDistance  = 100000
Par\er4u\$3kg\LT03.ini:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\LT03.ini:104: ImpactCondEnc   = 1
Par\er4u\$3kg\LT03.ini:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\LT03.ini:107: ImpactCondTicks = 3
Par\er4u\$3kg\LT03.ini:111: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\LT03.ini:112: MaxDistance  = 0
Par\er4u\$3kg\MK24_127.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\MK24_127.ini:94: ImpactCondEnc   = 1
Par\er4u\$3kg\MK24_127.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\MK24_127.ini:97: ImpactCondTicks = 0
Par\er4u\$3kg\MK24_127.ini:101: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\MK24_127.ini:102: MaxDistance  0
Par\er4u\$3kg\noc.ini:81: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\noc.ini:82: ImpactCond   = 0
Par\er4u\$3kg\noc.ini:86: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\noc.ini:87: MaxDistance  = 0
Par\er4u\$3kg\Periph.ini:7: SystemType = 41
Par\er4u\$3kg\ROB_4u.INI:61: [HomingSeq_Original]
Par\er4u\$3kg\ROB_4u.INI:71: [HomingSeq]
Par\er4u\$3kg\RT24.ini:105: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\RT24.ini:106: ImpactCondEnc   = 1
Par\er4u\$3kg\RT24.ini:108: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\RT24.ini:109: ImpactCondTicks = 0
Par\er4u\$3kg\RT24.ini:113: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\RT24.ini:114: MaxDistance  0
Par\er4u\$3kg\XYT03X.ini:101: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\XYT03X.ini:102: ImpactCondEnc   = 1
Par\er4u\$3kg\XYT03X.ini:104: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\XYT03X.ini:105: ImpactCondTicks = 3
Par\er4u\$3kg\XYT03X.ini:109: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\XYT03X.ini:110: MaxDistance  = 0
Par\er4u\$3kg\XYT03Y.ini:100: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$3kg\XYT03Y.ini:101: ImpactCondEnc   = 1
Par\er4u\$3kg\XYT03Y.ini:103: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$3kg\XYT03Y.ini:104: ImpactCondTicks = 3
Par\er4u\$3kg\XYT03Y.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$3kg\XYT03Y.ini:109: MaxDistance  = 0
Par\er4u\$CURRENT\CONV24.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\CONV24.ini:99: ImpactCondEnc   = 0
Par\er4u\$CURRENT\CONV24.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\CONV24.ini:102: ImpactCondTicks = 0
Par\er4u\$CURRENT\CONV24.ini:106: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\CONV24.ini:107: MaxDistance  0
Par\er4u\$CURRENT\ER4Ax1.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\ER4Ax1.ini:94: ImpactCondEnc   = 2
Par\er4u\$CURRENT\ER4Ax1.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\ER4Ax1.ini:97: ImpactCondTicks = 5
Par\er4u\$CURRENT\ER4Ax1.ini:102: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\ER4Ax1.ini:103: MaxDistance  = 99999
Par\er4u\$CURRENT\ER4Ax2.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\ER4Ax2.ini:99: ImpactCondEnc   = 2
Par\er4u\$CURRENT\ER4Ax2.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\ER4Ax2.ini:102: ImpactCondTicks = 10
Par\er4u\$CURRENT\ER4Ax2.ini:107: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\ER4Ax2.ini:108: MaxDistance  = 30000
Par\er4u\$CURRENT\ER4Ax3.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\ER4Ax3.ini:99: ImpactCondEnc   = 2
Par\er4u\$CURRENT\ER4Ax3.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\ER4Ax3.ini:102: ImpactCondTicks = 10
Par\er4u\$CURRENT\ER4Ax3.ini:107: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\ER4Ax3.ini:108: MaxDistance  = 10000
Par\er4u\$CURRENT\ER4Ax4.ini:91: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\ER4Ax4.ini:92: ImpactCondEnc   = 2
Par\er4u\$CURRENT\ER4Ax4.ini:94: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\ER4Ax4.ini:95: ImpactCondTicks = 2
Par\er4u\$CURRENT\ER4Ax4.ini:100: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\ER4Ax4.ini:101: MaxDistance  = 10000
Par\er4u\$CURRENT\ER4Ax5.ini:97: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\ER4Ax5.ini:98: ImpactCondEnc   = 5
Par\er4u\$CURRENT\ER4Ax5.ini:100: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\ER4Ax5.ini:101: ImpactCondTicks = 10
Par\er4u\$CURRENT\ER4Ax5.ini:106: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\ER4Ax5.ini:107: MaxDistance  = 10000
Par\er4u\$CURRENT\ER4Ax6.ini:85: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\ER4Ax6.ini:86: ImpactCondEnc   = 2
Par\er4u\$CURRENT\ER4Ax6.ini:88: ;  ImpactCondTicks = 10
Par\er4u\$CURRENT\ER4Ax6.ini:90: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\ER4Ax6.ini:91: ImpactCondTicks = 2
Par\er4u\$CURRENT\ER4Ax6.ini:96: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\ER4Ax6.ini:97: MaxDistance  = 10000
Par\er4u\$CURRENT\LSB100B.INI:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\LSB100B.INI:104: ImpactCondEnc   = 2
Par\er4u\$CURRENT\LSB100B.INI:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\LSB100B.INI:107: ImpactCondTicks = 5
Par\er4u\$CURRENT\LSB100B.INI:112: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\LSB100B.INI:113: MaxDistance  = 50000
Par\er4u\$CURRENT\LSB180B.INI:97: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\LSB180B.INI:98: ImpactCondEnc   = 2
Par\er4u\$CURRENT\LSB180B.INI:100: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\LSB180B.INI:101: ImpactCondTicks = 5
Par\er4u\$CURRENT\LSB180B.INI:105: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\LSB180B.INI:106: MaxDistance  = 100000
Par\er4u\$CURRENT\LT03.ini:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\LT03.ini:104: ImpactCondEnc   = 1
Par\er4u\$CURRENT\LT03.ini:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\LT03.ini:107: ImpactCondTicks = 3
Par\er4u\$CURRENT\LT03.ini:111: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\LT03.ini:112: MaxDistance  = 0
Par\er4u\$CURRENT\MK24_127.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\MK24_127.ini:94: ImpactCondEnc   = 1
Par\er4u\$CURRENT\MK24_127.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\MK24_127.ini:97: ImpactCondTicks = 0
Par\er4u\$CURRENT\MK24_127.ini:101: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\MK24_127.ini:102: MaxDistance  0
Par\er4u\$CURRENT\noc.ini:81: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\noc.ini:82: ImpactCond   = 0
Par\er4u\$CURRENT\noc.ini:86: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\noc.ini:87: MaxDistance  = 0
Par\er4u\$CURRENT\Periph.ini:7: SystemType = 41
Par\er4u\$CURRENT\ROB_4u.INI:61: [HomingSeq_Original]
Par\er4u\$CURRENT\ROB_4u.INI:71: [HomingSeq]
Par\er4u\$CURRENT\RT24.ini:105: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\RT24.ini:106: ImpactCondEnc   = 1
Par\er4u\$CURRENT\RT24.ini:108: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\RT24.ini:109: ImpactCondTicks = 0
Par\er4u\$CURRENT\RT24.ini:113: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\RT24.ini:114: MaxDistance  0
Par\er4u\$CURRENT\XYT03X.ini:101: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\XYT03X.ini:102: ImpactCondEnc   = 1
Par\er4u\$CURRENT\XYT03X.ini:104: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\XYT03X.ini:105: ImpactCondTicks = 3
Par\er4u\$CURRENT\XYT03X.ini:109: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\XYT03X.ini:110: MaxDistance  = 0
Par\er4u\$CURRENT\XYT03Y.ini:100: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$CURRENT\XYT03Y.ini:101: ImpactCondEnc   = 1
Par\er4u\$CURRENT\XYT03Y.ini:103: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$CURRENT\XYT03Y.ini:104: ImpactCondTicks = 3
Par\er4u\$CURRENT\XYT03Y.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$CURRENT\XYT03Y.ini:109: MaxDistance  = 0
Par\er4u\$Default\CONV24.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\CONV24.ini:99: ImpactCondEnc   = 0
Par\er4u\$Default\CONV24.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\CONV24.ini:102: ImpactCondTicks = 0
Par\er4u\$Default\CONV24.ini:106: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\CONV24.ini:107: MaxDistance  0
Par\er4u\$Default\ER4Ax1.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\ER4Ax1.ini:94: ImpactCondEnc   = 2
Par\er4u\$Default\ER4Ax1.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\ER4Ax1.ini:97: ImpactCondTicks = 5
Par\er4u\$Default\ER4Ax1.ini:102: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\ER4Ax1.ini:103: MaxDistance  = 99999
Par\er4u\$Default\ER4Ax2.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\ER4Ax2.ini:99: ImpactCondEnc   = 2
Par\er4u\$Default\ER4Ax2.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\ER4Ax2.ini:102: ImpactCondTicks = 10
Par\er4u\$Default\ER4Ax2.ini:107: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\ER4Ax2.ini:108: MaxDistance  = 30000
Par\er4u\$Default\ER4Ax3.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\ER4Ax3.ini:99: ImpactCondEnc   = 2
Par\er4u\$Default\ER4Ax3.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\ER4Ax3.ini:102: ImpactCondTicks = 10
Par\er4u\$Default\ER4Ax3.ini:107: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\ER4Ax3.ini:108: MaxDistance  = 10000
Par\er4u\$Default\ER4Ax4.ini:91: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\ER4Ax4.ini:92: ImpactCondEnc   = 2
Par\er4u\$Default\ER4Ax4.ini:94: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\ER4Ax4.ini:95: ImpactCondTicks = 2
Par\er4u\$Default\ER4Ax4.ini:100: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\ER4Ax4.ini:101: MaxDistance  = 10000
Par\er4u\$Default\ER4Ax5.ini:97: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\ER4Ax5.ini:98: ImpactCondEnc   = 5
Par\er4u\$Default\ER4Ax5.ini:100: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\ER4Ax5.ini:101: ImpactCondTicks = 10
Par\er4u\$Default\ER4Ax5.ini:106: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\ER4Ax5.ini:107: MaxDistance  = 10000
Par\er4u\$Default\ER4Ax6.ini:85: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\ER4Ax6.ini:86: ImpactCondEnc   = 2
Par\er4u\$Default\ER4Ax6.ini:88: ;  ImpactCondTicks = 10
Par\er4u\$Default\ER4Ax6.ini:90: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\ER4Ax6.ini:91: ImpactCondTicks = 2
Par\er4u\$Default\ER4Ax6.ini:96: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\ER4Ax6.ini:97: MaxDistance  = 10000
Par\er4u\$Default\LSB100B.INI:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\LSB100B.INI:104: ImpactCondEnc   = 2
Par\er4u\$Default\LSB100B.INI:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\LSB100B.INI:107: ImpactCondTicks = 5
Par\er4u\$Default\LSB100B.INI:112: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\LSB100B.INI:113: MaxDistance  = 50000
Par\er4u\$Default\LSB180B.INI:97: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\LSB180B.INI:98: ImpactCondEnc   = 2
Par\er4u\$Default\LSB180B.INI:100: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\LSB180B.INI:101: ImpactCondTicks = 5
Par\er4u\$Default\LSB180B.INI:105: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\LSB180B.INI:106: MaxDistance  = 100000
Par\er4u\$Default\LT03.ini:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\LT03.ini:104: ImpactCondEnc   = 1
Par\er4u\$Default\LT03.ini:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\LT03.ini:107: ImpactCondTicks = 3
Par\er4u\$Default\LT03.ini:111: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\LT03.ini:112: MaxDistance  = 0
Par\er4u\$Default\MK24_127.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\MK24_127.ini:94: ImpactCondEnc   = 1
Par\er4u\$Default\MK24_127.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\MK24_127.ini:97: ImpactCondTicks = 0
Par\er4u\$Default\MK24_127.ini:101: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\MK24_127.ini:102: MaxDistance  0
Par\er4u\$Default\noc.ini:81: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\noc.ini:82: ImpactCond   = 0
Par\er4u\$Default\noc.ini:86: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\noc.ini:87: MaxDistance  = 0
Par\er4u\$Default\Periph.ini:7: SystemType = 41
Par\er4u\$Default\ROB_4u.INI:61: [HomingSeq_Original]
Par\er4u\$Default\ROB_4u.INI:71: [HomingSeq]
Par\er4u\$Default\RT24.ini:105: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\RT24.ini:106: ImpactCondEnc   = 1
Par\er4u\$Default\RT24.ini:108: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\RT24.ini:109: ImpactCondTicks = 0
Par\er4u\$Default\RT24.ini:113: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\RT24.ini:114: MaxDistance  0
Par\er4u\$Default\XYT03X.ini:101: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\XYT03X.ini:102: ImpactCondEnc   = 1
Par\er4u\$Default\XYT03X.ini:104: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\XYT03X.ini:105: ImpactCondTicks = 3
Par\er4u\$Default\XYT03X.ini:109: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\XYT03X.ini:110: MaxDistance  = 0
Par\er4u\$Default\XYT03Y.ini:100: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$Default\XYT03Y.ini:101: ImpactCondEnc   = 1
Par\er4u\$Default\XYT03Y.ini:103: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$Default\XYT03Y.ini:104: ImpactCondTicks = 3
Par\er4u\$Default\XYT03Y.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$Default\XYT03Y.ini:109: MaxDistance  = 0
Par\er4u\$MaxSpeed\CONV24.ini:98: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\CONV24.ini:99: ImpactCondEnc   = 0
Par\er4u\$MaxSpeed\CONV24.ini:101: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\CONV24.ini:102: ImpactCondTicks = 0
Par\er4u\$MaxSpeed\CONV24.ini:106: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\CONV24.ini:107: MaxDistance  0
Par\er4u\$MaxSpeed\ER4Ax1.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\ER4Ax1.ini:94: ImpactCondEnc   = 2
Par\er4u\$MaxSpeed\ER4Ax1.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\ER4Ax1.ini:97: ImpactCondTicks = 5
Par\er4u\$MaxSpeed\ER4Ax1.ini:102: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\ER4Ax1.ini:103: MaxDistance  = 99999
Par\er4u\$MaxSpeed\ER4Ax2.ini:102: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\ER4Ax2.ini:103: ImpactCondEnc   = 2
Par\er4u\$MaxSpeed\ER4Ax2.ini:105: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\ER4Ax2.ini:106: ImpactCondTicks = 10
Par\er4u\$MaxSpeed\ER4Ax2.ini:111: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\ER4Ax2.ini:112: MaxDistance  = 30000
Par\er4u\$MaxSpeed\ER4Ax3.ini:99: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\ER4Ax3.ini:100: ImpactCondEnc   = 2
Par\er4u\$MaxSpeed\ER4Ax3.ini:102: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\ER4Ax3.ini:103: ImpactCondTicks = 10
Par\er4u\$MaxSpeed\ER4Ax3.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\ER4Ax3.ini:109: MaxDistance  = 10000
Par\er4u\$MaxSpeed\ER4Ax4.ini:92: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\ER4Ax4.ini:93: ImpactCondEnc   = 2
Par\er4u\$MaxSpeed\ER4Ax4.ini:95: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\ER4Ax4.ini:96: ImpactCondTicks = 2
Par\er4u\$MaxSpeed\ER4Ax4.ini:101: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\ER4Ax4.ini:102: MaxDistance  = 10000
Par\er4u\$MaxSpeed\ER4Ax5.ini:96: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\ER4Ax5.ini:97: ImpactCondEnc   = 5
Par\er4u\$MaxSpeed\ER4Ax5.ini:99: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\ER4Ax5.ini:100: ImpactCondTicks = 10
Par\er4u\$MaxSpeed\ER4Ax5.ini:105: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\ER4Ax5.ini:106: MaxDistance  = 10000
Par\er4u\$MaxSpeed\ER4Ax6.ini:85: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\ER4Ax6.ini:86: ImpactCondEnc   = 2
Par\er4u\$MaxSpeed\ER4Ax6.ini:88: ;  ImpactCondTicks = 10
Par\er4u\$MaxSpeed\ER4Ax6.ini:90: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\ER4Ax6.ini:91: ImpactCondTicks = 2
Par\er4u\$MaxSpeed\ER4Ax6.ini:96: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\ER4Ax6.ini:97: MaxDistance  = 10000
Par\er4u\$MaxSpeed\LSB100B.INI:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\LSB100B.INI:104: ImpactCondEnc   = 2
Par\er4u\$MaxSpeed\LSB100B.INI:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\LSB100B.INI:107: ImpactCondTicks = 5
Par\er4u\$MaxSpeed\LSB100B.INI:112: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\LSB100B.INI:113: MaxDistance  = 50000
Par\er4u\$MaxSpeed\LSB180B.INI:97: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\LSB180B.INI:98: ImpactCondEnc   = 2
Par\er4u\$MaxSpeed\LSB180B.INI:100: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\LSB180B.INI:101: ImpactCondTicks = 5
Par\er4u\$MaxSpeed\LSB180B.INI:105: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\LSB180B.INI:106: MaxDistance  = 100000
Par\er4u\$MaxSpeed\LT03.ini:103: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\LT03.ini:104: ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\LT03.ini:106: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\LT03.ini:107: ImpactCondTicks = 3
Par\er4u\$MaxSpeed\LT03.ini:111: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\LT03.ini:112: MaxDistance  = 0
Par\er4u\$MaxSpeed\MK24_127.ini:93: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\MK24_127.ini:94: ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\MK24_127.ini:96: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\MK24_127.ini:97: ImpactCondTicks = 0
Par\er4u\$MaxSpeed\MK24_127.ini:101: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\MK24_127.ini:102: MaxDistance  0
Par\er4u\$MaxSpeed\noc.ini:81: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\noc.ini:82: ImpactCond   = 0
Par\er4u\$MaxSpeed\noc.ini:86: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\noc.ini:87: MaxDistance  = 0
Par\er4u\$MaxSpeed\Periph.ini:7: SystemType = 41
Par\er4u\$MaxSpeed\ROB_4u.INI:61: [HomingSeq_Original]
Par\er4u\$MaxSpeed\ROB_4u.INI:71: [HomingSeq]
Par\er4u\$MaxSpeed\RT24.ini:105: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\RT24.ini:106: ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\RT24.ini:108: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\RT24.ini:109: ImpactCondTicks = 0
Par\er4u\$MaxSpeed\RT24.ini:113: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\RT24.ini:114: MaxDistance  0
Par\er4u\$MaxSpeed\XYT03X.ini:101: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\XYT03X.ini:102: ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\XYT03X.ini:104: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\XYT03X.ini:105: ImpactCondTicks = 3
Par\er4u\$MaxSpeed\XYT03X.ini:109: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\XYT03X.ini:110: MaxDistance  = 0
Par\er4u\$MaxSpeed\XYT03Y.ini:100: DISPLAY_ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\XYT03Y.ini:101: ImpactCondEnc   = 1
Par\er4u\$MaxSpeed\XYT03Y.ini:103: DISPLAY_ImpactCondTicks   = 1
Par\er4u\$MaxSpeed\XYT03Y.ini:104: ImpactCondTicks = 3
Par\er4u\$MaxSpeed\XYT03Y.ini:108: DISPLAY_MaxDistance   = 1
Par\er4u\$MaxSpeed\XYT03Y.ini:109: MaxDistance  = 0
```
**Full text: ER4CONF.INI, USBC.INI, Scbs.ini, other top-level .ini:**

### ER4CONF.INI

```
// File:  ER4CONF.INI   Ver 1.20                 Date: 23-JAN-2006

[General]
Version      =   1.0
ParFolder   =   PAR
DefaultParFolder  =  ER4u\$Default
CurrentParFolder  =ER4u\$Default
RobFile      =   rob_4u.ini
PCPeriod    =  16
USBCPeriod  =1.5
Buffers     =     45
HomingBuffers = 20
TPBuffers =    6
ManualBuffers = 4    
Simulation =    Yes

[AxisConfig]
NoOfAxis = 8
NoDoF     = 5 
Gripper    = 5
First_B    = 6
First_C    = 8
AxFile_1 = ER4Ax1.ini
AxFile_2 = ER4Ax2.ini   
AxFile_3 = ER4Ax3.ini   
AxFile_4 = ER4Ax4.ini   
AxFile_5 = ER4Ax5.ini   
AxFile_6 = ER4Ax6.ini   
AxFile_7 =NOC.INI
AxFile_8 =NOC.INI
//AxFile_8 = NOC.INI,  MK24_127.INI,   RT24.INI,  CONV24.INI LSB100B.INI LSB100S.INI, XYT03X.ini

[DefaultAxisConfig]
AxFile_1 = ER4Ax1.ini   
AxFile_2 = ER4Ax2.ini   
AxFile_3 = ER4Ax3.ini   
AxFile_4 = ER4Ax4.ini   
AxFile_5 = ER4Ax5.ini   
AxFile_6 = ER4Ax6.ini   
AxFile_7 = NOC.ini   
AxFile_8 = NOC.ini 

[PositBase]
Size_A = 1000
Size_B = 1000
Size_C = 10

[IO_Param]
AdditIOBox  = No
NoOfDigInp  = 8
NoOfDigOut = 8
NoOfAnInp   = 4
NoOfAnOut  = 2
```
### USBC.INI

```
// File: USBC.INI                  Date: 03-MAR-2003

[General]
ConfigFile  =ER4CONF.INI
Monitoring  = 100
DriverLink  = \\.\ERUSBDevice0
//  DriverLink  = \\.\INTDevice0

[Log]
File            = USBC.LOG
Level          = 1
Counter      = YES
TimeStamp = YES
Show         = YES
```
### Scbs.ini

```
; File: SCBS.INI                          Date: 03-JAN-2008

[GENERAL]

Program=Scorbase

CtrlType=USBC

Edition =

;SystemType=( 21 - ER2u, 41 - ER4u, 55 - ER5plus, 70 - ER7, 91 - ER9u,  140 - ER14, 36 - ASRS36u )
SystemType=41
REnable=1

;1 - ONLINE, 2 - SIMULATION, 3 - OFFLINE
InitMode=1

;TimeInit=10...3600sec.
TimeInit=15

;StartUpProject=YES/NO
StartUpProject=NO
LastProject=C:\Intelitek\SCORBASE\Projects\ER4u\ScriptDemo.WS
ProjectDirectory=..\PROJECTS

MsgLines=1000

;10 lines per sec.
HistoryFileLines=6000

NumExecInst=1
ViewFlex=0
AdvComm=0
ParamAccess=0
SimulER9 = 0

[WRITE_COMMAND]
ScaleOfSources = 5
WriteAlongCartCoor = X
CharBlank = 10
WordBlank = 25

[Scorbase_Command_Options]
;Turn_on_output = Immediate, Buffered, Buffered_on_write.
;Turn_off_output= Immediate, Buffered, Buffered_on_write.
;Meaning is: 
;Turn_on_output= Immediate; IO command bypass the command buffer and executed immediately 
;Turn_on_output= Buffered; IO command entered the  command buffer before  execution.
;Turn_on_output= Buffered_on_write: Immediate by default, buffered when “Write” command is ;executed. 

Turn_on_output = Buffered_on_write
Turn_off_output= Buffered_on_write

[Scripting]
; Language = VBScript / JScript
Language = VBScript

; Timeout to discontinue script code.  -1 - none timeout, otherwise time in millisecond
Timeout = 30000

HelpFile = Vbscrip5.chm

; Editor =C:\Program Files\Microsoft Office\OFFICE11\winword.exe
Editor = Notepad.exe
```
### Er2conf.ini

```
//    Ver 1.19                                                  Date: 13-NOV-2001

[General]
Version      =   1.0
ParFolder   =   PAR
DefaultParFolder  =  ER2u\$Default
CurrentParFolder  =ER2u\$Default
RobFile      =   rob_2u.ini
PCPeriod    =  16
USBCPeriod  =1.5
Buffers     =     45
TPBuffers =    6
ManualBuffers = 4    
Simulation =    Yes

[AxisConfig]
NoOfAxis = 8
NoDoF     = 5 
Gripper    = 5
First_B    = 6
First_C    = 8
AxFile_1 = ER2Ax1.ini   
AxFile_2 = ER2Ax2.ini   
AxFile_3 = ER2Ax3.ini   
AxFile_4 = ER2Ax4.ini   
AxFile_5 = ER2Ax5.ini   
AxFile_6 = ER2Ax6.ini   
AxFile_7 =NOC.INI
AxFile_8 =NOC.INI
//AxFile_8 = NOC.INI,  MK24_127.INI,   RT24.INI,  CONV24.INI LSB100B.INI LSB100S.INI, XYT03X.ini

[DefaultAxisConfig]
AxFile_1 = ER2Ax1.ini   
AxFile_2 = ER2Ax2.ini   
AxFile_3 = ER2Ax3.ini   
AxFile_4 = ER2Ax4.ini   
AxFile_5 = ER2Ax5.ini   
AxFile_6 = ER2Ax6.ini   
AxFile_7 = NOC.ini   
AxFile_8 = NOC.ini 

[PositBase]
Size_A = 1000
Size_B = 1000
Size_C = 10

[IO_Param]
AdditIOBox  = No
NoOfDigInp  = 8
NoOfDigOut = 8
NoOfAnInp   = 4
NoOfAnOut  = 2
```
### ASRS36CONF.INI

```
// File:  ASRS36CONF.INI       Ver 1.1                  Date: 21-jul-2003

[General]
Version      =   1.0
ParFolder   =   PAR
DefaultParFolder  =  ASRS36u\$Default
CurrentParFolder  =ASRS36u\$Default
RobFile      =   ROB_ASRS36u.INI
PCPeriod    =  16
USBCPeriod  = 1.5
Buffers     =     45
TPBuffers =       6
ManualBuffers = 4    
Simulation =    Yes

[AxisConfig]
; NoOfAxis = 8
; NoDoF     = 5 
; Gripper    = 5
; First_B    = 6
; First_C    = 8

NoOfAxis = 8
NoDoF     = 4 
Gripper    = 0
First_B    = 6
First_C    = 8
AxFile_1 = ASRS36Ax1.ini
AxFile_2 = ASRS36Ax2.ini   
AxFile_3 = ASRS36Ax3.ini   
AxFile_4 = ASRS36Ax4.ini   
AxFile_5 = NOC.INI
AxFile_6 = NOC.INI
AxFile_7 =NOC.INI
AxFile_8 =NOC.INI
//AxFile_8 = NOC.INI,  MK24_127.INI,   RT24.INI,  CONV24.INI LSB100B.INI LSB100S.INI, XYT03X.ini

[DefaultAxisConfig]
AxFile_1 = ASRS36Ax1.ini
AxFile_2 = ASRS36Ax2.ini   
AxFile_3 = ASRS36Ax3.ini   
AxFile_4 = ASRS36Ax4.ini   
AxFile_5 = NOC.INI
AxFile_6 = NOC.INI
AxFile_7 = NOC.INI
AxFile_8 = NOC.INI

[PositBase]
Size_A = 1000
Size_B = 1000
Size_C = 10

[IO_Param]
AdditIOBox  = No
NoOfDigInp  = 8
NoOfDigOut = 8
NoOfAnInp   = 4
NoOfAnOut  = 2
```
### ASRS2_36CONF.INI

```
// File:  ASRS2_36CONF.INI       Ver 1.1                  Date: 04-FEB-2004

[General]
Version      =   1.0
ParFolder   =   PAR
DefaultParFolder  =  ASRS2_36u\$Default
CurrentParFolder  =ASRS2_36u\$Default
RobFile      =   ROB_ASRS2_36u.INI
PCPeriod    =  16
USBCPeriod  = 1.5
Buffers     =     45
TPBuffers =       6
ManualBuffers = 4    
Simulation =    Yes

[AxisConfig]
; NoOfAxis = 8
; NoDoF     = 5 
; Gripper    = 5
; First_B    = 6
; First_C    = 8

NoOfAxis = 8
NoDoF     = 4 
Gripper    = 0
First_B    = 6
First_C    = 8
AxFile_1 = ASRS2_36Ax1.ini
AxFile_2 = ASRS2_36Ax2.ini   
AxFile_3 = ASRS2_36Ax3.ini   
AxFile_4 = ASRS2_36Ax4.ini   
AxFile_5 = NOC.INI
AxFile_6 = NOC.INI
AxFile_7 =NOC.INI
AxFile_8 =NOC.INI
//AxFile_8 = NOC.INI,  MK24_127.INI,   RT24.INI,  CONV24.INI LSB100B.INI LSB100S.INI, XYT03X.ini

[DefaultAxisConfig]
AxFile_1 = ASRS2_36Ax1.ini
AxFile_2 = ASRS2_36Ax2.ini   
AxFile_3 = ASRS2_36Ax3.ini   
AxFile_4 = ASRS2_36Ax4.ini   
AxFile_5 = NOC.INI
AxFile_6 = NOC.INI
AxFile_7 = NOC.INI
AxFile_8 = NOC.INI

[PositBase]
Size_A = 1000
Size_B = 1000
Size_C = 10

[IO_Param]
AdditIOBox  = No
NoOfDigInp  = 8
NoOfDigOut = 8
NoOfAnInp   = 4
NoOfAnOut  = 2
```
### ilicnet.ini

```
[URL]
CGI-BIN=http://www.license.intelitek.com/cgi-bin/
COMPANY=http://www.intelitek.com/
CONTACT=http://www.intelitek.com/
MAINLIC=http://www.intelitek.com/
GETLIC=http://www.intelitek.com/
CHKLIC=http://www.intelitek.com/
REMLIC=http://www.intelitek.com/

[EMAIL]
INFO=info@intelitek.com
```
### LANGUAGE.INI

```
[GENERAL]
ApplicationLanguage=ENG
;-----------------------------------------------
[ENGLISH]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup="CellSetup"
Demos="3D Simulation Software Demos"
UnInstall="UnInstall"

;-----------------------------------------------
[SPANISH]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup="CellSetup"
Demos="Demos Software Simulacion 3D"
UnInstall="Desinstalar"

;-----------------------------------------------
[GERMAN]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup="Arbeitszellen Designer"
Demos=" Demos 3D Simulations-Software"
UnInstall="Deinstallieren"

;-----------------------------------------------
[HEBREW]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup="áðééú úà"
Demos="äãâîú úåëðä ñéîåìöééä úìú-îîãé"
UnInstall="RoboCell äñø "

;-----------------------------------------------
[PORTUGUESE]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup = "Configuração da célula"
Demos = "Demonstrações do software de simulação 3D"
UnInstall = "Desinstalar"

;-----------------------------------------------
[KOREAN]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup="¼¿ ¼³Á¤"
Demos="3Â÷¿ø ½Ã¹°·¹ÀÌ¼Ç ¼ÒÇÁÆ®¿þ¾î µ¥¸ð"
UnInstall="¼³Ä¡ Á¦°Å"

;-----------------------------------------------
[VIETNAMESE]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup="ThiÕt kÕ tr¹m"
Demos="M« pháng 3 chiÒu"
UnInstall="Huû cµi ®Æt"
;-----------------------------------------------
[POLISH]
RoboCell="RoboCell"
SCORBASE="SCORBASE"
CellSetup="CellSetup"
Demos="Programy demonstracyjne symulacji 3D"
UnInstall="Odinstaluj"
```
**Which Par\er4u folder is in use:** not determinable from files alone (see ER4CONF.INI / USBC.INI above). Below: ROB_4u.INI and ER4Ax*.ini for $CURRENT (the live set), then whether the others differ.

### Par\er4u\$CURRENT\ROB_4u.INI

```
// File: ROB_4PC.INI         Ver. 1.20                Date: 06-DEC-2001

[Servo]
DISPLAY_SECTION = 0
BiasAxis_1 = 0
BiasAxis_2 = 0
BiastAxis_3 = 0
BiasAxis_4 = 0
BiasAxis_5 = 0
BiasAxis_6 = 0
BiasAxis_7 = 0
BiastAxis_8 = -11

[Limits]
BaseAngle1 =       174.0
BaseAngle2 =       -132.0
ShoulderAngle1 =  31.0
ShoulderAngle2 =  -124.0
ElbowAngle1 =      160.0
ElbowAngle2 =      -115.0
PitchAngle1  =       115.0

PitchAngle2  =      -113.0

// PitchAngle2  =      -133.0

RollAngle1   =    570
RollAngle2   =    -570

RMin =             0.05
RMax =             0.940
ZMin =             -0.109
ZMax =             0.940
Singularity  =  5

[Geometry]
DISPLAY_BaseHeight = 1 
BaseHeight      =   0.349

DISPLAY_Joint1Offset   = 1
Joint1Offset    =   0.016

DISPLAY_ShoulderLength = 1
ShoulderLength  =   0.221

DISPLAY_Joint2Offset = 1
Joint2Offset    =   0

DISPLAY_ElbowLength  = 1
ElbowLength     =    0.221

DISPLAY_Joint3Offset  =  0
Joint3Offset    =    0

DISPLAY_GripperLength  = 1
GripperLength   =    0.145

DISPLAY_GripperOffset  =   0
GripperOffset   =    0

[HomingSeq_Original]	
DISPLAY_SECTION = 0
HomingAxis_1  =  2
HomingAxis_2  =  3
HomingAxis_3  =  5
HomingAxis_4  =  4
HomingAxis_5  =  1
HomingAxis_6  =  6
HomingAxis_7  =  0

[HomingSeq]	
HomingAxis_1  =  2
HomingAxis_2  =  3
HomingAxis_3  =  5
HomingAxis_4  =  4
HomingAxis_5  =  1
HomingAxis_6  =  6
HomingAxis_7  =  0

[Gripper]
;  RangeEnc = 5400  5100 4100
DISPLAY_SECTION = 1
RangeEnc = 5000
RangeMM = 70
GraspKoef = 1.130

[ManualSpeedXYZ]
DISPLAY_SECTION = 1
Xminus =  -20
Xplus    =  20
Yminus =  -20
Yplus    =  20
Zminus =  -20
Zplus    =  20
Pminus =  -10000
Pplus    = 10000
Rminus = -20000
Rplus    = 20000

[Gearing]
DISPLAY_SECTION = 0
Gearing_1  =   1
Gearing_2  =  -1
Gearing_3  =  -1
Gearing_4  =   1
Gearing_5  =   0

[Motion]
AccelA = 0.3
AccelAccelA = 0.3
AccelB = 0.3
AccelAccelB = 0.3

DISPLAY_TotalTimeA  = 0
TotalTimeA  = 3.0

MaxLinearSpeed = 0.20
MaxJointSpeed = 2.0 


// MaxLinearSpeed = 0.2  0.22 0.3
// MaxJointSpeed = 1.74533 3.0
```
### Par\er4u\$CURRENT\ER4Ax1.ini

```
// File: ER4Ax1.ini    Ver 1.31          Date: 06-feb-2003

[General]
DISPLAY_AxisType = 1
AxisType     = 0

; ImpactDetect = 130 70

DISPLAY_ImpactDetect = 1
ImpactDetect = 70

DISPLAY_ExactEpsilon = 0
ExactEpsilon = 5

;  EncLimit_1   = -25000 
;  EncLimit_2   = 25000 

DISPLAY_EncLimit_1 = 1
EncLimit_1   = -25000 

DISPLAY_EncLimit_2 = 1
EncLimit_2   =  20000 


[Speed]
DISPLAY_SECTION = 1
; MaxSpeed = 4000  5300 7000 8000 7500

MaxSpeed = 6500

; MaxAccel = 6000 10000 11500
MaxAccel = 11000

Manual_1 = -145
Manual_2 =  145

[Cartesian]
DISPLAY_SECTION = 1

NoEnc90 = -12770 
HorizPos= 0

[Thermic]
DISPLAY_SECTION = 0
CountsPerRound           = 20
MaximumVoltage           = 24
AmbientTemperature       = 25
MaximumTemperature       = 100
RotorResistance          = 1
BackEMFConstant          = 1.4
ThermalTimeConstant      = 7.2
ThermalImpedance        = 22.7

[Servo]
;  1.  ER-4 USB 
;  PropGain     = 21000     100000  120000
;  DifferGain   = 16000       60000   1200000
;  IntegralGain = 7500       12000    12000
; FeedForward  = 300           0       0

PropGain     =   110000
DifferGain    =    750000
IntegralGain =   12000
FeedForward  = 0
Bias  = 0

DISPLAY_VelocityLimit = 0
VelocityLimit  = 61440

DISPLAY_AccelLimit = 0
AccelLimit     = 2048

DISPLAY_TorqueLimit = 0
TorqueLimit    = 1000

DISPLAY_TorquePWM = 0
TorquePWM     = 1

[Homing]
; Type         = 15   

DISPLAY_Type = 0
Type         = 14   

Velocity     = 110

DISPLAY_SwitchState = 0
SwitchState  = 1

DISPLAY_SwitchMask = 0
SwitchMask   = 4

DISPLAY_ImpactCondEnc   = 1
ImpactCondEnc   = 2

DISPLAY_ImpactCondTicks   = 1
ImpactCondTicks = 5

;   MaxTime      =  55000 
MaxTime      =  110000

DISPLAY_MaxDistance   = 1
MaxDistance  = 99999

Offset       = 0
```
### Par\er4u\$CURRENT\ER4Ax2.ini

```
// File: ER4Ax2.ini            Ver 1.32           Date: 31-MAR-2003

[General]
DISPLAY_AxisType = 1
AxisType     = 0

; ImpactDetect = 100 70

DISPLAY_ImpactDetect = 1
ImpactDetect = 70

DISPLAY_ExactEpsilon = 0
ExactEpsilon = 5

DISPLAY_EncLimit_1 = 1
EncLimit_1   = -18000 

DISPLAY_EncLimit_2 = 1
EncLimit_2   = 1500 

; EncLimit_1   = -25000 
; EncLimit_2   = 25000 


[Speed]
DISPLAY_SECTION = 1
; MaxSpeed = 4000 5000

MaxSpeed = 6500

; MaxAccel = 5000 6000 10000 11500
MaxAccel = 11000

Manual_1 = 145
Manual_2 = -145

;Manual_1 = 145
;Manual_2 = -145


[Cartesian]
DISPLAY_SECTION = 1

NoEnc90 = -10216 
HorizPos=  -13653

[Thermic]
DISPLAY_SECTION = 0
CountsPerRound           = 20
MaximumVoltage           = 24
AmbientTemperature       = 25
MaximumTemperature       = 100
RotorResistance          = 1
BackEMFConstant          = 1.4
ThermalTimeConstant      = 7.2
ThermalImpedance        = 22.7

[Servo]
; 1.  ER-4 USB 
;PropGain     = 21000    100000
;DifferGain   = 16000      60000 
;IntegralGain = 7500      12000
;FeedForward  = 0           0    

PropGain     =   120000
DifferGain    =   1200000
IntegralGain =   12000
FeedForward  = 0
Bias  = 0

DISPLAY_VelocityLimit = 0
VelocityLimit  = 61440

DISPLAY_AccelLimit = 0
AccelLimit     = 2048

; TorqueLimit = 1000

DISPLAY_TorqueLimit = 0
TorqueLimit    = 32000

DISPLAY_TorquePWM = 0
TorquePWM     = 1

[Homing]
DISPLAY_Type = 0
Type         = 16  

; Velocity     = 100
  Velocity     = 90

DISPLAY_SwitchState = 0
SwitchState  = 1

DISPLAY_SwitchMask = 0
SwitchMask   = 4

DISPLAY_ImpactCondEnc   = 1
ImpactCondEnc   = 2

DISPLAY_ImpactCondTicks   = 1
ImpactCondTicks = 10

; MaxTime      =  30000
MaxTime      = 60000

DISPLAY_MaxDistance   = 1
MaxDistance  = 30000
 
;  Offset       = -97
Offset       = -190
```
### Par\er4u\$CURRENT\ER4Ax3.ini

```
// File: ER4Ax3.ini               Ver 1.31          Date: 06-feb-2003

[General]
DISPLAY_AxisType = 1
AxisType     = 0

;ImpactDetect = 100 150

DISPLAY_ImpactDetect = 1
ImpactDetect = 70

DISPLAY_ExactEpsilon = 0
ExactEpsilon = 20

DISPLAY_EncLimit_1 = 1
EncLimit_1   = -25000 

DISPLAY_EncLimit_2 = 1
EncLimit_2   = 20000 

; EncLimit_1   = -30000 
; EncLimit_2   = 30000 


[Speed]
DISPLAY_SECTION = 1
; MaxSpeed = 4000 5200 8500 7500

MaxSpeed = 6500

;  MaxAccel = 6000 10000 11000 11500
MaxAccel = 11000

;Manual_1 = 130
; Manual_2 = -130

Manual_1 = 160
Manual_2 = -160

[Cartesian]
DISPLAY_SECTION = 1

NoEnc90 = 10216 
HorizPos= -10786

[Thermic]
DISPLAY_SECTION = 0
CountsPerRound            = 20
MaximumVoltage            = 24
AmbientTemperature       = 25
MaximumTemperature     = 100
RotorResistance             = 1
BackEMFConstant          = 1.4
ThermalTimeConstant      = 7.2
ThermalImpedance          = 22.7001

[Servo_Prev]
DISPLAY_SECTION = 0
PropGain     = 21000   100000
DifferGain   = 16000     60000
IntegralGain = 6000     12000
FeedForward  = 0         0 

[Servo]
PropGain     =   120000
DifferGain    =   1200000
IntegralGain =   12000
FeedForward  = 0
Bias  = 0

DISPLAY_VelocityLimit = 0
VelocityLimit = 61440

DISPLAY_AccelLimit = 0
AccelLimit     = 2048

DISPLAY_TorqueLimit = 0
TorqueLimit    = 1000

DISPLAY_TorquePWM = 0
TorquePWM     = 1

[Homing]

; Type         = 14   15

DISPLAY_Type = 0
Type         = 14

Velocity     = 100

DISPLAY_SwitchState = 0
SwitchState  = 1

DISPLAY_SwitchMask = 0
SwitchMask   = 4

DISPLAY_ImpactCondEnc   = 1
ImpactCondEnc   = 2

DISPLAY_ImpactCondTicks   = 1
ImpactCondTicks = 10

; MaxTime    =  45000
MaxTime   = 90000

DISPLAY_MaxDistance   = 1
MaxDistance  = 10000
; Offset       = 0

Offset       = 45
```
### Par\er4u\$CURRENT\ER4Ax4.ini

```
// File: ER4Ax4.ini       Ver 1.31       Date: 06-FEB-2003

[General]
DISPLAY_AxisType = 1
AxisType     = 0

; ImpactDetect = 150 70

DISPLAY_ImpactDetect = 1
ImpactDetect = 70

DISPLAY_ExactEpsilon = 0
ExactEpsilon = 20

DISPLAY_EncLimit_1 = 1
EncLimit_1   = -15000 

DISPLAY_EncLimit_2 = 1
EncLimit_2   =  15000    

; EncLimit_1   = -1000000 
; EncLimit_2   = 1000000    

[Speed]
DISPLAY_SECTION = 1
;  MaxSpeed = 4000 5000 8000

MaxSpeed = 6500

; MaxAccel = 6000 10000 11500
MaxAccel = 11000

Manual_1 =  300
Manual_2 =  -300

[Cartesian]
DISPLAY_SECTION = 1

NoEnc90 = 2511 
HorizPos= -1773

[Thermic]
DISPLAY_SECTION = 0
CountsPerRound           = 20
MaximumVoltage           = 24
AmbientTemperature       = 25
MaximumTemperature       = 100
RotorResistance          = 1
BackEMFConstant          = 1.4
ThermalTimeConstant      = 7.2
ThermalImpedance        = 22.7

[Servo_PREV]
DISPLAY_SECTION = 0
PropGain     = 18000      100000
DifferGain   = 14000        60000
IntegralGain = 6000        12000 
FeedForward  = 300           0   

[Servo]
PropGain      =  120000
DifferGain     =   1200000
IntegralGain  =   12000
FeedForward =   0
Bias  = 0

DISPLAY_VelocityLimit = 0
VelocityLimit = 61440

DISPLAY_AccelLimit = 0
AccelLimit     = 2048

DISPLAY_TorqueLimit = 0
TorqueLimit    = 1000

DISPLAY_TorquePWM = 0
TorquePWM     = 1

[Homing]
DISPLAY_Type = 0
Type         = 15

Velocity     = 90

DISPLAY_SwitchState = 0
SwitchState  = 1

DISPLAY_SwitchMask = 0
SwitchMask   = 4

DISPLAY_ImpactCondEnc   = 1
ImpactCondEnc   = 2

DISPLAY_ImpactCondTicks   = 1
ImpactCondTicks = 2

;  MaxTime      = 25000
MaxTime      = 55000

DISPLAY_MaxDistance   = 1
MaxDistance  = 10000    
; Offset       =  850 875 900
Offset       =  850
```
### Par\er4u\$CURRENT\ER4Ax5.ini

```
// File: ER4Ax5.ini     Ver 1.32       Date: 09-feb-2003

[General]
DISPLAY_AxisType = 1
AxisType     = 0

; ImpactDetect = 150 70

DISPLAY_ImpactDetect = 1
ImpactDetect = 70

DISPLAY_ExactEpsilon = 0
ExactEpsilon = 20

DISPLAY_EncLimit_1 = 1
EncLimit_1   = -1000000

DISPLAY_EncLimit_2 = 1
EncLimit_2   =  1000000

; EncLimit_1   = -15000
; EncLimit_2   = 15000

[Speed]
DISPLAY_SECTION = 1
; MaxSpeed = 4000 5000

MaxSpeed = 6500

; MaxAccel = 6000 10000 11500

MaxAccel = 11000

;Manual_1 = -600
;Manual_2 =  600

Manual_1 = -475
Manual_2 =  475

[Cartesian]
DISPLAY_SECTION = 1

NoEnc90 = 2511 
HorizPos= 0

[Thermic]
DISPLAY_SECTION = 0
CountsPerRound           = 20
MaximumVoltage           = 24
AmbientTemperature       = 25
MaximumTemperature       = 100
RotorResistance          = 1
BackEMFConstant          = 1.4
ThermalTimeConstant      = 7.2
ThermalImpedance        = 22.7

[Servo_Prev]
DISPLAY_SECTION = 0
PropGain     = 18000    100000
DifferGain   = 14000      60000
IntegralGain = 6000      12000 
FeedForward  = 300      0 

[Servo]
PropGain     = 120000
DifferGain    =  1200000
IntegralGain =  12000
FeedForward  = 0
Bias  = 0

DISPLAY_VelocityLimit = 0
VelocityLimit = 61440

DISPLAY_AccelLimit = 0
AccelLimit     = 2048

DISPLAY_TorqueLimit = 0
TorqueLimit    = 1000

DISPLAY_TorquePWM = 0
TorquePWM     = 1

[Homing]

DISPLAY_Type = 0
Type         = 16

; Velocity     = -85
Velocity     = -90

DISPLAY_SwitchState = 0
SwitchState  = 1

DISPLAY_SwitchMask = 0
SwitchMask   = 4

DISPLAY_ImpactCondEnc   = 1
ImpactCondEnc   = 5

DISPLAY_ImpactCondTicks   = 1
ImpactCondTicks = 10

; MaxTime      = 30000 60000
MaxTime      = 75000

DISPLAY_MaxDistance   = 1
MaxDistance  = 10000
; Offset         =  -570 -650
Offset         = -690
```
### Par\er4u\$CURRENT\ER4Ax6.ini

```
// File: ER4Ax6.ini           Ver 1.30         Date: 11-FEB-2003

[General]
DISPLAY_AxisType = 1
AxisType     = 3

; ImpactDetect = 400

DISPLAY_ImpactDetect = 1
ImpactDetect = 300

DISPLAY_ExactEpsilon = 0
ExactEpsilon = 200

DISPLAY_EncLimit_1 = 1
EncLimit_1   = -200

DISPLAY_EncLimit_2 = 1
EncLimit_2   = 6000

[Speed]
DISPLAY_SECTION = 1
MaxSpeed = 15000
MaxAccel =  50000

Manual_1 = -7500
Manual_2 =  7500

[Cartesian]
DISPLAY_SECTION = 1

NoEnc90 = 6075 
HorizPos= 0

[Thermic]
DISPLAY_SECTION = 0
CountsPerRound           = 80
MaximumVoltage           = 24
AmbientTemperature       = 25
MaximumTemperature       = 100
RotorResistance          = 1
BackEMFConstant          = 1.4
ThermalTimeConstant      = 7.2
ThermalImpedance         = 22.7

[Servo]
; PropGain     = 60000     
; DifferGain   =   6000
; IntegralGain = 2000
; FeedForward  = 500


PropGain     = 100000
DifferGain   =   800000
IntegralGain =  10000
FeedForward  = 500
Bias  = 0

DISPLAY_VelocityLimit = 0
VelocityLimit= 6144


DISPLAY_AccelLimit = 0
AccelLimit   = 20

DISPLAY_TorqueLimit = 0
TorqueLimit  = 32000

DISPLAY_TorquePWM = 0
TorquePWM    = 1

[Homing]
DISPLAY_Type = 0
Type         = 17  
; Velocity     = -100 -150

Velocity     = -165

DISPLAY_SwitchState = 0
SwitchState  = 1

DISPLAY_SwitchMask = 0
SwitchMask   = 4

DISPLAY_ImpactCondEnc   = 1
ImpactCondEnc   = 2

;  ImpactCondTicks = 10

DISPLAY_ImpactCondTicks   = 1
ImpactCondTicks = 2


MaxTime      = 15

DISPLAY_MaxDistance   = 1
MaxDistance  = 10000
Offset       = 0
```
### Par\er4u\$CURRENT\Periph.ini

```
//  Periph.ini                                   09-MAR-2014

[General]

;  21 ( ER-2u ),  41(ER-4u)

SystemType = 41


[Devices]

;  Not Connected
Device_1  = NOC

;  Rotary Table, 24V
Device_2  = RT24

; Conveyor Belt (gray),  24V
Device_3  = CONV24

;  Slidebase 1.0m, Belt-drive
Device_4  = LSB100B

; Slidebase 1.8m, Belt-drive
Device_5  = LSB180B

;    Linear Table 0.3m
Device_6  = LT03

;  XY Table X axis
Device_7  = XYT03X

;  XY Table Y axis
Device_8  = XYT03Y

;   Motor Kit (127.7:1), 24V
Device_9 = MK24_127

[Devices_Original]

;  Not Connected
Device_1  = NOC

;  Rotary Table, 24V
Device_2  = RT24

; Conveyor Belt (gray),  24V
Device_3  = CONV24

;  Slidebase 1.0m, Belt-drive
Device_4  = LSB100B

; Slidebase 1.8m, Belt-drive
Device_5  = LSB180B

;    Linear Table 0.3m
Device_6  = LT03

;  XY Table X axis
Device_7  = XYT03X

;  XY Table Y axis
Device_8  = XYT03Y

;   Motor Kit (127.7:1), 24V
Device_9 = MK24_127
```
### Par\er4u\$CURRENT\CONV24.ini

```
// File: conv24.ini    Ver 1.08          Date: 16-OCT-2001

[General]
DISPLAY_AxisType = 1
AxisType     = 5

DISPLAY_ImpactDetect = 1
ImpactDetect = 150

DISPLAY_ExactEpsilon = 0
ExactEpsilon = 5

DISPLAY_EncLimit_1 = 1
EncLimit_1   = -16000000 

DISPLAY_EncLimit_2 = 1
EncLimit_2   = 16000000 


[Speed]
DISPLAY_SECTION = 1
; MaxSpeed = 4000 5500 7000 9500

MaxSpeed = 8500

; MaxAccel = 3000 6000 10000 15000
MaxAccel = 10000

;Manual_1 = -1000
;Manual_2 =  1000

Manual_1 = -1200
Manual_2 =  1200

[Cartesian]
DISPLAY_SECTION = 1

NoEnc90 = 3610
HorizPos= 0

[Thermic]
DISPLAY_SECTION = 0
CountsPerRound           = 80
MaximumVoltage           = 24
AmbientTemperature       = 25
MaximumTemperature       = 100
RotorResistance          = 1
BackEMFConstant          = 4.6667
ThermalTimeConstant      = 7.2
ThermalImpedance        = 22.7

[Servo]

; ER-4pc
; PropGain     = 10000
; DifferGain   =   500
; IntegralGain =  100
; FeedForward  = 0

; 1.  ER-4 USB 
; PropGain     = 14000
; DifferGain   =  1400
; IntegralGain = 2500
; FeedForward  = 0

PropGain     = 100000
DifferGain   =  800000
IntegralGain = 10000
FeedForward  = 0
Bias     =  0

DISPLAY_VelocityLimit = 0
VelocityLimit  = 61440

DISPLAY_AccelLimit = 0
AccelLimit     = 2048

; TorqueLimit = 1000

DISPLAY_TorqueLimit = 0
TorqueLimit    = 32000

DISPLAY_TorquePWM = 0
TorquePWM     = 1

[Homing]
DISPLAY_Type = 0
Type         = 0 

Velocity     = 80

DISPLAY_SwitchState = 0
SwitchState  = 1

DISPLAY_SwitchMask = 0
SwitchMask   = 4

DISPLAY_ImpactCondEnc   = 1
ImpactCondEnc   = 0

DISPLAY_ImpactCondTicks   = 1
ImpactCondTicks = 0

MaxTime      = 10000

DISPLAY_MaxDistance   = 1
MaxDistance  0
Offset       = 0
```
**Other .ini in Par\er4u\$CURRENT (LSB*, LT03, MK24_127, noc, RT24, XYT03*) are generic peripheral/axis templates; listed, not pasted:**

```
CONV24.ini
ER4Ax1.ini
ER4Ax2.ini
ER4Ax3.ini
ER4Ax4.ini
ER4Ax5.ini
ER4Ax6.ini
LSB100B.INI
LSB180B.INI
LT03.ini
MK24_127.ini
noc.ini
Periph.ini
ROB_4u.INI
RT24.ini
XYT03X.ini
XYT03Y.ini
```
**Do the other Par\er4u sets differ from $CURRENT? (SHA256 comparison of ROB_4u.INI and ER4Ax1-6.ini)**

```
$2kg       ROB_4u.INI   same as $CURRENT
$2kg       ER4Ax1.ini   DIFFERENT
$2kg       ER4Ax2.ini   DIFFERENT
$2kg       ER4Ax3.ini   DIFFERENT
$2kg       ER4Ax4.ini   DIFFERENT
$2kg       ER4Ax5.ini   DIFFERENT
$2kg       ER4Ax6.ini   DIFFERENT
$3kg       ROB_4u.INI   same as $CURRENT
$3kg       ER4Ax1.ini   DIFFERENT
$3kg       ER4Ax2.ini   DIFFERENT
$3kg       ER4Ax3.ini   DIFFERENT
$3kg       ER4Ax4.ini   DIFFERENT
$3kg       ER4Ax5.ini   DIFFERENT
$3kg       ER4Ax6.ini   DIFFERENT
$Default   ROB_4u.INI   same as $CURRENT
$Default   ER4Ax1.ini   same as $CURRENT
$Default   ER4Ax2.ini   same as $CURRENT
$Default   ER4Ax3.ini   same as $CURRENT
$Default   ER4Ax4.ini   same as $CURRENT
$Default   ER4Ax5.ini   same as $CURRENT
$Default   ER4Ax6.ini   same as $CURRENT
$MaxSpeed  ROB_4u.INI   same as $CURRENT
$MaxSpeed  ER4Ax1.ini   DIFFERENT
$MaxSpeed  ER4Ax2.ini   DIFFERENT
$MaxSpeed  ER4Ax3.ini   DIFFERENT
$MaxSpeed  ER4Ax4.ini   DIFFERENT
$MaxSpeed  ER4Ax5.ini   DIFFERENT
$MaxSpeed  ER4Ax6.ini   same as $CURRENT
```
Searched for 'Begin of the homing' and 'Home switch is Off' in: C:\scratch (all, incl. bin), the repo, %TEMP%, %APPDATA%, ProgramData and C:\usbc_capture (if present). %LOCALAPPDATA% is skipped (browser and app caches). Claude's own temp/session folders excluded (they contain this search string).

**not found**: no file contains either string.

**USBC.LOG next to the DLL (full):** (log level in USBC.INI may be low; see USBC.INI above)

```
1 - Nov 12 14:52:48. 55 - Create link with USB device #  0
2 - Nov 12 14:57:05.385 - ***  Error Message (911)  Motion in progress
```
**SCBS.LOG (full):**

```
Command line: /CIMDD_STANDALONE_ONLY /I=ACLVD1.INI /N=11
Current directory: C:\Intelitek\SCORBASE\OpenCIM\MICROCIM-DEMO\WS1
```
**Any other USBC*.log / *.LOG / DLL-named logs on C:\ named USBC* or SCBS*:**

```
C:\scratch\bin\SCBS.LOG 126 10/13/2026 15:34:35
C:\scratch\bin\USBC.LOG 132 11/12/2026 14:57:05
C:\scratch\nov-logs\scratch\bin\SCBS.LOG 126 10/13/2026 15:34:35
C:\scratch\nov-logs\scratch\bin\USBC.LOG 132 11/12/2026 14:57:05
C:\Intelitek\RoboCell\BIN\SCBS.LOG 126 05/30/2018 13:48:46
C:\Intelitek\RoboCell\BIN\USBC.LOG 0 05/30/2018 13:48:50
C:\Intelitek\SCORBASE\BIN\SCBS.LOG 126 10/20/2026 17:25:21
C:\Intelitek\SCORBASE\BIN\USBC.LOG 453 10/20/2026 17:29:54
```
**C:\scratch\bin\python.exe** (embeddable build, is the 32-bit/64-bit one?):

```
Python 3.13.5
32 bit 3.13.5 (tags/v3.13.5:6cb20a2, Jun 11 2025, 15:56:57) [MSC v.1943 32 bit (Intel)]
```
**Other pythons on PATH / py launcher:**

```
C:\Users\englab\AppData\Local\Microsoft\WindowsApps\python.exe
C:\WINDOWS\py.exe
 -V:3.12 *        C:\Users\englab\AppData\Local\Programs\Python\Python312\python.exe
```
**frida:**

frida command not found on PATH.

**C:\usbc_capture exists?** False

```

  Status:                     Started
  Driver Name:                oem195.inf
  
> Instance ID:                USB\VID_09F1&PID_0007\5&1caaa62e&0&3
  Device Description:         USB robot controller
  Class Name:                 ERUSB
  Class GUID:                 {aaff4533-48fb-49d2-9228-519b82b15480}
  Manufacturer Name:          Intelitek
  Status:                     Started
  Driver Name:                oem20.inf
  
  Instance ID:                IEEE1667\Control&Prod_CT250MX500SSD1&Rev_M3CR023\1846E1D7F62D&0&Control
  Device Description:         Generic IEEE 1667 ACT
  Class Name:                 EhStorSilo
  Class GUID:                 {9da2b80f-f89f-4a49-a5c2-511b085b9e8a}
  Manufacturer Name:          (IEEE 1667 Compatible ACTs)
```
**Driver package details:**

```


DeviceName         : USB robot controller
DeviceID           : USB\VID_09F1&PID_0007\5&1CAAA62E&0&3
DriverProviderName : Intelitek
DriverVersion      : 1.0.2000.0
DriverDate         : 5/16/2009 5:00:00 PM
InfName            : oem20.inf
Manufacturer       : Intelitek
```
**oem inf (if any):** oem20.inf


## 5b. Addendum: driver logs under C:\Intelitek (not covered by the first search)

Searched C:\Intelitek recursively (text/ini/log files under 20 MB) for Begin of the homing and Home switch is Off: **not found in any file.** The driver's log level is the likely reason: C:\scratch\bin\USBC.INI has [Log] Level = 1 (Counter/TimeStamp/Show = YES). Homing lines probably need a higher Level (value not known; not changed, read-only job).

Logs that exist (copied to C:\scratch\nov-logs\intelitek\):

### C:\Intelitek\SCORBASE\BIN\USBC.LOG (453 bytes, 10/20/2026 17:29:54)
```
1 - Oct 20 17:25:47. 86 - Attempt create link with USB driver is failed
Error: (2) The system cannot find the file specified.


2 - Oct 20 17:26:32.701 - Attempt create link with USB driver is failed
Error: (2) The system cannot find the file specified.


3 - Oct 20 17:28:09.892 - Attempt create link with USB driver is failed
Error: (2) The system cannot find the file specified.


4 - Oct 20 17:29:54.155 - Create link with USB device #  0
```

### C:\Intelitek\SCORBASE\BIN\SCBS.LOG (126 bytes, 10/20/2026 17:25:21)
```
Command line: /CIMDD_STANDALONE_ONLY /I=ACLVD1.INI /N=11
Current directory: C:\Intelitek\SCORBASE\OpenCIM\MICROCIM-DEMO\WS1
```

### C:\Intelitek\RoboCell\BIN\USBC.LOG (0 bytes, 05/30/2018 13:48:50)
```
```

### C:\Intelitek\RoboCell\BIN\SCBS.LOG (126 bytes, 05/30/2018 13:48:46)
```
Command line: /CIMDD_STANDALONE_ONLY /I=ACLVD1.INI /N=11
Current directory: C:\Intelitek\RoboCell\OpenCIM\MICROCIM-DEMO\WS1
```

**Note:** C:\Intelitek\SCORBASE\BIN\USBC.dll has the same SHA256 as C:\scratch\bin\USBC.dll (6118465D...D821), so the DLL used by our server is the SCORBASE one.

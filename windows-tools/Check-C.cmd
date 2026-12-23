@echo off
setlocal DisableDelayedExpansion
set "CKC_SELF=%~f0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command "$source=[IO.File]::ReadAllText($env:CKC_SELF,[Text.Encoding]::UTF8); $parts=$source -split '(?m)^# PS-REPORT\r?$',2; if($parts.Length -ne 2){throw 'Invalid file'}; & ([ScriptBlock]::Create($parts[1]))"
set "CKC_RC=%ERRORLEVEL%"
if not "%CKC_RC%"=="0" echo Report incomplete. No repair was run.
pause
exit /b %CKC_RC%
# PS-REPORT
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$report = New-Object 'System.Collections.Generic.List[string]'
function Line([string]$s) { $report.Add($s) }
function Stamp([datetime]$d) { $d.ToString('yyyy-MM-dd HH:mm:ss.fff zzz') }
function Clean([string]$s) {
    $s = $s -replace '(?i)(\\(?:Users|Documents and Settings)\\)[^\\\r\n]+', '$1<user>'
    $s = $s -replace '(?i)\bS-1-5-21-[0-9-]+','<sid>'
    $s = $s -replace '(?i)(SerialNumber|Serial Number|序列号)\s*[:=：]\s*\S+','$1 <hidden>'
    if ($env:COMPUTERNAME) { $s = $s -replace ('(?i)\b'+[regex]::Escape($env:COMPUTERNAME)+'\b'), '<pc>' }
    $s.Trim()
}
function Events($log, $query, $count, $mode) {
    try {
        $rows = @(Get-WinEvent -LogName $log -FilterXPath $query -MaxEvents $count -ErrorAction Stop)
    } catch {
        if ($_.FullyQualifiedErrorId -match 'NoMatchingEventsFound') { Line '未找到匹配记录。' }
        else { Line ('无法读取事件。' + $_.FullyQualifiedErrorId) }
        return
    }
    foreach ($ev in $rows) {
        try {
            Line ('['+(Stamp $ev.TimeCreated)+'] '+$ev.ProviderName+'  ID='+$ev.Id+'  Record='+$ev.RecordId)
            if ($mode -eq 'boot' -and $ev.Id -ne 27) { continue }
            $msg = ''
            try { $msg = [string]$ev.Message } catch {}
            if ([string]::IsNullOrWhiteSpace($msg)) {
                $msg = ($ev.Properties | ForEach-Object { if ($_.Value -is [string] -or $_.Value -is [int] -or $_.Value -is [uint32]) { $_.Value } }) -join [Environment]::NewLine
            }
            if ([string]::IsNullOrWhiteSpace($msg)) { Line '此事件无可读正文。'; continue }
            $msg = Clean $msg
            if ($msg.Length -gt 90000) {
                $msg = $msg.Substring(0,42000) + [Environment]::NewLine + '... 中段过长，仅保留 PA 相关行 ...' + [Environment]::NewLine + (($msg -split '\r?\n' | Where-Object { $_ -match '\\PA\\' } | Select-Object -First 40) -join [Environment]::NewLine) + [Environment]::NewLine + $msg.Substring($msg.Length-36000)
            }
            Line $msg
        } catch { Line ('事件部分字段不可读。'+$_.FullyQualifiedErrorId) }
    }
}
function FileRow($f) {
    Line ('{0}   {1} bytes   {2}' -f (Stamp $f.LastWriteTime),$f.Length,$f.Name)
}
function Snapshot($file) {
    $z = $null
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $z = [IO.Compression.ZipFile]::OpenRead($file)
        $e = $z.GetEntry('session.json')
        if ($null -eq $e -or $e.Length -gt 262144) { Line '无可用 session.json 摘要。'; return }
        $rd = [IO.StreamReader]::new($e.Open(),[Text.Encoding]::UTF8)
        try {
            $buf = New-Object char[] 262145
            $n = $rd.ReadBlock($buf,0,$buf.Length)
            if ($n -ge $buf.Length) { Line '会话摘要超出长度限制。'; return }
            $jsonText = [string]::new($buf,0,$n)
            $obj = $jsonText | ConvertFrom-Json
        } finally { $rd.Dispose() }
        if ([string]$obj.phase -in @('live','exit','manual')) { Line ('phase='+$obj.phase) }
        if ($jsonText -cmatch '"generated"\s*:\s*"([0-9T:+.\-Z]{10,40})"') { Line ('generated='+$Matches[1]) }
        if ($jsonText -cmatch '"start"\s*:\s*([0-9]{9,11}(\.[0-9]+)?)\s*[,}]') { Line ('start_unix='+$Matches[1]) }
    } catch { Line ('会话摘要不可读。'+$_.FullyQualifiedErrorId) }
    finally { if ($null -ne $z) { $z.Dispose() } }
}
function PVEvidence([string]$root) {
    $base = Join-Path $root 'PV-Diagnostics'
    if (!(Test-Path -LiteralPath $base -PathType Container)) { Line '未找到 PV-Diagnostics。'; return }
    foreach ($p in @($root,$base)) {
        if ((Get-Item -LiteralPath $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { Line '跳过目录链接。'; return }
    }
    $files = @(Get-ChildItem -LiteralPath $base -File -Force | Where-Object { !($_.Attributes -band [IO.FileAttributes]::ReparsePoint) })
    foreach ($f in $files) {
        if ($f.Name -in @('PV-Native.log','PV-LG-R6.6.log','PV-Session.zip','PV-R13.log')) {
            FileRow $f
            if ($f.Name -eq 'PV-Session.zip' -and $f.Length -le 16MB) { Snapshot $f.FullName }
            if ($f.Name -eq 'PV-Native.log' -and $f.Length -lt 2MB) {
                $tail = @(Get-Content -LiteralPath $f.FullName -Encoding UTF8 -Tail 20 | Where-Object { $_ -match '^PV exit=[0-9]{1,3}$' })
                if ($tail.Count -gt 0) { Line $tail[-1] }
            }
        }
    }
    $tmp = @($files | Where-Object { $_.Name -match '^(tmp[a-z0-9_]{8}|\.pv-session-[a-z0-9_]{8}|\.pvlog\.[a-z0-9]{6})$' } | Sort-Object LastWriteTime -Descending)
    Line ('可能残留的临时文件数='+$tmp.Count)
    foreach ($f in ($tmp | Select-Object -First 24)) { FileRow $f }
}
Write-Host 'Collecting existing Windows events. No scan or repair will run.'
Line ('C 盘事件核对  |  本机时间 '+(Stamp (Get-Date)))
Line '以下是已有记录。其他卷或其他磁盘的事件也可能出现，请按时间、卷名和磁盘号区分。'
Line '报告可能含文件路径，分享前请检查。'
try {
    $who = [Security.Principal.WindowsIdentity]::GetCurrent()
    $elevated = ([Security.Principal.WindowsPrincipal]::new($who)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    Line ('管理员权限='+$elevated)
} catch { Line '权限状态未知。' }
try {
    $part = Get-Partition -DriveLetter C -ErrorAction Stop
    $disk = Get-Disk -Number $part.DiskNumber -ErrorAction Stop
    Line ('C: Disk={0}  Partition={1}  Bus={2}  DiskStatus={3}' -f $part.DiskNumber,$part.PartitionNumber,$disk.BusType,$disk.HealthStatus)
} catch { Line '未获取磁盘号。' }
try {
    $v = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power' -Name HiberbootEnabled
    Line ('HiberbootEnabled='+$v.HiberbootEnabled+' （当前配置，不能说明上一次怎样关机）')
} catch { Line '未获取快速启动设置。' }
Line '--- 当前卷标志，不能反映修复前的状态 ---'
try {
    $raw = & "$env:SystemRoot\System32\fsutil.exe" dirty query C: 2>&1
    Line ('fsutil dirty query C:  exit='+$LASTEXITCODE)
    Line (Clean ($raw | Out-String))
} catch { Line '无法读取卷标志，继续获取已有日志。' }
Line '--- 开机磁盘检查 Wininit，最多 5 次 ---'
Events 'Application' "*[System[(Provider[@Name='Microsoft-Windows-Wininit'] or Provider[@Name='Wininit'] or Provider[@EventSourceName='Wininit']) and (EventID=1001)]]" 5 'repair'
Line '--- Chkdsk，最多 6 次 ---'
Events 'Application' "*[System[Provider[@Name='Chkdsk'] or Provider[@Name='Microsoft-Windows-Chkdsk'] or Provider[@EventSourceName='Chkdsk']]]" 6 'repair'
Line '--- 文件系统事件，最多 32 条 ---'
Events 'System' "*[System[(Provider[@Name='Ntfs'] or Provider[@Name='Microsoft-Windows-Ntfs']) and (EventID=55 or EventID=98 or EventID=50 or EventID=57 or EventID=130 or EventID=137 or EventID=140 or Level=2 or Level=3)]]" 32 'storage'
Line '--- 磁盘、控制器和卷异常，最多 24 条，可能涉及其他磁盘 ---'
Events 'System' "*[System[(Provider[@Name='disk'] or Provider[@Name='Disk'] or Provider[@Name='stornvme'] or Provider[@Name='storahci'] or Provider[@Name='storport'] or Provider[@Name='Microsoft-Windows-StorPort'] or Provider[@Name='iaStorAC'] or Provider[@Name='iaStorVD'] or Provider[@Name='volmgr'] or Provider[@Name='volsnap']) and (Level=1 or Level=2 or Level=3)]]" 24 'storage'
Line '--- Windows 启停，最多 32 条。12 启动，13 关闭，27 启动类型，41/6008 非正常退出 ---'
Events 'System' "*[System[(Provider[@Name='Microsoft-Windows-Kernel-General'] and (EventID=12 or EventID=13)) or (Provider[@Name='Microsoft-Windows-Kernel-Boot'] and EventID=27) or (Provider[@Name='Microsoft-Windows-Kernel-Power'] and EventID=41) or (Provider[@Name='EventLog'] and EventID=6008)]]" 32 'boot'
Line '--- C:\PA\PV-Diagnostics 文件修改时间及现存会话摘要。不是卸载成功的证明 ---'
try { PVEvidence 'C:\PA' } catch { Line ('未读完 PV 文件元数据。'+$_.FullyQualifiedErrorId) }
Line '--- 结束 ---'
try {
    $dest = [IO.Path]::ChangeExtension($env:CKC_SELF, '.txt')
    if ([IO.File]::Exists($dest)) { $dest = [IO.Path]::ChangeExtension($env:CKC_SELF, ((Get-Date -Format 'yyyyMMdd-HHmmss-fff')+'.txt')) }
    $stream = [IO.File]::Open($dest,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try {
        $writer = [IO.StreamWriter]::new($stream,[Text.UTF8Encoding]::new($true))
        try { foreach ($row in $report) { $writer.WriteLine($row) } } finally { $writer.Dispose() }
    } finally { $stream.Dispose() }
    Write-Host 'Report saved next to this program:'
    Write-Host $dest
    Write-Host 'Review file paths before sharing. Nothing has been uploaded.'
} catch {
    Write-Host 'Could not save here. Copy the CMD file to a writable folder and run again.'
    Write-Host $_.Exception.Message
    exit 1
}

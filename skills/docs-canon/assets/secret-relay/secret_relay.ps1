#requires -Version 5.1
<#
 secret_relay.py 의 차선책. Python 3.11 이상이 없는 Windows 에서 relay.cmd 가 부른다.
 명령, relay.config.json, 저장 항목 형식은 Python 판과 같아 서로 등록한 항목을 읽는다.
 빠진 기능: 평문 사본 확인(traces). import 는 되지만 사본은 확인하지 않았다고 알린다.
 Windows PowerShell 5.1 이 한글을 읽도록 이 파일은 BOM 이 있는 UTF-8 로 둔다.
#>
Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'
$maxStored = 2560
$utf8 = New-Object Text.UTF8Encoding($false, $true)
$latin1 = [Text.Encoding]::GetEncoding(28591)

Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
public static class RelayStore {
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct CREDENTIAL {
        public uint Flags; public uint Type; public string TargetName; public string Comment;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
        public uint BlobSize; public IntPtr Blob; public uint Persist; public uint AttributeCount;
        public IntPtr Attributes; public string TargetAlias; public string UserName;
    }
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredReadW(string target, uint type, uint flags, out IntPtr credential);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredWriteW(ref CREDENTIAL credential, uint flags);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CredDeleteW(string target, uint type, uint flags);
    [DllImport("advapi32.dll")] static extern void CredFree(IntPtr buffer);

    public static string Read(string target) {
        IntPtr p;
        if (!CredReadW(target, 1, 0, out p)) {
            int error = Marshal.GetLastWin32Error();
            if (error == 1168) return null; // ERROR_NOT_FOUND
            throw new Win32Exception(error);
        }
        try {
            CREDENTIAL c = (CREDENTIAL)Marshal.PtrToStructure(p, typeof(CREDENTIAL));
            byte[] data = new byte[c.BlobSize];
            Marshal.Copy(c.Blob, data, 0, data.Length);
            return Encoding.ASCII.GetString(data);
        } finally { CredFree(p); }
    }
    public static void Write(string target, string text) {
        byte[] data = Encoding.ASCII.GetBytes(text);
        IntPtr blob = Marshal.AllocHGlobal(data.Length);
        try {
            Marshal.Copy(data, 0, blob, data.Length);
            CREDENTIAL c = new CREDENTIAL();
            c.Type = 1; c.TargetName = target; c.UserName = "secret-relay"; c.Blob = blob; c.BlobSize = (uint)data.Length; c.Persist = 2;
            if (!CredWriteW(ref c, 0)) throw new Win32Exception(Marshal.GetLastWin32Error());
        } finally {
            Marshal.Copy(new byte[data.Length], 0, blob, data.Length);
            Marshal.FreeHGlobal(blob);
        }
    }
    public static bool Delete(string target) {
        if (CredDeleteW(target, 1, 0)) return true;
        int error = Marshal.GetLastWin32Error();
        if (error != 1168) throw new Win32Exception(error);
        return false;
    }
}
'@

function Stop-Relay([string]$code) { throw (New-Object InvalidOperationException "RELAY:$code") }
function Get-Field($object, [string]$name) { $p = $object.PSObject.Properties[$name]; if ($p) { $p.Value } }
function Get-Names($object) { @($object.PSObject.Properties | ForEach-Object { $_.Name }) }
function Get-Full([string]$path) { [IO.Path]::GetFullPath([IO.Path]::Combine($PSScriptRoot, $path)) }

function Pack-Value([string]$user, [string]$secret) {
    $text = 'v1:' + [Convert]::ToBase64String($utf8.GetBytes($user)) + ':' + [Convert]::ToBase64String($utf8.GetBytes($secret))
    if ($text.Length -gt $maxStored) { Stop-Relay 'VALUE_TOO_LONG' }
    $text
}
function Unpack-Value([string]$text) {
    $p = $text.Split(':')
    if ($p.Count -ne 3 -or $p[0] -cne 'v1') { Stop-Relay 'STORED_VALUE_INVALID' }
    try { $utf8.GetString([Convert]::FromBase64String($p[1])); $utf8.GetString([Convert]::FromBase64String($p[2])) }
    catch { Stop-Relay 'STORED_VALUE_INVALID' }
}
function Get-InputMethod {
    if (-not $env:SSH_CONNECTION -and [Environment]::UserInteractive) { 'window' }
    elseif (-not [Console]::IsInputRedirected) { 'terminal' } else { 'environment' }
}
function Get-FromEnvironment($spec) {
    $user = ''; $userKey = Get-Field $spec 'user'
    if ($userKey) { $user = [Environment]::GetEnvironmentVariable($userKey); if (-not $user) { return } }
    $secret = [Environment]::GetEnvironmentVariable($spec.secret)
    if ($secret) { $user; $secret }
}
function Read-Hidden([string]$label) {
    $s = Read-Host $label -AsSecureString
    [Net.NetworkCredential]::new('', $s).Password
}
function Read-Window([string]$title, [string]$item, [bool]$pair, [int]$seconds) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    [Windows.Forms.Application]::EnableVisualStyles()
    $form = New-Object Windows.Forms.Form -Property @{ Text = "비밀값 등록 ($title)"; FormBorderStyle = 'FixedDialog'; StartPosition = 'CenterScreen'; MaximizeBox = $false; MinimizeBox = $false; TopMost = $true }
    $script:y = 40
    $add = { param($type, $props) $c = New-Object "Windows.Forms.$type" -Property $props; $form.Controls.Add($c); $c }
    $null = & $add Label @{ Text = "$item 값을 입력하세요. 기록에는 남지 않습니다."; Left = 12; Top = 12; Width = 400 }
    $row = { param($label, $name, $hidden)
        $null = & $add Label @{ Text = $label; Left = 12; Top = $script:y + 3; Width = 76 }
        & $add TextBox @{ Name = $name; AccessibleName = $label; Left = 92; Top = $script:y; Width = 316; MaxLength = $maxStored; UseSystemPasswordChar = $hidden }
        $script:y += 32 }
    $id = $null; $label = '비밀값'
    if ($pair) { $id = & $row 'ID' 'UserValue' $false; $label = '비밀번호' }
    $box = & $row $label 'SecretValue' $true
    $ok = & $add Button @{ Name = 'Save'; Text = '저장'; Left = 236; Top = $script:y + 4; Width = 82; Height = 28 }
    $no = & $add Button @{ Name = 'Cancel'; Text = '취소'; Left = 326; Top = $script:y + 4; Width = 82; Height = 28; DialogResult = 'Cancel' }
    $form.ClientSize = New-Object Drawing.Size 420, ($script:y + 44); $form.AcceptButton = $ok; $form.CancelButton = $no
    $ok.add_Click({ if ($box.Text -and (-not $id -or $id.Text)) { $form.DialogResult = 'OK' } else { [Media.SystemSounds]::Beep.Play() } })
    $timer = New-Object Windows.Forms.Timer -Property @{ Interval = $seconds * 1000 }
    $timer.add_Tick({ $form.DialogResult = 'Abort' }); $timer.Start()
    try {
        $r = $form.ShowDialog()
        if ($r -eq 'Abort') { Stop-Relay 'INPUT_TIMEOUT' }
        if ($r -ne 'OK') { Stop-Relay 'CANCELLED' }
        if ($id) { $id.Text } else { '' }
        $box.Text
    } finally { $timer.Dispose(); $form.Dispose() }
}
function Read-Value($config, [string]$item, $spec) {
    $pair = [bool](Get-Field $spec 'user')
    $method = Get-InputMethod
    if ($method -eq 'window') {
        $seconds = Get-Field $config 'inputTimeoutSeconds'; if (-not $seconds) { $seconds = 300 }
        $v = @(Read-Window $config.title $item $pair $seconds)
    } elseif ($method -eq 'terminal') {
        $user = ''; if ($pair) { $user = Read-Hidden "$item ID" }
        $v = @($user, (Read-Hidden "$item secret"))
    } else {
        $v = @(Get-FromEnvironment $spec)
        if ($v.Count -ne 2) { Stop-Relay 'NO_INPUT_METHOD' }
    }
    if (-not $v[1] -or ($pair -and -not $v[0])) { Stop-Relay 'VALUE_EMPTY' }
    $v
}
function Find-Value([string]$data, [string]$name) {
    # $data 는 바이트를 한 글자씩 옮긴 Latin-1 문자열이다. 다른 줄의 인코딩과 줄 끝을 건드리지 않는다.
    $m = [regex]::Matches($data, '(?m)^(?:\xEF\xBB\xBF)?[ \t]*(?:export[ \t]+)?' + $name + '[ \t]*=([^\r\n]*)')
    if ($m.Count -ne 1) { Stop-Relay 'ITEM_NOT_UNIQUE' }
    $g = $m[0].Groups[1]; $raw = $g.Value.Trim(' ', "`t"); $q = ''
    if ($raw) { $q = $raw.Substring(0, 1) }
    if ($raw.Length -ge 2 -and $q -in '"', "'" -and $raw.EndsWith($q)) {
        $value = $raw.Substring(1, $raw.Length - 2)
        if ($value.Contains($q) -or ($q -eq '"' -and $value -match '[\\$]')) { Stop-Relay 'VALUE_AMBIGUOUS' }
    } elseif ($q -in '"', "'", '`' -or $raw -match '[ \t]#|\$\{') { Stop-Relay 'VALUE_AMBIGUOUS' } else { $value = $raw }
    if (-not $value) { Stop-Relay 'VALUE_EMPTY' }
    try { $text = $utf8.GetString($latin1.GetBytes($value)) } catch { Stop-Relay 'SOURCE_NOT_UTF8' }
    [pscustomobject]@{ Start = $g.Index; Length = $g.Length; Value = $text }
}
function ConvertTo-Argument([string]$s) {
    # 5.1 의 ProcessStartInfo 에는 ArgumentList 가 없어 Windows 규칙대로 따옴표를 붙인다.
    if ($s -and $s -notmatch '[\s"]') { return $s }
    '"' + (($s -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"'
}
function Start-App($config, [string]$app, [bool]$quiet) {
    if ($app -cnotin (Get-Names $config.apps)) { Stop-Relay 'APP_NOT_APPROVED' }
    $a = Get-Field $config.apps $app
    $file = Get-Full $a.file
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { Stop-Relay 'APP_MISSING' }
    $start = New-Object Diagnostics.ProcessStartInfo $file
    $start.UseShellExecute = $false
    $cwd = Get-Field $a 'cwd'; if (-not $cwd) { $cwd = '.' }
    $start.WorkingDirectory = Get-Full $cwd
    $start.Arguments = @(Get-Field $a 'args' | ForEach-Object { ConvertTo-Argument $_ }) -join ' '
    foreach ($item in $a.items) {
        if ($item -cnotin (Get-Names $config.items)) { Stop-Relay 'ITEM_NOT_APPROVED' }
        $spec = Get-Field $config.items $item
        $stored = $null; $failure = $null
        try { $stored = [RelayStore]::Read("$store/$item") } catch { $failure = $_ }
        if ($null -ne $stored) { $v = @(Unpack-Value $stored) }
        else {
            $v = @(); if ((Get-InputMethod) -eq 'environment') { $v = @(Get-FromEnvironment $spec) }
            if ($v.Count -ne 2) { if ($failure) { throw $failure }; Stop-Relay "NOT_REGISTERED $item" }
            # 앱의 표준 출력과 섞이지 않게 표준 오류로 알린다.
            if ($failure) { [Console]::Error.WriteLine("NOTE STORE_UNAVAILABLE USING_ENVIRONMENT $item") }
        }
        $start.EnvironmentVariables[$spec.secret] = $v[1]
        if (Get-Field $spec 'user') { $start.EnvironmentVariables[$spec.user] = $v[0] }
    }
    if ($quiet) {   # 확인 명령의 출력에는 값이 섞일 수 있어 버린다.
        $start.RedirectStandardInput = $true; $start.RedirectStandardOutput = $true; $start.RedirectStandardError = $true; $start.CreateNoWindow = $true
    }
    $p = [Diagnostics.Process]::Start($start)
    if ($quiet) {
        $p.StandardInput.Close(); $null = $p.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null); $null = $p.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        if (-not $p.WaitForExit(60000)) { $p.Kill(); return 1 }
    } else { $p.WaitForExit() }
    $p.ExitCode
}
function Save-Value([string]$item, $v) {
    $text = Pack-Value $v[0] $v[1]
    [RelayStore]::Write("$store/$item", $text)
    if ([RelayStore]::Read("$store/$item") -cne $text) { Stop-Relay 'STORE_CHECK_FAILED' }
}
function Test-Item($config, [string]$item) {
    # 결과 줄은 바로 출력하고 통과 여부는 $script:passed 에 둔다.
    $app = Get-Field (Get-Field $config.items $item) 'check'
    $script:passed = -not $app
    if (-not $app) { return }
    try { $script:passed = (Start-App $config $app $true) -eq 0 }
    catch { $script:passed = $false; if ($_.Exception.Message -cmatch '^RELAY:(.+)$') { "CHECK $($Matches[1])"; return } }
    if ($script:passed) { 'CHECK PASSED' } else { 'CHECK FAILED' }
}
function Update-Source([string]$path, [string]$old, [string]$new) {
    # 접근 권한이 유지되도록 같은 파일에 덮어쓴다. 그사이 바뀐 파일은 건드리지 않는다.
    $f = [IO.File]::Open($path, 'Open', 'ReadWrite', 'Read')
    try {
        $now = New-Object IO.MemoryStream; $f.CopyTo($now)
        if ($latin1.GetString($now.ToArray()) -cne $old) { Stop-Relay 'SOURCE_CHANGED' }
        $bytes = $latin1.GetBytes($new); $f.Position = 0; $f.Write($bytes, 0, $bytes.Length); $f.SetLength($bytes.Length); $f.Flush($true)
    } finally { $f.Dispose() }
    if ($latin1.GetString([IO.File]::ReadAllBytes($path)) -cne $new) { Stop-Relay 'SOURCE_CHECK_FAILED' }
}
function Import-Item($config, [string]$item, $spec) {
    $path = Get-Field $spec 'source'
    if (-not $path -or -not (Test-Path -LiteralPath (Get-Full $path) -PathType Leaf)) { Stop-Relay 'SOURCE_MISSING' }
    $source = Get-Full $path
    $data = $latin1.GetString([IO.File]::ReadAllBytes($source))
    $found = @(); if (Get-Field $spec 'user') { $found += Find-Value $data $spec.user }
    $found += Find-Value $data $spec.secret
    $user = ''; if ($found.Count -eq 2) { $user = $found[0].Value }
    $v = @($user, $found[-1].Value)
    $stored = [RelayStore]::Read("$store/$item")
    if ($null -ne $stored) { $old = @(Unpack-Value $stored); if ($old[0] -cne $v[0] -or $old[1] -cne $v[1]) { Stop-Relay 'STORED_VALUE_DIFFERS' } }
    [IO.File]::Open($source, 'Open', 'ReadWrite', 'Read').Dispose()   # 비울 수 없는 파일이면 저장하기 전에 멈춘다.
    Save-Value $item $v
    "REGISTERED $item"
    # 뒤쪽 값부터 비운다. 모듈 로깅에 값이 남지 않도록 파이프라인으로 정렬하지 않는다.
    if ($found.Count -eq 2 -and $found[0].Start -lt $found[1].Start) { $found = @($found[1], $found[0]) }
    $cleared = $data
    foreach ($x in $found) { $cleared = $cleared.Remove($x.Start, $x.Length) }
    # 파일에서 값을 읽는 앱이 통과하지 않도록 비운 상태로 확인하고, 실패하거나 중단되면 되돌린다.
    Update-Source $source $data $cleared
    $script:passed = $false
    $note = 'NOTE SOURCE_LEFT_CLEARED'
    try { Test-Item $config $item }
    finally { if (-not $script:passed) { try { Update-Source $source $cleared $data; $note = 'NOTE SOURCE_UNCHANGED' } catch { } } }
    if (-not $script:passed) { $note; $script:exit = 1; return }
    'SOURCE_CLEARED'
    if ($cleared.Contains($latin1.GetString($utf8.GetBytes($v[1])))) { 'TRACE SOURCE_OTHER_LINE' }
    'NOTE TRACES_NOT_CHECKED'
    'NOTE ROTATE_RECOMMENDED'
}

$script:exit = 0
try {
    if ($args.Count -ne 2 -or $args[0] -cnotin 'register', 'replace', 'import', 'run', 'status', 'remove', 'traces') { Stop-Relay 'USAGE' }
    $command, $name = $args
    $config = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'relay.config.json')) | ConvertFrom-Json
    foreach ($n in @($config.service) + (Get-Names $config.items) + (Get-Names $config.apps)) { if ($n -cnotmatch '\A[A-Za-z0-9][A-Za-z0-9._-]*\z') { Stop-Relay 'CONFIG_INVALID' } }
    foreach ($s in $config.items.PSObject.Properties) {
        $envs = @(Get-Field $s.Value 'secret'); if (Get-Field $s.Value 'user') { $envs += $s.Value.user }
        foreach ($e in $envs) { if ($e -cnotmatch '\A[A-Za-z_][A-Za-z0-9_]*\z') { Stop-Relay 'CONFIG_INVALID' } }
    }
    $store = "secret-relay/$($config.service)"
    if ($command -ceq 'run') { $script:exit = Start-App $config $name $false }
    else {
        if ($name -cnotin (Get-Names $config.items)) { Stop-Relay 'ITEM_NOT_APPROVED' }
        $spec = Get-Field $config.items $name
        switch -CaseSensitive ($command) {
            'status' { if ($null -ne [RelayStore]::Read("$store/$name")) { "REGISTERED $name" } else { "NOT_REGISTERED $name" } }
            'remove' { if ([RelayStore]::Delete("$store/$name")) { "REMOVED $name" } else { "NOT_REGISTERED $name" } }
            'traces' { Stop-Relay 'PYTHON_REQUIRED' }
            'import' { Import-Item $config $name $spec }
            default {
                if ($command -ceq 'register' -and $null -ne [RelayStore]::Read("$store/$name")) { Stop-Relay 'ALREADY_REGISTERED' }
                Save-Value $name @(Read-Value $config $name $spec)
                "REGISTERED $name"
                Test-Item $config $name
                if (-not $script:passed) { $script:exit = 1 }
            }
        }
    }
} catch {
    # 오류 원문에는 경로나 값이 섞일 수 있어 분류만 내보낸다.
    if ($_.Exception.Message -cmatch '^RELAY:(.+)$') { "REJECTED $($Matches[1])" }
    else { $b = $_.Exception.GetBaseException(); $n = ''; if ($b -is [ComponentModel.Win32Exception]) { $n = " $($b.NativeErrorCode)" }; "FAILED $($b.GetType().Name)$n" }
    $script:exit = 125
}
exit $script:exit

#Requires -Version 5.1
# 전역 docs-canon 설치: Claude Code 원본 + Codex 읽기 어댑터. 이전 항목은 삭제하지 않고 백업한다.
param(
    [switch]$EnableGlobalRules,
    [switch]$Doctor,
    [switch]$InstallTools,
    [string]$Project,
    [string]$ProfileRoot = [Environment]::GetFolderPath('UserProfile')
)
$ErrorActionPreference = 'Stop'
$useKorean = (Get-UICulture).TwoLetterISOLanguageName -eq 'ko'
function Get-InstallMessage([string]$Korean, [string]$English) {
    if ($useKorean) { return $Korean }
    return $English
}

$source = (Resolve-Path -LiteralPath $PSScriptRoot).Path
if ($Doctor -and ($InstallTools -or $EnableGlobalRules)) {
    throw (Get-InstallMessage '-Doctor는 설치나 지침 변경과 함께 사용할 수 없습니다.' '-Doctor cannot be combined with installation or global rule changes.')
}
foreach ($name in 'SKILL.md', 'scripts\doctor.py', 'scripts\check_docs.py', 'scripts\board_chat.py', 'scripts\claude_statusline.py', 'scripts\board_chat.html', 'scripts\test_board_chat.py', 'scripts\init_project.py', 'scripts\test_init_project.py', 'scripts\board_lock.py', 'scripts\board_flow.py', 'scripts\board_flow.html', 'scripts\test_board_flow.py', 'scripts\board_queue.py', 'scripts\queue_cli.py', 'scripts\queue_store.py', 'scripts\board_queue.html', 'scripts\test_board_queue.py', 'scripts\skill_intake.py', 'scripts\test_skill_intake.py', 'scripts\skill_review.py', 'scripts\test_skill_review.py', 'references\office.md', 'references\office\office-accounting.md', 'references\office\office-general.md', 'references\office\office-legal.md', 'references\office\office-medical.md', 'references\office\office-reporting.md') {
    $file = Get-Item -LiteralPath (Join-Path $source $name) -ErrorAction SilentlyContinue
    if (-not $file -or $file.PSIsContainer -or -not $file.Length) {
        throw (Get-InstallMessage "스킬 패키지가 불완전합니다. 누락 파일 — $name" "Incomplete skill package. Missing file — $name")
    }
}

$profilePath = [IO.Path]::GetFullPath($ProfileRoot).TrimEnd('\')
if (-not (Test-Path -LiteralPath $profilePath -PathType Container)) {
    throw (Get-InstallMessage "사용자 프로필 폴더가 없습니다: $profilePath" "Profile folder not found — $profilePath")
}
$target = Join-Path $profilePath '.claude\skills\docs-canon'
$codex = Join-Path $profilePath '.agents\skills\docs-canon'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupRoot = Join-Path $profilePath ".docs-canon-backups\$stamp"

function Invoke-DocsPython([string]$exe, [string[]]$arguments) {
    # 런처의 암묵적 다운로드를 막고 호출자의 프로세스 설정을 복원한다.
    $autoInstall = $env:PYTHON_MANAGER_AUTOMATIC_INSTALL
    $allowInstall = $env:PYLAUNCHER_ALLOW_INSTALL
    $alwaysInstall = $env:PYLAUNCHER_ALWAYS_INSTALL
    try {
        $env:PYTHON_MANAGER_AUTOMATIC_INSTALL = 'false'
        $env:PYLAUNCHER_ALLOW_INSTALL = $null
        $env:PYLAUNCHER_ALWAYS_INSTALL = $null
        & $exe @arguments
    } finally {
        $env:PYTHON_MANAGER_AUTOMATIC_INSTALL = $autoInstall
        $env:PYLAUNCHER_ALLOW_INSTALL = $allowInstall
        $env:PYLAUNCHER_ALWAYS_INSTALL = $alwaysInstall
    }
}

function Find-DocsPython {
    foreach ($name in 'python.exe', 'py.exe', 'python3.exe') {
        $prefix = @()
        if ($name -eq 'py.exe') { $prefix = @('-3') }
        foreach ($cmd in @(Get-Command -Name $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            # Windows의 Microsoft Store 연결용 실행 별칭은 열지 않는다.
            if ($cmd.Source -like '*\Microsoft\WindowsApps\python*.exe' -and
                (Get-Item -LiteralPath $cmd.Source -Force).Length -eq 0) { continue }
            try {
                $probe = $prefix + @('-I','-B','-S','-c','import sys; print(int(sys.version_info >= (3,11)))')
                $version = Invoke-DocsPython $cmd.Source $probe 2>$null
                if ($LASTEXITCODE -eq 0 -and "$version" -eq '1') {
                    return [PSCustomObject]@{ Path = $cmd.Source; Prefix = $prefix }
                }
            } catch { continue }
        }
    }
}

function Invoke-DocsDoctor([string]$folder, [string[]]$options) {
    $prefix = $python.Prefix
    $mark = if ($options -contains '--preflight') { '[docs-canon:preflight]' } else { '[docs-canon:ready]' }
    $encoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        $arguments = $prefix + @('-I','-B','-S','-X','utf8',(Join-Path $folder 'scripts\doctor.py'),'--profile',$profilePath) + $projectArgs + $options
        $output = @(Invoke-DocsPython $python.Path $arguments)
        $code = $LASTEXITCODE
    } finally {
        [Console]::OutputEncoding = $encoding
    }
    $output | ForEach-Object { Write-Host $_ }
    if ($code -ne 0 -or -not $output.Count -or -not $output[-1].StartsWith($mark)) {
        throw (Get-InstallMessage 'docs-canon 검증 실패 또는 완료 신호 누락. 패키지와 위의 오류를 확인하세요.' 'Verification failed or the completion marker is missing. Check the package and errors above.')
    }
}

$projectArgs = @()
if ($Project) {
    if (-not (Test-Path -LiteralPath $Project -PathType Container)) { throw (Get-InstallMessage '프로젝트 폴더가 없습니다.' 'Project folder not found.') }
    $projectArgs = @('--project', (Resolve-Path -LiteralPath $Project).Path)
}
$python = Find-DocsPython
$missing = @()
if (-not $python) { $missing += 'Python.Python.3.15' }
if (-not (Get-Command git.exe -CommandType Application -ErrorAction SilentlyContinue)) { $missing += 'Git.Git' }
if ($missing.Count) {
    Write-Host (Get-InstallMessage 'Python 3.11 이상과 Git이 필요합니다. 아래에서 누락된 도구를 설치하고 새 터미널에서 재실행하세요.' 'Python 3.11+ and Git are required. Install the missing tools below and retry in a new terminal.')
    foreach ($id in $missing) { Write-Host "winget install --exact --id $id --source winget" }
    if ($InstallTools) {
        if (-not (Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue)) {
            throw (Get-InstallMessage 'WinGet이 없습니다. python.org 또는 git-scm.com의 설치본을 사용하세요.' 'WinGet is unavailable. Use the installer from python.org or git-scm.com.')
        }
        foreach ($id in $missing) {
            & winget.exe install --exact --id $id --source winget
            if ($LASTEXITCODE -ne 0) { throw (Get-InstallMessage "$id 설치가 완료되지 않았습니다." "Installation of $id did not finish.") }
        }
        $python = Find-DocsPython
    } elseif (-not $Doctor) {
        throw (Get-InstallMessage '도구 설치를 원하면 -InstallTools를 지정하세요. 스킬 설치를 중단합니다.' 'Specify -InstallTools to install missing tools. Skill installation stopped.')
    }
    if (-not $python -or ($InstallTools -and -not (Get-Command git.exe -CommandType Application -ErrorAction SilentlyContinue))) {
        throw (Get-InstallMessage '도구 설치와 PATH를 확인하고 새 터미널에서 다시 실행하세요.' 'Check the tools and PATH, then retry in a new terminal.')
    }
}
Write-Host (Get-InstallMessage "선택한 Python — $($python.Path) $($python.Prefix)" "Selected Python — $($python.Path) $($python.Prefix)")
if ($Doctor) {
    $options = @()
    if ($source -ieq $target) { $options = @('--adapter', $codex) }
    Invoke-DocsDoctor $source $options
    return
}
Invoke-DocsDoctor $source @('--preflight')

function New-BackupPath([string]$path) {
    $resolvedPath = [IO.Path]::GetFullPath($path)
    if (-not $resolvedPath.StartsWith($profilePath + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw (Get-InstallMessage "프로필 밖의 항목은 이동하지 않습니다: $resolvedPath" "Cannot move items outside the profile — $resolvedPath")
    }
    $relativePath = $resolvedPath.Substring($profilePath.Length + 1)
    $backup = Join-Path $backupRoot $relativePath
    $i = 0
    while (Exists-Path $backup) {
        $i++
        $backup = (Join-Path $backupRoot $relativePath) + "-$i"
    }
    Ensure-Parent $backup
    return $backup
}

function Exists-Path([string]$path) {
    return $null -ne (Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue)
}
function Backup-Existing([string]$path) {
    $backup = New-BackupPath $path
    Move-Item -LiteralPath $path -Destination $backup -ErrorAction Stop
    Write-Host (Get-InstallMessage "기존 항목 보존: $backup" "Previous item saved at $backup")
}
function Ensure-Parent([string]$path) {
    $parent = Split-Path -Parent $path
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
}
function Get-SkillFileHash([string]$path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $stream = [IO.File]::OpenRead($path)
        try { return [Convert]::ToBase64String($sha.ComputeHash($stream)) }
        finally { $stream.Dispose() }
    } finally { $sha.Dispose() }
}
function Same-Directory([string]$a, [string]$b) {
    if (-not (Test-Path -LiteralPath $b -PathType Container)) { return $false }
    $x = @(Get-SkillFiles $a | ForEach-Object {
        [PSCustomObject]@{ Relative = $_.FullName.Substring($a.Length); Hash = (Get-SkillFileHash $_.FullName) }
    } | Sort-Object Relative)
    $y = @(Get-SkillFiles $b | ForEach-Object {
        [PSCustomObject]@{ Relative = $_.FullName.Substring($b.Length); Hash = (Get-SkillFileHash $_.FullName) }
    } | Sort-Object Relative)
    if ($x.Count -ne $y.Count) { return $false }
    for ($i=0; $i -lt $x.Count; $i++) {
        if ($x[$i].Relative -cne $y[$i].Relative -or $x[$i].Hash -ne $y[$i].Hash) { return $false }
    }
    return $true
}
function Get-SkillFiles([string]$path) {
    Get-ChildItem -LiteralPath $path -File -Recurse | Where-Object {
        $_.FullName -notmatch '[\\/]__pycache__[\\/]|\.py[co]$'
    }
}
Ensure-Parent $target
Ensure-Parent $codex

if ($source.TrimEnd('\') -ine $target.TrimEnd('\')) {
    if ((Exists-Path $target) -and (Same-Directory $source $target)) {
        Write-Host (Get-InstallMessage "스킬 원본과 설치본 일치 (재설치 생략): $target" "Skill already up to date — $target")
    } else {
        if (Exists-Path $target) { Backup-Existing $target }
        foreach ($file in (Get-SkillFiles $source)) {
            $destination = Join-Path $target $file.FullName.Substring($source.Length + 1)
            Ensure-Parent $destination
            Copy-Item -LiteralPath $file.FullName -Destination $destination -ErrorAction Stop
        }
        Write-Host (Get-InstallMessage "스킬 전역 설치: $target" "Skill installed globally at $target")
    }
} else {
    Write-Host (Get-InstallMessage "이미 전역 원본에서 실행 중: $target" "Already running from the global installation at $target")
}

$adapterSkill = @"
---
name: docs-canon
description: 저장소 작업을 착수·재개·완료·보류하며 TODO·PENDING·완료 이력·작업 카드의 상태를 기록하거나, README·AGENTS·STATUS·설계·검증 문서 정본을 고칠 때 사용한다. docs-canon -init, sync/check/init/doctor, 칸반 전용 AI 대화와 사용자가 지정한 에이전트 간 구현·검토 연계에도 적용한다. 회계 대사·보고서·법률 문서·의료 기록 등 사무 업무의 다단계 작성·대조·검토·승인 추적과 업무별 스킬 탐색·연결에도 적용한다. 추적이 필요 없는 단발성 질문과 단순 변환은 제외한다.
---

# docs-canon 진입점

작업 전에 '$target\SKILL.md'를 끝까지 읽고 적용한다.
상세 참조는 원본 폴더를 기준으로 해석한다. 원본이 없으면 설치 경로 문제를 알리고 중단한다.
이 폴더의 scripts/check_docs.py는 원본 검사기로 전달한다. 상세 정책은 원본에서만 수정한다.
"@
$pythonPath = (Join-Path $target 'scripts\check_docs.py') | ConvertTo-Json -Compress
$adapterChecker = "import runpy`nrunpy.run_path($pythonPath, run_name='__main__')`n"
$adapterFiles = @{
    'SKILL.md' = $adapterSkill
    'scripts\check_docs.py' = $adapterChecker
}
$matchesAdapter = (Exists-Path $codex)
if ($matchesAdapter) {
    $existingAdapter = Get-Item -LiteralPath $codex -Force
    $matchesAdapter = ($existingAdapter.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0
    foreach ($name in $adapterFiles.Keys) {
        $adapterPath = Join-Path $codex $name
        if (-not (Test-Path -LiteralPath $adapterPath -PathType Leaf) -or
            [IO.File]::ReadAllText($adapterPath) -cne $adapterFiles[$name]) {
            $matchesAdapter = $false
        }
    }
    if (@(Get-ChildItem -LiteralPath $codex -File -Recurse).Count -ne $adapterFiles.Count) {
        $matchesAdapter = $false
    }
}
if ($matchesAdapter) {
    Write-Host (Get-InstallMessage "Codex 어댑터 변경 없음: $codex" "Codex adapter unchanged — $codex")
} else {
    if (Exists-Path $codex) {
        $adapterBackup = New-BackupPath $codex
        Move-Item -LiteralPath $codex -Destination $adapterBackup -ErrorAction Stop
        Write-Host (Get-InstallMessage "기존 어댑터 보존: $adapterBackup" "Previous adapter saved at $adapterBackup")
        # 정본을 가리키는 기존 정션만 새 어댑터에 그대로 옮긴다.
        if (($existingAdapter.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) {
            foreach ($part in 'references', 'assets') {
                $path = Join-Path $adapterBackup $part
                $link = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
                if ($link.LinkType -eq 'Junction' -and @($link.Target)[0] -eq (Join-Path $target $part)) {
                    $destination = Join-Path $codex $part
                    Ensure-Parent $destination
                    [IO.Directory]::Move($path, $destination)
                }
            }
        }
    }
    foreach ($name in $adapterFiles.Keys) {
        $adapterPath = Join-Path $codex $name
        Ensure-Parent $adapterPath
        [IO.File]::WriteAllText($adapterPath, $adapterFiles[$name], [Text.UTF8Encoding]::new($false))
    }
    Write-Host (Get-InstallMessage "Codex 어댑터 설치: $codex -> $target" "Codex adapter installed — $codex -> $target")
}

Write-Host (Get-InstallMessage '스킬 파일 배치 완료. 설치한 문서 검사기와 회귀 시험을 확인합니다.' 'Skill files installed. Checking the document checker and running regression tests.')
Invoke-DocsDoctor $target @('--adapter', $codex)

if ($EnableGlobalRules) {
    $start = '<!-- docs-canon:global:start -->'
    $end = '<!-- docs-canon:global:end -->'
    $line = [Environment]::NewLine
    $block = @(
        $start,
        '저장소나 지정된 사무 업무 폴더에서 작업을 착수·재개·완료·보류하거나 TODO·PENDING·완료 이력·정본 문서를 고칠 때 설치된 `docs-canon` 스킬을 따른다.',
        '로컬 프로젝트 작업 착수·재개 시 TODO가 없어도 docs-canon의 scripts/check_docs.py에 프로젝트 루트와 --board ensure를 주어 칸반을 열고 주소를 알린다. 같은 세션에서도 새 변경 작업마다 이를 실행해 꺼진 보드를 다시 켜고, 중단된 일괄 작업은 자동 재개하지 않는다. 개발·사무 업무의 착수와 재개 시 docs-canon의 스킬 탐색 절차로 로컬 후보를 찾고, 부족하면 공식 사이트와 공개 커뮤니티에서 후보를 찾는다. 환경 구축과 스킬 설치·갱신은 docs-canon의 설치 보안 규칙을 따른다. 공식 저장소·공식 배포 도메인만 허용하며, 사용자가 지정한 두 SkillBook의 본인 게시 버전만 출처 예외로 둔다. 외부 스크립트는 실행 전에 검토하고 제공된 체크섬과 디지털 서명을 각각 검증한다. 의심스러운 설치 명령을 실행했다면 즉시 중단하고 영향받은 세션 폐기와 인증정보 교체 절차를 따른다. 검토한 스킬만 해당 업무와 단계에 연결한다. 남은 공백만 보완하거나 신설한다. 문서 작성·수정에는 humanize를 기본 적용하고 원문·수치·인용과 지정 양식을 보존한다. 사용자가 지정한 새 사무 폴더는 일반 초기화에 앞서 --init --office <유형> --board ensure로 준비하고 원문·식별정보를 외부 검색에 쓰지 않는다. 기존 탭을 재사용하며 원격·CI·조회 전용·명시적 비활성화는 제외한다. docs-canon -init 요청은 --init --board ensure로 처리한다. 초기화 시 현재 에이전트가 구현과 문서를 대조해 상태와 근거 있는 작업 후보를 기록한다. 사용자가 구현·검토 연계를 지정한 경우 docs-canon의 자동 검토 절차에 따라 구현·자체 검증 후 --handoff로 검토 의견을 받아 대조하고 반영 결과를 알린다.',
        '착수와 완료 전에 검사기의 --translations 첫 줄에서 작성 언어를 확인한다. 사용자가 지정한 언어와 필수 양식을 우선하고, 프로젝트에서 선택한 새 문서 언어가 없으면 시스템 표시 언어를 따른다. 화면이나 기존 원문 언어로 결정하지 않는다. 새 문서·작업명·다음 행동·완료 이력도 같은 기준으로 작성하고 변경 문구를 --changed --strict-warnings로 확인한다. 번역은 관리 요청이 있는 언어만 원본을 보존하며 갱신한다. 같은 프로젝트의 칸반이 열려 있으면 해당 탭을 유지하고 추가로 열지 않는다.',
        '프로젝트의 더 엄격한 규칙이 우선이며, 이 지침은 삭제·커밋·푸시·배포 권한을 새로 부여하지 않는다.',
        $end
    ) -join $line

    function Set-RuleBlock([string]$path) {
        Ensure-Parent $path
        $old = ''
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $old = [IO.File]::ReadAllText($path)
        }
        $a = $old.IndexOf($start, [StringComparison]::Ordinal)
        $b = $old.IndexOf($end, [StringComparison]::Ordinal)
        if ((($a -ge 0) -xor ($b -ge 0)) -or ($a -ge 0 -and $b -lt $a) -or
            $old.LastIndexOf($start, [StringComparison]::Ordinal) -ne $a -or
            $old.LastIndexOf($end, [StringComparison]::Ordinal) -ne $b) {
            throw (Get-InstallMessage "전역 지침 마커가 불완전하여 수정하지 않습니다: $path" "Incomplete global rule markers. File unchanged — $path")
        }
        if ($a -ge 0) {
            $updated = $old.Substring(0, $a) + $block + $old.Substring($b + $end.Length)
        } elseif ([string]::IsNullOrWhiteSpace($old)) {
            $updated = $block + $line
        } else {
            $updated = $old.TrimEnd("`r", "`n") + $line + $line + $block + $line
        }
        if ($old -ceq $updated) {
            Write-Host (Get-InstallMessage "전역 지침 변경 없음: $path" "Global rules unchanged — $path")
            return
        }
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $backup = New-BackupPath $path
            Copy-Item -LiteralPath $path -Destination $backup -ErrorAction Stop
            Write-Host (Get-InstallMessage "전역 지침 백업: $backup" "Global rules backed up at $backup")
        }
        [IO.File]::WriteAllText($path, $updated, [Text.UTF8Encoding]::new($false))
        Write-Host (Get-InstallMessage "전역 지침 적용: $path" "Global rules updated — $path")
    }

    Set-RuleBlock (Join-Path $profilePath '.claude\CLAUDE.md')
    Set-RuleBlock (Join-Path $profilePath '.codex\AGENTS.md')
    Set-RuleBlock (Join-Path $profilePath '.gemini\GEMINI.md')
}

Write-Host (Get-InstallMessage '설치 완료. 새 Claude Code / Codex / Gemini 세션에서 docs-canon 스킬을 확인하세요.' 'Installation complete. Check docs-canon in a new Claude Code, Codex or Gemini session.')

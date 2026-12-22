param([switch]$Install, [string]$Project, [switch]$Run)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
foreach ($python in @('py','python','python3')) {
    foreach ($app in (Get-Command $python -All -CommandType Application -ErrorAction SilentlyContinue)) {
        & $app.Source -ISB -c 'import sys; sys.exit(sys.version_info < (3,11))' 2>$null
        if ($LASTEXITCODE -eq 0) {
            $opts=@('-B','-X','utf8','00 工作台/系统配置/start.py')
            if (!$Project -and !$Run) { $opts=@('-B','-X','utf8','00 工作台/系统配置/rae.py','setup') }
            if ($Project) { $opts+=$Project }
            if ($Run) { $opts+='--run' }
            & $app.Source @opts
            exit $LASTEXITCODE
        }
    }
}
if ($Install -and (Get-Command winget -ErrorAction SilentlyContinue)) {
    winget install --exact --id Python.Python.3.12 --scope user
    Write-Host 'Reopen this window and retry.'
    exit $LASTEXITCODE
}
throw 'Install Python 3.11+ from https://www.python.org/downloads/ and retry.'

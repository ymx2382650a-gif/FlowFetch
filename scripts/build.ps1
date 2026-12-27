# Requires 64-bit Python 3.11. Everything else is restored in this project.
[CmdletBinding()]
param(
    [string]$Dependencies,
    [string]$Python,
    [switch]$Online,
    [switch]$SkipInstaller,
    [switch]$SkipTests
)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$cache=Join-Path $root '.work'
$venv=Join-Path $cache 'env'
$py=Join-Path $venv 'Scripts\python.exe'
if ($Online -and $Dependencies){throw 'Choose either -Dependencies or -Online.'}
if ($Dependencies){$Dependencies=(Resolve-Path -LiteralPath $Dependencies).Path}
if (!$Online -and !$Dependencies){
    foreach ($dir in @($root,(Split-Path $root -Parent),(Join-Path $root 'release'))){
        $kit=Join-Path $dir '拾流-1.0.0-离线构建依赖.zip'
        if(Test-Path -LiteralPath $kit -PathType Leaf){$Dependencies=$kit;break}
    }
}
if (!$Python){
    if(Get-Command 'py.exe' -ErrorAction SilentlyContinue){
        $Python=(& py.exe -3.11 -c 'import sys;print(sys.executable)')
        if($LASTEXITCODE -ne 0){throw 'Install Python 3.11 x64 or specify -Python.'}
    }else{
        $Python=(Get-Command 'python.exe').Source
    }
}
$Python=(Resolve-Path -LiteralPath $Python).Path
function Invoke-FlowBuildProcess {
    param([string]$Program,[string[]]$Parameters)
    & $Program @Parameters
    if ($LASTEXITCODE -ne 0){throw "Command failed with code $LASTEXITCODE. $Program $Parameters"}
}
$keys=@('PYTHONUTF8','PYTHONPATH','TEMP','TMP','PIP_CACHE_DIR','PIP_DISABLE_PIP_VERSION_CHECK','PIP_CONFIG_FILE','PYINSTALLER_CONFIG_DIR','QT_QPA_PLATFORM')
$old=@{}
foreach($k in $keys){$old[$k]=[Environment]::GetEnvironmentVariable($k,'Process')}
Push-Location -LiteralPath $root
try{
    foreach ($child in @('tmp','logs','wheels','downloads')){
        New-Item -ItemType Directory -Path (Join-Path $cache $child) -Force |Out-Null
    }
    $env:PYTHONUTF8='1'
    $env:PYTHONPATH=$root
    $env:TEMP=Join-Path $cache 'tmp'
    $env:TMP=$env:TEMP
    $env:PIP_CACHE_DIR=Join-Path $cache 'pip-cache'
    $env:PYINSTALLER_CONFIG_DIR=Join-Path $cache 'pyinstaller'
    $env:PIP_DISABLE_PIP_VERSION_CHECK='1'
    $env:PIP_CONFIG_FILE='NUL'
    # Tests run in an isolated Qt display and never need a visible desktop.
    $env:QT_QPA_PLATFORM='offscreen'
    $bootstrap=@('scripts\bootstrap.py')
    if ($Online){$bootstrap+='--download-wheels'}
    elseif($Dependencies){$bootstrap+=@('--archive',$Dependencies)}
    Invoke-FlowBuildProcess $Python $bootstrap
    if (!(Test-Path -LiteralPath $py)){
        Invoke-FlowBuildProcess $Python @('-m','venv',$venv)
    }
    $install=@('-m','pip','install','--no-index','--only-binary=:all:','--find-links','.work\wheels')
    Invoke-FlowBuildProcess $py ($install+@('pip==26.3.1','setuptools==84.2.1','wheel==0.48.0','packaging==26.4'))
    Invoke-FlowBuildProcess $py ($install+@('-r','requirements.lock'))
    Invoke-FlowBuildProcess $py @('-m','pip','check')
    if ($Online){Invoke-FlowBuildProcess $py @('scripts\bootstrap.py','--download-runtime')}
    if (!$SkipTests){Invoke-FlowBuildProcess $py @('-m','pytest','tests','-q','--tb=short')}
    Invoke-FlowBuildProcess $py @('-m','PyInstaller','--noconfirm','--distpath','.work\dist','--workpath','.work\build','FlowFetch.spec')
    Invoke-FlowBuildProcess $py @('scripts\stage.py')
    Write-Host "Portable app ready in $cache\dist\FlowFetch"
    if (!$SkipInstaller) {
        Invoke-FlowBuildProcess $py @('scripts\installer.py')
        Write-Host "Installer ready at $cache\FlowFetch-Setup-x64.exe"
    }
}finally{
    Pop-Location
    foreach($k in $keys){[Environment]::SetEnvironmentVariable($k,$old[$k],'Process')}
}

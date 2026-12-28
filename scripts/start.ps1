<#
.SYNOPSIS
    研数盾（research-data-guard）一键启动脚本：MySQL 检查 + 后端(8000) + 前端(5173)。

.DESCRIPTION
    幂等启动：端口已监听则跳过，不产生重复进程；启动后轮询就绪再打开浏览器。
    日志：backend/backend.log（stdout）、backend/backend.err.log（stderr）、frontend/dev.log。

.PARAMETER Demo
    在本机独立端口 13306 首次初始化演示数据库，后续自动复用。

.PARAMETER NoBrowser
    指定后不自动打开浏览器（服务器/远程桌面场景用）。

.EXAMPLE
    .\scripts\start.ps1
    .\scripts\start.ps1 -NoBrowser
#>
param(
    [switch]$Demo,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
# 关闭 Invoke-WebRequest 的进度条输出，保持控制台信息整洁
$ProgressPreference = 'SilentlyContinue'

# Windows PowerShell 5.1 兼容：其环境变量字典大小写不敏感。若环境中同时存在仅大小写不同的
# 同名变量（如 HTTPS_PROXY 与 https_proxy，常见于装了代理工具/Git Bash 的机器），
# Start-Process 会抛「已添加项。字典中的关键字…」导致子进程拉不起来。此处先清掉小写重复项，
# 仅作用于当前进程（不改系统设置），本地开发连 localhost 无需代理。
foreach ($dupEnvName in @('https_proxy', 'http_proxy', 'no_proxy', 'all_proxy')) {
    [System.Environment]::SetEnvironmentVariable($dupEnvName, $null, 'Process')
}

# ---------- 路径推导（脚本位于 <repo>/scripts/） ----------
$repoRoot    = Split-Path -Parent $PSScriptRoot
$backendDir  = Join-Path $repoRoot 'backend'
$frontendDir = Join-Path $repoRoot 'frontend'
$pythonExe   = Join-Path $backendDir '.venv312\Scripts\python.exe'
if (-not (Test-Path $pythonExe)) {
    $pythonExe = Join-Path $backendDir '.venv\Scripts\python.exe'
}
$backendOut  = Join-Path $backendDir 'backend.log'
$backendErr  = Join-Path $backendDir 'backend.err.log'
$frontendLog = Join-Path $frontendDir 'dev.log'

$backendPort  = 8000
$frontendPort = 5173
$backendHealth = "http://127.0.0.1:$backendPort/api/health"
$frontendUrl   = "http://localhost:$frontendPort/"
$frontendPage  = "http://localhost:$frontendPort/projects"
$docsUrl       = "http://127.0.0.1:$backendPort/docs"

# ---------- 工具函数 ----------
function Write-Step {
    param([string]$Message)
    Write-Host "[研数盾] $Message" -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Message)
    Write-Host "  ✔ $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "  ! $Message" -ForegroundColor Yellow
}

function Write-Err {
    param([string]$Message)
    Write-Host "  ✘ $Message" -ForegroundColor Red
}

<#
.SYNOPSIS
    判断端口是否已有进程在监听（幂等启动的核心判断）。
#>
function Test-PortListening {
    param([int]$Port)
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return [bool]$conn
}

<#
.SYNOPSIS
    轮询等待 HTTP 地址返回 2xx/3xx，超时返回 $false。
#>
function Wait-HttpReady {
    param(
        [string]$Url,
        [int]$TimeoutSec = 60
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
            if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 400) {
                return $true
            }
        } catch {
            # 服务尚未就绪，继续等待下一轮
        }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

# ---------- 0. 环境自检 ----------
Write-Step "仓库根目录：$repoRoot"
if (-not (Test-Path $backendDir)) {
    Write-Err "找不到后端目录：$backendDir"
    exit 1
}
if (-not (Test-Path $frontendDir)) {
    Write-Err "找不到前端目录：$frontendDir"
    exit 1
}
if (-not (Test-Path $pythonExe)) {
    Write-Err "找不到虚拟环境 Python：$pythonExe（请先创建 backend/.venv312 并安装依赖）"
    exit 1
}

# ---------- 1. MySQL 服务 ----------
$envFile = Join-Path $backendDir '.env'
$demoConfigured = (Test-Path $envFile) -and (Select-String -Path $envFile -Pattern '^DATABASE_URL=.*@127\.0\.0\.1:13306/research_data_guard' -Quiet)
if ($Demo -or $demoConfigured) {
    Write-Step "检查本机独立演示库（13306）..."
    if (Test-PortListening -Port 13306) {
        if (-not $demoConfigured) { throw '端口 13306 已被占用，已取消初始化。' }
    } else {
        & $pythonExe (Join-Path $PSScriptRoot 'demo_db.py')
        if ($LASTEXITCODE -ne 0) { throw '演示库启动失败。请检查 MySQL 8 安装路径及配置。' }
    }
    & $pythonExe (Join-Path $PSScriptRoot 'demo_db.py') --upgrade-reviews
    if ($LASTEXITCODE -ne 0) { throw '复核表升级失败，请检查演示库目录和 MySQL 配置。' }
} elseif ((Test-Path $envFile) -or $env:DATABASE_URL) {
    Write-Step "使用已配置的数据库，等待后端检查连接。"
} else {
    throw '缺少数据库配置。首次创建本机独立演示库请运行 .\scripts\start.ps1 -Demo，或配置 backend/.env。'
}

# ---------- 2. 后端（8000） ----------
Write-Step "检查后端端口 $backendPort ..."
if (Test-PortListening -Port $backendPort) {
    Write-Ok "端口 $backendPort 已在监听，跳过后端启动（不重复起进程）"
} else {
    Start-Process -FilePath $pythonExe `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$backendPort" `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput $backendOut `
        -RedirectStandardError $backendErr `
        -WindowStyle Hidden | Out-Null
    Write-Ok "后端进程已拉起，日志：backend/backend.log"
}

# ---------- 3. 前端（5173） ----------
Write-Step "检查前端端口 $frontendPort ..."
if (Test-PortListening -Port $frontendPort) {
    Write-Ok "端口 $frontendPort 已在监听，跳过前端启动（不重复起进程）"
} else {
    $devCmd = 'npm run dev > "' + $frontendLog + '" 2>&1'
    Start-Process -FilePath 'cmd.exe' `
        -ArgumentList '/c', $devCmd `
        -WorkingDirectory $frontendDir `
        -WindowStyle Hidden | Out-Null
    Write-Ok "前端进程已拉起，日志：frontend/dev.log"
}

# ---------- 4. 就绪等待 ----------
Write-Step "等待后端就绪：$backendHealth（最多 60 秒）"
if (Wait-HttpReady -Url $backendHealth -TimeoutSec 60) {
    Write-Ok "后端已就绪"
} else {
    Write-Err "后端或数据库 60 秒内未就绪，请检查 backend/.env 和 backend/backend.err.log"
    exit 1
}

Write-Step "等待前端就绪：$frontendUrl（最多 60 秒）"
if (Wait-HttpReady -Url $frontendUrl -TimeoutSec 60) {
    Write-Ok "前端已就绪"
} else {
    Write-Err "前端 60 秒内未就绪，请查看 frontend/dev.log"
    exit 1
}

# ---------- 5. 输出入口信息 ----------
Write-Host ''
Write-Host "`n================ 研数盾已启动 ================" -ForegroundColor Green
Write-Host "  前端地址   : $frontendPage"
Write-Host "  接口文档   : $docsUrl"
Write-Host '  演示账号   : admin / admin       （系统管理员）'
Write-Host '               alice / alice123    （编辑）'
Write-Host '               bob   / bob123      （审核员）'
Write-Host '  停止服务   : .\scripts\stop.ps1'
Write-Host '==============================================' -ForegroundColor Green
Write-Host ''

# ---------- 6. 打开浏览器 ----------
if (-not $NoBrowser) {
    Start-Process $frontendPage
    Write-Ok "已在默认浏览器打开 $frontendPage"
} else {
    Write-Warn "已指定 -NoBrowser，未自动打开浏览器"
}

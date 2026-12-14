<#
.SYNOPSIS
    研数盾（research-data-guard）停止脚本：关闭占用 8000 / 5173 监听端口的进程。

.DESCRIPTION
    仅按端口定位监听进程（后端 uvicorn / 前端 vite），不影响 MySQL 服务与其他进程。
    端口原本没有监听时给出「未在运行」提示，不报错退出。

.EXAMPLE
    .\scripts\stop.ps1
#>
param()

$ErrorActionPreference = 'Stop'

$ports = @(8000, 5173)
$serviceNames = @{
    8000 = '后端 uvicorn'
    5173 = '前端 vite'
}
$stopped = New-Object System.Collections.ArrayList

foreach ($port in $ports) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $conns) {
        Write-Host "[研数盾] 端口 $port（$($serviceNames[$port])）未在运行" -ForegroundColor DarkGray
        continue
    }
    # 同一端口可能有 IPv4/IPv6 多个监听项，按 PID 去重
    $pids = $conns | Select-Object -ExpandProperty OwningProcess | Sort-Object -Unique
    foreach ($procId in $pids) {
        if ($procId -le 0) { continue }
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        $procName = if ($proc) { $proc.ProcessName } else { 'unknown' }
        try {
            Stop-Process -Id $procId -Force -ErrorAction Stop
            Write-Host "[研数盾] 已停止端口 $port 的进程：PID $procId（$procName）" -ForegroundColor Green
            [void]$stopped.Add([pscustomobject]@{ Port = $port; Pid = $procId; Name = $procName })
        } catch {
            Write-Host "[研数盾] 停止 PID $procId 失败：$($_.Exception.Message)" -ForegroundColor Red
        }
    }
}

Write-Host ''
if ($stopped.Count -eq 0) {
    Write-Host '研数盾服务未在运行，无需停止。' -ForegroundColor Yellow
} else {
    Write-Host "`n共停止 $($stopped.Count) 个进程：" -ForegroundColor Green
    $stopped | Format-Table -AutoSize
}

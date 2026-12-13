# 研数盾数据库转储备份脚本（基于 mysqldump，含存储过程、触发器、视图与定时事件）
# 用法示例：
#   powershell -ExecutionPolicy Bypass -File .\backup_db.ps1 -User root -Password 你的密码
param(
    [string]$DbHost = "127.0.0.1",
    [int]$Port = 3306,
    [string]$User = "root",
    [string]$Password = "",
    [string]$Database = "research_data_guard",
    [string]$OutDir = ".\backups"
)

$mysqldump = Get-Command mysqldump -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $mysqldump) {
    $candidates = Get-ChildItem "C:\Program Files\MySQL" -Filter "mysqldump.exe" -Recurse -ErrorAction SilentlyContinue
    if ($candidates) { $mysqldump = $candidates[0].FullName }
}
if (-not $mysqldump) {
    Write-Error "未找到 mysqldump.exe，请将其所在目录加入 PATH 或手动指定路径。"
    exit 1
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$outFile = Join-Path $OutDir "${Database}_${ts}.sql"

$argsList = @(
    "-h", $DbHost,
    "-P", $Port,
    "-u", $User,
    "--default-character-set=utf8mb4",
    "--single-transaction",
    "--set-gtid-purged=OFF",
    "--routines",
    "--triggers",
    "--events",
    "--databases", $Database,
    "--result-file=$outFile"
)
if ($Password -ne "") {
    $env:MYSQL_PWD = $Password
}

& $mysqldump @argsList
$code = $LASTEXITCODE
Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue

if ($code -ne 0) {
    Write-Error "数据库备份失败，退出码: $code"
    exit $code
}
Write-Output "备份完成: $outFile ($( (Get-Item $outFile).Length ) bytes)"

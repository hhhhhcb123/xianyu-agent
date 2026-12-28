param(
  [int]$IntervalSec = 4,
  [string]$PythonExe = "",
  [long]$Hwnd = 0,
  [int]$MaxLoops = 0
)

# 闲鱼网页端监听（轮询循环）
# ---------------------------------------------------------------
# 为什么用 PowerShell：Edge 开着「聊天_闲鱼」时，只有 Medium 完整性的进程
# 才能通过 Windows UI Automation 读到网页内容；本机 DSH 里 Python 是 Low。
# 这个脚本在普通 PowerShell 窗口（Medium）里跑：
#   1) 调 tools/edge_dump.ps1 导出带坐标的控件树
#   2) 调 python -m src.im_web_watch 解析 → 去重 → pipeline → 写状态/数据库
# 只读页面，不会点任何按钮、不会自动发送消息。
#
# 用法（普通 PowerShell / 双击 start_web_watch.cmd）：
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools\web_watch.ps1
#   -IntervalSec 4  -PythonExe <python.exe>  -Hwnd <Edge窗口句柄，可省略>

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot

if (-not $PythonExe) {
  $cands = @()
  if ($env:XIANYU_PYTHON) { $cands += $env:XIANYU_PYTHON }
  $cands += (Join-Path $root ".venv\Scripts\python.exe")
  $cands += (Join-Path (Split-Path -Parent $root) "helppilot\.venv\Scripts\python.exe")
  foreach ($c in $cands) {
    if ($c -and (Test-Path -LiteralPath $c)) { $PythonExe = $c; break }
  }
}
if (-not $PythonExe -or -not (Test-Path -LiteralPath $PythonExe)) {
  Write-Host "[web_watch] 找不到 python.exe，请用 -PythonExe 指定"
  exit 2
}

$tmpDir = Join-Path $root ".tmp_web"
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
$treeFile = Join-Path $tmpDir "edge_latest.json"
$dumpScript = Join-Path $PSScriptRoot "edge_dump.ps1"

Set-Location -LiteralPath $root
$env:PYTHONIOENCODING = "utf-8"

Write-Host ("[web_watch] root={0} python={1} interval={2}s" -f $root, $PythonExe, $IntervalSec)
Write-Host "[web_watch] 开始监听 Edge 里的闲鱼聊天页（只读，只出 AI 建议，不会自动发送）"

$n = 0
while ($true) {
  $n++
  $stamp = Get-Date -Format "HH:mm:ss"
  $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $dumpScript, "-OutFile", $treeFile)
  if ($Hwnd -ne 0) { $argList += @("-Hwnd", [string]$Hwnd) }
  & powershell.exe @argList | Out-Null

  if (Test-Path -LiteralPath $treeFile) {
    $out = & $PythonExe -m src.im_web_watch --tree $treeFile 2>&1
    if ($LASTEXITCODE -ne 0) {
      Write-Host ("[{0}] python 失败: {1}" -f $stamp, ($out -join " "))
    } else {
      $line = ($out -join " ").Trim()
      if ($line.Length -gt 240) { $line = $line.Substring(0, 240) }
      Write-Host ("[{0}] {1}" -f $stamp, $line)
    }
  } else {
    Write-Host ("[{0}] edge_dump 没有产出控件树" -f $stamp)
  }

  if ($MaxLoops -gt 0 -and $n -ge $MaxLoops) { break }
  Start-Sleep -Seconds $IntervalSec
}

param(
  [double]$IntervalSec = 2,
  [string]$PythonExe = "",
  [long]$Hwnd = 0,
  [int]$MaxConversations = 10,
  [int]$MaxCycles = 0,
  [switch]$Single
)

# Xianyu web-chat watcher / responder (runs in a normal PowerShell = Medium IL).
# ---------------------------------------------------------------
# Why PowerShell: on this machine DSH's Python is Low integrity and cannot read
# Chromium web content through UI Automation. A normal PowerShell can.
#
# Modes:
#   default  : multi-conversation. Read the sidebar conversation rows currently
#              loaded by the page, switch to each one with UIA Invoke (background),
#              dump its chat tree, call Python ingestion, and (if enabled in
#              data/web_settings.json) type + click Send for AI auto-replies.
#   -Single  : only watch the currently open conversation (old behaviour).
#
# Safety:
#   - auto-send is OFF unless data/web_settings.json has {"auto_send": true}
#   - only AI replies with needs_human=false are sent
#   - before typing it checks the current chat header equals the expected contact
#   - it refuses to type if the message box already has a draft
#   - no automatic retry after a send attempt (avoids duplicate messages)
#   - it never clicks anything except sidebar conversation rows and the Send button
#
# Usage (normal PowerShell or double-click start_web_watch.cmd):
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools\web_watch.ps1
#   optional: -IntervalSec 2 -MaxConversations 10 -MaxCycles 0 -Single -Hwnd <edge hwnd>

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
  Write-Host "[web_watch] python.exe not found; use -PythonExe"
  exit 2
}

if (-not $Hwnd) {
  $edge = Get-Process msedge -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match "Edge" } |
    Select-Object -First 1
  if (-not $edge) { Write-Host "[web_watch] no Edge window found"; exit 2 }
  $Hwnd = [long]$edge.MainWindowHandle
}

$tmpDir = Join-Path $root ".tmp_web"
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
$treeFile = Join-Path $tmpDir "edge_latest.json"
$sendResultFile = Join-Path $tmpDir "send_result.json"
$stateFile = Join-Path $root "data\web_watch_state.json"
$settingsFile = Join-Path $root "data\web_settings.json"
$scanFile = Join-Path $root "data\web_scan_state.json"
$dumpScript = Join-Path $PSScriptRoot "edge_dump.ps1"

. (Join-Path $PSScriptRoot "edge_lib.ps1")

# "notification" (system conversation) built from code points so this script stays ASCII-only
$NoticeName = -join ([char[]](0x901a, 0x77e5, 0x6d88, 0x606f))

Set-Location -LiteralPath $root
$env:PYTHONIOENCODING = "utf-8"
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

function Get-AutoSendEnabled {
  try {
    if (Test-Path -LiteralPath $settingsFile) {
      $s = Read-Utf8JsonFile -Path $settingsFile
      return [bool]$s.auto_send
    }
  } catch { }
  return $false
}

function Get-StateFile {
  try {
    if (Test-Path -LiteralPath $stateFile) { return Read-Utf8JsonFile -Path $stateFile }
  } catch { }
  return $null
}

function Write-ScanState {
  param([int]$Cycle, [int]$Index, [int]$Total, [string]$Current, [string[]]$Names, [bool]$Multi)
  $obj = [ordered]@{
    updated_at = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
    cycle = $Cycle; index = $Index; total = $Total; current = $Current
    names = @($Names); multi = $Multi; interval_sec = $IntervalSec
  }
  try { Write-Utf8JsonFile -Object $obj -Path $scanFile } catch { }
}

function Switch-Conversation {
  param([string]$Target)
  try {
    $rootEl = Get-EdgeRoot -Hwnd $Hwnd
    $doc = Get-ChatDocument -Root $rootEl
    $ctx = Get-ChatContext -Doc $doc
    $cur = if ($ctx) { [string]$ctx.Contact } else { "" }
    if ($cur -eq $Target) { return [pscustomobject]@{ ok = $true; changed = $false; current = $cur; error = "" } }
    $row = Get-RowByName -Doc $doc -Name $Target
    if ($null -eq $row) { return [pscustomobject]@{ ok = $false; changed = $false; current = $cur; error = "conversation_not_loaded" } }
    $inv = $row.el.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $inv.Invoke()
    # Under CPU load a conversation switch can take several seconds; wait up to ~10s
    # before giving up (the switch may still complete after our timeout).
    for ($i = 0; $i -lt 40; $i++) {
      Start-Sleep -Milliseconds 250
      $doc2 = Get-ChatDocument -Root $rootEl
      $ctx2 = Get-ChatContext -Doc $doc2
      if ($ctx2 -and ([string]$ctx2.Contact -eq $Target)) {
        return [pscustomobject]@{ ok = $true; changed = $true; current = [string]$ctx2.Contact; error = "" }
      }
    }
    $ctx3 = $null
    try { $doc3 = Get-ChatDocument -Root $rootEl; $ctx3 = Get-ChatContext -Doc $doc3 } catch { }
    $cur3 = if ($ctx3) { [string]$ctx3.Contact } else { "" }
    return [pscustomobject]@{ ok = $false; changed = $true; current = $cur3; error = "switch_not_confirmed" }
  } catch {
    return [pscustomobject]@{ ok = $false; changed = $false; current = ""; error = $_.Exception.Message }
  }
}

function Send-Reply {
  param([string]$ExpectedContact, [string]$Reply)
  $out = @{ ok = $false; error = ""; invoked = $false; input_cleared = $false; button_enabled = $false; contact = "" }
  try {
    if (-not $Reply -or -not $Reply.Trim()) { $out.error = "empty_reply"; return [pscustomobject]$out }
    $rootEl = Get-EdgeRoot -Hwnd $Hwnd
    $doc = Get-ChatDocument -Root $rootEl
    $ctx = Get-ChatContext -Doc $doc
    if ($null -eq $ctx) { $out.error = "no_chat_context"; return [pscustomobject]$out }
    $out.contact = [string]$ctx.Contact
    if ($out.contact -ne $ExpectedContact) { $out.error = "contact_mismatch"; return [pscustomobject]$out }
    if ($null -eq $ctx.Edit) { $out.error = "no_message_box"; return [pscustomobject]$out }
    $vp = $ctx.Edit.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    $cur = [string]$vp.Current.Value
    $curClean = $cur.Replace([string][char]0xFFFC, "").Trim()
    if ($curClean.Length -gt 0) { $out.error = "input_not_empty"; return [pscustomobject]$out }
    $vp.SetValue($Reply)
    $ctx2 = $null
    for ($i = 0; $i -lt 16; $i++) {
      Start-Sleep -Milliseconds 250
      $doc2 = Get-ChatDocument -Root $rootEl
      $ctx2 = Get-ChatContext -Doc $doc2
      if ($ctx2 -and $ctx2.SendButton -and $ctx2.SendButton.Current.IsEnabled) { $out.button_enabled = $true; break }
    }
    if (-not $out.button_enabled) {
      try {
        if ($ctx2 -and $ctx2.Edit) {
          $vp2 = $ctx2.Edit.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
          $vp2.SetValue("")
        }
      } catch { }
      $out.error = "send_button_not_enabled"
      return [pscustomobject]$out
    }
    $inv = $ctx2.SendButton.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $inv.Invoke()
    $out.invoked = $true
    for ($i = 0; $i -lt 16; $i++) {
      Start-Sleep -Milliseconds 250
      try {
        $doc3 = Get-ChatDocument -Root $rootEl
        $ctx3 = Get-ChatContext -Doc $doc3
        if ($ctx3 -and $ctx3.Edit) {
          $vp3 = $ctx3.Edit.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
          $val = [string]$vp3.Current.Value
          $clean = $val.Replace([string][char]0xFFFC, "").Trim()
          if ($clean.Length -eq 0) { $out.input_cleared = $true; break }
        }
      } catch { }
    }
    if ($out.input_cleared) { $out.ok = $true; $out.error = "" }
    else { $out.error = "send_unconfirmed" }
  } catch {
    $out.ok = $false
    $out.error = $_.Exception.Message
  }
  return [pscustomobject]$out
}

$modeText = if ($Single) { "single" } else { "multi" }
Write-Host ("[web_watch] root={0} python={1} hwnd={2} mode={3} max_conversations={4} interval={5}s" -f $root, $PythonExe, $Hwnd, $modeText, $MaxConversations, $IntervalSec)
Write-Host "[web_watch] auto-send follows data/web_settings.json (default OFF). Ctrl+C / close window to stop."
Write-Host "[web_watch] multi mode polls the fully-visible sidebar conversations only; it pauses while Edge is minimized."

$cycle = 0
while ($true) {
  $cycle++
  $cycleOk = $false
  try {
    $rootEl = Get-EdgeRoot -Hwnd $Hwnd
    $doc = Get-ChatDocument -Root $rootEl
    $ctx = Get-ChatContext -Doc $doc
    $current = if ($ctx) { [string]$ctx.Contact } else { "" }

    if (Test-EdgeMinimized -Hwnd $Hwnd) {
      Write-Host ("[{0}] Edge is minimized; waiting (restore the window to let polling continue)" -f (Get-Date -Format "HH:mm:ss"))
      Start-Sleep -Seconds $IntervalSec
      continue
    }

    if ($Single) {
      if ($current) { $names = @($current) } else { $names = @() }
    } else {
      $rows = @(Get-SidebarRows -Doc $doc)
      $dr = $doc.Current.BoundingRectangle
      $docTop = [double]$dr.Y
      $docBottom = $docTop + [double]$dr.Height
      $visible = @()
      foreach ($r in $rows) {
        $nm = [string]$r.name
        if (-not $nm -or $nm -eq $NoticeName) { continue }
        $ry = [double]$r.y
        $rb = $ry + [double]$r.h
        if ($ry -lt ($docTop + 60)) { continue }
        if ($rb -gt ($docBottom - 6)) { continue }
        $visible += $nm
      }
      $names = @($visible)
      if ($MaxConversations -gt 0 -and $names.Count -gt $MaxConversations) {
        $names = @($names[0..($MaxConversations - 1)])
      }
    }
    if ($names.Count -eq 0) {
      Write-Host ("[{0}] no conversations found (Edge chat page open? sidebar loaded?)" -f (Get-Date -Format "HH:mm:ss"))
      Start-Sleep -Seconds $IntervalSec
      continue
    }
    $total = $names.Count
    $idx = 0

    foreach ($name in $names) {
      $idx++
      $stamp = Get-Date -Format "HH:mm:ss"
      Write-ScanState -Cycle $cycle -Index $idx -Total $total -Current $name -Names ([string[]]$names) -Multi (-not $Single)

      # Re-read the sidebar right before switching. Virtualized lists re-render
      # after each switch, so never invoke a stale element or an off-screen row.
      $freshRow = $null
      $freshDoc = $null
      try {
        $freshRoot = Get-EdgeRoot -Hwnd $Hwnd
        $freshDoc = Get-ChatDocument -Root $freshRoot
        $freshRow = Get-RowByName -Doc $freshDoc -Name $name
      } catch { }
      if ($null -eq $freshRow) {
        Write-Host ("[{0}] SKIP {1}: row not loaded now" -f $stamp, $name)
        continue
      }
      if (-not $Single) {
        $fr = $freshDoc.Current.BoundingRectangle
        $fry = [double]$freshRow.y
        $frb = $fry + [double]$freshRow.h
        if ($fry -lt ([double]$fr.Y + 60) -or $frb -gt ([double]$fr.Y + [double]$fr.Height - 6)) {
          Write-Host ("[{0}] SKIP {1}: row not fully visible now" -f $stamp, $name)
          continue
        }
      }

      $sw = Switch-Conversation -Target $name
      if (-not $sw.ok) {
        Write-Host ("[{0}] SKIP {1}: {2} (current={3})" -f $stamp, $name, $sw.error, $sw.current)
        continue
      }
      Start-Sleep -Milliseconds 600

      $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $dumpScript, "-Hwnd", [string]$Hwnd, "-OutFile", $treeFile)
      & powershell.exe @argList | Out-Null
      if (-not (Test-Path -LiteralPath $treeFile)) {
        Write-Host ("[{0}] {1}: no tree file" -f $stamp, $name)
        continue
      }

      $pyOut = & $PythonExe -m src.im_web_watch --tree $treeFile 2>&1
      if ($LASTEXITCODE -ne 0) {
        Write-Host ("[{0}] {1}: ingestion failed: {2}" -f $stamp, $name, ($pyOut -join " "))
        continue
      }
      $state = Get-StateFile
      if ($null -eq $state) {
        Write-Host ("[{0}] {1}: no state file" -f $stamp, $name)
        continue
      }
      $action = [string]$state.action
      $pendingCount = 0
      if ($state.pending_texts) { $pendingCount = @($state.pending_texts).Count }
      $product = [string]$state.product_id
      Write-Host ("[{0}] [{1}/{2}] {3} | {4} | pending={5} | product={6}" -f $stamp, $idx, $total, $state.contact, $action, $pendingCount, $product)

      $ps = $state.pending_send
      if ($ps) {
        $expected = [string]$ps.contact
        if (($expected -eq [string]$state.contact) -and ($expected -eq $name)) {
          $callback = [ordered]@{
            contact = $expected; signature = [string]$ps.signature; conversation_id = [string]$ps.conversation_id
            suggestion_id = $ps.suggestion_id; reply = [string]$ps.reply
            ok = $false; error = ""; invoked = $false; input_cleared = $false; button_enabled = $false
            at = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
          }
          if (Get-AutoSendEnabled) {
            $sr = Send-Reply -ExpectedContact $expected -Reply ([string]$ps.reply)
            $callback.ok = [bool]$sr.ok
            $callback.error = [string]$sr.error
            $callback.invoked = [bool]$sr.invoked
            $callback.input_cleared = [bool]$sr.input_cleared
            $callback.button_enabled = [bool]$sr.button_enabled
            $callback.at = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
          } else {
            $callback.error = "auto_send_disabled"
          }
          Write-Utf8JsonFile -Object $callback -Path $sendResultFile
          & $PythonExe -m src.im_web_watch --record-send $sendResultFile | Out-Null
          if ($callback.ok) {
            $snippet = ([string]$callback.reply).Replace("`r", " ").Replace("`n", " ")
            if ($snippet.Length -gt 50) { $snippet = $snippet.Substring(0, 50) }
            Write-Host ("[{0}] AUTO-SENT -> {1}: {2}" -f $stamp, $expected, $snippet)
          } elseif ($callback.error -eq "auto_send_disabled") {
            Write-Host ("[{0}] auto-send is OFF; recorded pending send as skipped" -f $stamp)
          } elseif ($callback.invoked -and -not $callback.input_cleared) {
            Write-Host ("[{0}] AUTO-SEND UNCONFIRMED -> {1}: Send was clicked but input did not clear" -f $stamp, $expected)
          } else {
            Write-Host ("[{0}] AUTO-SEND FAILED -> {1}: {2}" -f $stamp, $expected, $callback.error)
          }
        }
      }
      Start-Sleep -Milliseconds 300
    }
    $cycleOk = $true
  } catch {
    Write-Host ("[{0}] cycle error: {1}" -f (Get-Date -Format "HH:mm:ss"), $_.Exception.Message)
  }

  if ($MaxCycles -gt 0 -and $cycle -ge $MaxCycles) { break }
  Start-Sleep -Seconds $IntervalSec
}

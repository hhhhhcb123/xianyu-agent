# Shared Windows UI Automation helpers for the Xianyu web chat page.
# ASCII-only on purpose (Windows PowerShell 5.1 loads non-BOM scripts as ANSI).
# Used by tools/web_watch.ps1 (which runs at Medium integrity in a normal PowerShell).

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

if (-not ([System.Management.Automation.PSTypeName]'XianyuWin32.Native').Type) {
  Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
namespace XianyuWin32 {
  public static class Native {
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
  }
}
"@
}

function Test-EdgeMinimized {
  param([long]$Hwnd = 0)
  try { return [XianyuWin32.Native]::IsIconic([IntPtr]$Hwnd) } catch { return $false }
}

$script:AE = [System.Windows.Automation.AutomationElement]
$script:TS = [System.Windows.Automation.TreeScope]
$script:CT = [System.Windows.Automation.ControlType]


function Read-Utf8JsonFile {
  param([string]$Path)
  $raw = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
  return ($raw | ConvertFrom-Json)
}

function Write-Utf8JsonFile {
  param($Object, [string]$Path)
  $json = $Object | ConvertTo-Json -Depth 10 -Compress
  [System.IO.File]::WriteAllText($Path, $json, (New-Object System.Text.UTF8Encoding($false)))
}

function Get-EdgeRoot {
  param([long]$Hwnd = 0)
  if (-not $Hwnd) {
    $edge = Get-Process msedge -ErrorAction SilentlyContinue |
      Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match "Edge" } |
      Select-Object -First 1
    if (-not $edge) { throw "no Edge window found" }
    $Hwnd = [long]$edge.MainWindowHandle
  }
  return [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Hwnd)
}

function Get-ChatDocument {
  param($Root)
  $docCond = New-Object System.Windows.Automation.PropertyCondition($script:AE::ControlTypeProperty, $script:CT::Document)
  $docs = $Root.FindAll($script:TS::Descendants, $docCond)
  $best = $null
  $bestArea = -1.0
  foreach ($d in $docs) {
    try {
      $r = $d.Current.BoundingRectangle
      if ([double]::IsInfinity($r.X) -or [double]::IsNaN($r.X)) { continue }
      $area = [double]$r.Width * [double]$r.Height
      if ($area -gt $bestArea) { $best = $d; $bestArea = $area }
    } catch { }
  }
  if ($null -eq $best) { throw "no web Document found" }
  return $best
}

function Get-TextsInElement {
  param($El)
  $textCond = New-Object System.Windows.Automation.PropertyCondition($script:AE::ControlTypeProperty, $script:CT::Text)
  $texts = $El.FindAll($script:TS::Descendants, $textCond)
  $items = @()
  foreach ($t in $texts) {
    try {
      $nm = [string]$t.Current.Name
      if (-not $nm -or -not $nm.Trim()) { continue }
      $r = $t.Current.BoundingRectangle
      if ([double]::IsInfinity($r.X) -or [double]::IsNaN($r.X)) { continue }
      $items += [pscustomobject]@{ text = $nm.Trim(); x = [double]$r.X; y = [double]$r.Y; w = [double]$r.Width; h = [double]$r.Height }
    } catch { }
  }
  return $items
}

function Get-PanelContact {
  param($Panel)
  $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
  $c = $walker.GetFirstChild($Panel)
  while ($null -ne $c) {
    try {
      if ($c.Current.ControlType -eq $script:CT::Text) {
        $nm = [string]$c.Current.Name
        if ($nm -and $nm.Trim()) { return $nm.Trim() }
      }
    } catch { }
    $c = $walker.GetNextSibling($c)
  }
  return ""
}

function Get-ChatContext {
  param($Doc)
  $dr = $Doc.Current.BoundingRectangle
  if ([double]::IsInfinity($dr.X) -or [double]::IsNaN($dr.X)) { return $null }
  $editCond = New-Object System.Windows.Automation.PropertyCondition($script:AE::ControlTypeProperty, $script:CT::Edit)
  $edits = $Doc.FindAll($script:TS::Descendants, $editCond)
  $edit = $null
  foreach ($e in $edits) {
    try {
      if ([string]$e.Current.Name -match "Enter") { $edit = $e; break }
    } catch { }
  }
  if ($null -eq $edit) { return $null }
  $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
  $p = $walker.GetParent($edit)
  $best = $null
  $bestContact = ""
  $bestArea = -1.0
  $guard = 0
  while ($null -ne $p -and $guard -lt 15) {
    try {
      if ($p.Current.ControlType -eq $script:CT::Group) {
        $r = $p.Current.BoundingRectangle
        if ($r.Width -ge (0.4 * $dr.Width) -and $r.X -ge ($dr.X + 0.15 * $dr.Width)) {
          $contact = Get-PanelContact -Panel $p
          $area = [double]$r.Width * [double]$r.Height
          if ($contact -and $area -gt $bestArea) { $best = $p; $bestContact = $contact; $bestArea = $area }
        }
      }
    } catch { }
    $p = $walker.GetParent($p)
    $guard++
  }
  if ($null -eq $best) { return $null }
  $btn = $null
  $btnCond = New-Object System.Windows.Automation.PropertyCondition($script:AE::ControlTypeProperty, $script:CT::Button)
  $btns = $best.FindAll($script:TS::Descendants, $btnCond)
  foreach ($b in $btns) {
    try {
      if ([string]$b.Current.Name -match '^\u53d1\s*\u9001$') { $btn = $b; break }
    } catch { }
  }
  return [pscustomobject]@{ Panel = $best; Edit = $edit; Contact = $bestContact; SendButton = $btn }
}

function Get-SidebarRows {
  param($Doc)
  $dr = $Doc.Current.BoundingRectangle
  if ([double]::IsInfinity($dr.X) -or [double]::IsNaN($dr.X)) { return @() }
  $docX = [double]$dr.X; $docY = [double]$dr.Y; $docW = [double]$dr.Width; $docH = [double]$dr.Height
  $groupCond = New-Object System.Windows.Automation.PropertyCondition($script:AE::ControlTypeProperty, $script:CT::Group)
  $groups = $Doc.FindAll($script:TS::Descendants, $groupCond)
  $cands = @()
  foreach ($g in $groups) {
    try {
      $r = $g.Current.BoundingRectangle
      if ([double]::IsInfinity($r.X) -or [double]::IsNaN($r.X)) { continue }
      $w = [double]$r.Width; $h = [double]$r.Height
      if ($w -le 0 -or $h -le 0) { continue }
      if ($w -gt (0.28 * $docW)) { continue }
      if ($w -lt (0.10 * $docW)) { continue }
      if ($h -gt (0.25 * $docH)) { continue }
      if ($h -lt 30) { continue }
      $cx = [double]$r.X + $w / 2.0
      if ($cx -gt ($docX + 0.25 * $docW)) { continue }
      if ([double]$r.Y -lt ($docY + 80)) { continue }
      $inv = $g.GetCurrentPropertyValue($script:AE::IsInvokePatternAvailableProperty)
      if ($inv -ne $true) { continue }
      $texts = @(Get-TextsInElement -El $g)
      $texts = @($texts | Sort-Object @{Expression = { [double]$_.y }; Ascending = $true }, @{Expression = { [double]$_.x }; Ascending = $true })
      $name = ""
      foreach ($t in $texts) {
        $s = [string]$t.text
        if ($s -match '^\d+\+?$') { continue }
        if ($s -match '^\d{1,2}:\d{2}$') { continue }
        if ($s -match '^\d{1,2}-\d{2}$') { continue }
        if ($s -match '^\d{4}-\d{2}-\d{2}$') { continue }
        $name = $s
        break
      }
      if (-not $name) { continue }
      $cands += [pscustomobject]@{ name = $name; x = [double]$r.X; y = [double]$r.Y; w = $w; h = $h; el = $g }
    } catch { }
  }
  $byName = @{}
  foreach ($c in $cands) {
    if (-not $byName.ContainsKey($c.name) -or $byName[$c.name].w -lt $c.w) { $byName[$c.name] = $c }
  }
  $rows = @($byName.Values | Sort-Object @{Expression = { [double]$_.y }; Ascending = $true }, @{Expression = { [double]$_.x }; Ascending = $true })
  return $rows
}

function Get-RowByName {
  param($Doc, [string]$Name)
  $rows = @(Get-SidebarRows -Doc $Doc)
  foreach ($r in $rows) {
    if ([string]$r.name -eq $Name) { return $r }
  }
  return $null
}

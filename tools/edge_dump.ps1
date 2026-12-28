param(
  [long]$Hwnd = 0,
  [int]$MaxDepth = 45,
  [int]$MaxElements = 6000,
  [string]$OutFile = ""
)

# Dump the Windows UI Automation tree of the Xianyu web chat page in Microsoft Edge.
# Uses the .NET UIAutomationClient (the Python 'uiautomation' / comtypes clients do not see
# Chromium web content on this machine, but the .NET client does).
# Output: UTF-8 JSON {ok, title, hwnd, nodes:[{d,t,n,x,y,w,h}], error}
#   d = depth (0 = the web Document), t = control type, n = name, x/y/w/h = bounding rect.

$ErrorActionPreference = "Stop"

function Emit([hashtable]$payload) {
  $json = $payload | ConvertTo-Json -Depth 5 -Compress
  if ($OutFile) {
    [System.IO.File]::WriteAllText($OutFile, $json, (New-Object System.Text.UTF8Encoding($false)))
  } else {
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    [Console]::Out.Write($json)
  }
}

try {
  Add-Type -AssemblyName UIAutomationClient
  Add-Type -AssemblyName UIAutomationTypes

  if (-not $Hwnd) {
    $edge = Get-Process msedge -ErrorAction SilentlyContinue |
      Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match "Edge" } |
      Select-Object -First 1
    if (-not $edge) { throw "no Edge window found" }
    $Hwnd = [long]$edge.MainWindowHandle
  }

  $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Hwnd)
  $AE = [System.Windows.Automation.AutomationElement]
  $docCond = New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, [System.Windows.Automation.ControlType]::Document)
  $docs = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $docCond)
  $doc = $null
  foreach ($d in $docs) {
    if ($d.Current.Name -match "聊天") { $doc = $d; break }
  }
  if ($doc -eq $null -and $docs.Count -gt 0) { $doc = $docs[0] }
  if ($doc -eq $null) { throw "no web Document found (is the Xianyu chat page open?)" }

  $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
  $nodes = New-Object System.Collections.ArrayList
  $stack = New-Object System.Collections.Stack
  $stack.Push([pscustomobject]@{ El = $doc; D = 0 })
  while ($stack.Count -gt 0 -and $nodes.Count -lt $MaxElements) {
    $entry = $stack.Pop()
    $el = $entry.El
    $depth = [int]$entry.D
    try {
      $ct = $el.Current.ControlType.ProgrammaticName -replace "^ControlType\.", ""
      $name = $el.Current.Name
      $r = $el.Current.BoundingRectangle
      if ([double]::IsInfinity($r.X) -or [double]::IsNaN($r.X)) {
        $rect = @(-1, -1, 0, 0)
      } else {
        $rect = @([int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height)
      }
    } catch {
      continue
    }
    $val = ""
    if ($ct -eq "Hyperlink") {
      try {
        $vp = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
        $val = [string]$vp.Current.Value
      } catch { }
    }
    [void]$nodes.Add([ordered]@{ d = $depth; t = $ct; n = $name; v = $val; x = $rect[0]; y = $rect[1]; w = $rect[2]; h = $rect[3] })
    if ($depth -lt $MaxDepth) {
      $kids = New-Object System.Collections.ArrayList
      try {
        $c = $walker.GetFirstChild($el)
        while ($c -ne $null) {
          [void]$kids.Add($c)
          $c = $walker.GetNextSibling($c)
        }
      } catch { }
      for ($i = $kids.Count - 1; $i -ge 0; $i--) {
        $stack.Push([pscustomobject]@{ El = $kids[$i]; D = $depth + 1 })
      }
    }
  }

  Emit @{ ok = $true; title = $root.Current.Name; hwnd = $Hwnd; count = $nodes.Count; nodes = $nodes }
} catch {
  Emit @{ ok = $false; error = ($_.Exception.Message); hwnd = $Hwnd }
  exit 1
}

[CmdletBinding()]
param(
  [switch] $Uninstall,
  [switch] $Check,
  [switch] $StartAtLogin,
  [switch] $NoStartAtLogin
)
$ErrorActionPreference = 'Stop'
if ($StartAtLogin -and $NoStartAtLogin) { throw 'Select a single login option.' }
$source = Join-Path $PSScriptRoot 'retroclick.exe'
$root = Join-Path $env:LOCALAPPDATA 'RetroClick'
$exe = Join-Path $root 'retroclick.exe'
$name = 'app.retroclick.local'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$families = [ordered]@{
  'Google\Chrome'='chromium'
  'Chromium'='chromium'
  'Microsoft\Edge'='chromium'
  'BraveSoftware\Brave-Browser'='chromium'
  'Opera Software'='chromium'
  'Mozilla'='firefox'
}
$owned = @('retroclick.exe','chromium.json','firefox.json')
$runKey = 'Software\Microsoft\Windows\CurrentVersion\Run'
$command = '"'+$exe+'" --login'
$hkcu = [Microsoft.Win32.Registry]::CurrentUser
foreach ($vendor in $families.Keys) {
  $key = "Software\$vendor\NativeMessagingHosts\$name"
  $path = Join-Path $root ($families[$vendor]+'.json')
  $existing = $hkcu.OpenSubKey($key)
  if ($existing) {
    $value = $existing.GetValue('')
    $existing.Dispose()
    if ($value -ne $path) { throw "Different registration found in $key. No changes made." }
  }
  if ($Check) { Write-Output "$vendor -> $path" }
}
if ($Check) { Write-Output "Target: $exe"; return }
if (Get-Process -Name retroclick -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) {
  throw 'Exit RetroClick first. Switch to automatic mode, clear the history and close the browsers before retrying.'
}
if (!$Uninstall) {
  if (!(Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing executable: $source" }
  [IO.Directory]::CreateDirectory($root) | Out-Null
  Copy-Item -LiteralPath $source -Destination $exe -Force
  foreach ($family in @('firefox','chromium')) {
    $config = @{type='stdio';path=$exe;name=$name;description='RetroClick local history'}
    if ($family -eq 'firefox') {
      $config.allowed_extensions = @('retroclick@retroclick.local')
    } else {
      $config.allowed_origins = @('chrome-extension://lgchdcpcjlffojcfehlnnpmblnpcdnng/')
    }
    [IO.File]::WriteAllText((Join-Path $root "$family.json"),($config | ConvertTo-Json),$utf8)
  }
}
foreach ($vendor in $families.Keys) {
  $key = "Software\$vendor\NativeMessagingHosts\$name"
  if ($Uninstall) { $hkcu.DeleteSubKey($key,$false) }
  else {
    $reg = $hkcu.CreateSubKey($key)
    try { $reg.SetValue('',(Join-Path $root ($families[$vendor]+'.json'))) } finally { $reg.Dispose() }
  }
}
if ($StartAtLogin -or $NoStartAtLogin -or $Uninstall) {
  $reg=$hkcu.CreateSubKey($runKey)
  try {
    $current=$reg.GetValue('RetroClick')
    if ($current -and $current -ne $command) { throw 'Login item is owned by another installation.' }
    if ($NoStartAtLogin -or $Uninstall) { $reg.DeleteValue('RetroClick',$false) }
    elseif ($StartAtLogin) { $reg.SetValue('RetroClick',$command) }
  } finally { $reg.Dispose() }
}
if ($Uninstall) {
  foreach ($leaf in ($owned+@('instance.lock','auth','endpoint'))) {
    $file=Join-Path $root $leaf
    if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file }
  }
  Write-Output 'Native host removed. Remove the extension in your browser.'
} else {
  Write-Output "RetroClick installed for the current user at $exe"
  Write-Output 'Load the chromium folder as an unpacked extension or use the Firefox development package.'
}

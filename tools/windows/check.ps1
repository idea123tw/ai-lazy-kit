# 試打包好的免安裝版：解壓縮到有中文和空格的位置，當成全新的電腦點兩下 EXE，看視窗的服務有沒有起來。發布前 GitHub Actions 會跑。
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools/windows/check.ps1 -Zip <zip> -Work <還沒有的資料夾>
# 用隔離的使用者資料夾和桌面，不碰這台電腦的帳號
param([Parameter(Mandatory)][string]$Zip, [Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # 讀得懂 kit.ps1 印的中文
if (Test-Path $Work) { throw "$Work 已經有了" }
$Work = (New-Item -ItemType Directory $Work).FullName
$user = "$Work\home"; $desk = "$Work\desk"; $spot = "$Work\下載 test"
New-Item -ItemType Directory $desk, $spot, "$user\AppData\Roaming", "$user\AppData\Local" | Out-Null
Expand-Archive $Zip $spot

$env:USERPROFILE = $user; $env:APPDATA = "$user\AppData\Roaming"; $env:LOCALAPPDATA = "$user\AppData\Local"
$env:AI_KIT_HOME = "$user\.ai-image-kit"; $env:AI_KIT_DESKTOP = $desk; $env:AI_KIT_NO_AUTO_UPDATE = "1"
$env:Path = "$env:WINDIR\System32;$env:WINDIR;$env:WINDIR\System32\WindowsPowerShell\v1.0"  # 找不到這台電腦的 uv、Python

function Open-Kit([string]$Kit, [string]$What) {
  $watch = [Diagnostics.Stopwatch]::StartNew()
  $before = @(Get-Process chrome -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  $start = New-Object Diagnostics.ProcessStartInfo "$Kit\AI-Lazy-Kit.exe"
  $start.UseShellExecute = $false
  $p = [Diagnostics.Process]::Start($start)
  $up = $false
  while (-not $up -and $watch.Elapsed.TotalSeconds -lt 120) {
    Start-Sleep -Milliseconds 300
    try {
      $info = Get-Content "$env:AI_KIT_HOME\app.json" -Raw | ConvertFrom-Json
      $up = (Invoke-WebRequest "http://127.0.0.1:$($info.port)/?t=$($info.token)" -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200
    } catch { }
  }
  Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -like "*$Work*" -and $_.Name -match "uv|python|chrome|AI-Lazy|powershell" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  # Chrome 的主程式看不到指令內容，用「這次才開的懶人包視窗」來認，關掉不要留在畫面上
  for ($i = 0; $i -lt 10; $i++) {
    $mine = @(Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id -and $_.MainWindowTitle -match "^AI (Lazy Kit|懶人包|懒人包)" })
    if ($mine) { $mine | Stop-Process -Force -ErrorAction SilentlyContinue; break }  # 可能開了不只一個視窗，整個結束
    Start-Sleep -Milliseconds 500
  }
  if (-not $up) { throw "$What：視窗沒有打開" }
  Write-Output ("{0}：打開了（{1:N1} 秒）" -f $What, $watch.Elapsed.TotalSeconds)
}

Open-Kit "$spot\ai-lazy-kit" "第一次"
$icon = @(Get-ChildItem $desk -Filter *.lnk)
if ($icon.Count -ne 1) { throw "沒有桌面圖示" }
$goes = (New-Object -ComObject Shell.Application).NameSpace($desk).ParseName($icon[0].Name).GetLink.Path
if ($goes -ne "$spot\ai-lazy-kit\AI-Lazy-Kit.exe") { throw "桌面圖示指到別的地方：$goes" }
for ($i = 0; -not (Test-Path "$Work\moved"); $i++) {  # 剛關掉的程式可能還占著資料夾幾秒
  try { Move-Item "$spot\ai-lazy-kit" "$Work\moved" } catch { if ($i -ge 15) { throw }; Start-Sleep 1 }
}
Open-Kit "$Work\moved" "搬了位置"
$ErrorActionPreference = "Continue"
$out = & powershell -NoProfile -ExecutionPolicy Bypass -File "$Work\moved\tools\kit.ps1" version | Out-String
Write-Output $out
$want = (Get-Content "$Work\moved\VERSION" -Raw).Trim()
if ($out -notmatch [regex]::Escape($want) -or $out -notmatch "Muse 工具：\d" -or $out -notmatch "Gemini 工具：\d") { throw "工具不完整" }
& powershell -NoProfile -ExecutionPolicy Bypass -File "$Work\moved\tools\kit.ps1" muse --version  # 用附的 muse-cli
& powershell -NoProfile -ExecutionPolicy Bypass -File "$Work\moved\tools\kit.ps1" doctor
Write-Output "免安裝版：沒問題"
exit 0

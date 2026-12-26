# 打包免安裝版 ai-lazy-kit-windows.zip（#5）：解壓縮後一個資料夾，點兩下 AI-Lazy-Kit.exe 就打開視窗。
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools/windows/build.ps1 -Source <懶人包> -Out <輸出資料夾>
#   Source：發版的 zip（git archive）解壓縮的樣子
# 裡面有：
#   AI-Lazy-Kit.exe  launcher.cs，用 Windows 內建的編譯器做的，只負責叫 tools\kit.ps1 app
#   runtime\         uv、Python、muse-cli 和要用的套件都先下載好（kit.ps1 看到這個資料夾就用它）
#   其他             跟 ai-lazy-kit.zip 一樣，之後照舊自己更新（tools/updater.py 不碰 runtime）
param([Parameter(Mandatory)][string]$Source, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$UvVersion = "0.13.12"
$Python = "3.12"

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
  $ErrorActionPreference = "Continue"
  & $Exe @Arguments
  if ($LASTEXITCODE) { throw "$Exe $Arguments 失敗（$LASTEXITCODE）" }
}

$Out = [IO.Path]::GetFullPath($Out)
$kit = Join-Path $Out "ai-lazy-kit"
if (Test-Path $kit) { throw "$kit 已經有了，請先刪掉" }
New-Item -ItemType Directory -Force $kit | Out-Null
Copy-Item -Path (Join-Path $Source "*") -Destination $kit -Recurse -Force
Remove-Item (Join-Path $kit "*.bat")  # 這一版不用安裝
$version = (Get-Content (Join-Path $kit "VERSION") -Raw).Trim()

Write-Output "[1/4] 啟動程式"
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$info = Join-Path $Out "version.cs"
"[assembly: System.Reflection.AssemblyVersion(`"$version.0`")] [assembly: System.Reflection.AssemblyFileVersion(`"$version.0`")] [assembly: System.Reflection.AssemblyInformationalVersion(`"$version`")]" |
  Set-Content $info -Encoding UTF8
Invoke-Checked $csc @("/nologo", "/target:winexe", "/optimize+", "/codepage:65001", "/out:$kit\AI-Lazy-Kit.exe", "/win32icon:$kit\tools\ui\icon.ico",
  "/win32manifest:$PSScriptRoot\app.manifest", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "$PSScriptRoot\launcher.cs", $info)
Remove-Item $info

Write-Output "[2/4] uv $UvVersion"
$rt = Join-Path $kit "runtime"
New-Item -ItemType Directory $rt | Out-Null
$zip = Join-Path $Out "uv.zip"
$url = "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip"
Invoke-WebRequest $url -OutFile $zip -UseBasicParsing
Invoke-WebRequest "$url.sha256" -OutFile "$zip.sha256" -UseBasicParsing
$want = ((Get-Content "$zip.sha256" -Raw).Trim() -split "\s+")[0]
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $want) { throw "uv 的 SHA-256 不對" }
Expand-Archive $zip (Join-Path $Out "uv")
Get-ChildItem (Join-Path $Out "uv") -Recurse -Include uv.exe, uvw.exe | Copy-Item -Destination $rt
Remove-Item $zip, "$zip.sha256", (Join-Path $Out "uv") -Recurse
$uv = Join-Path $rt "uv.exe"

Write-Output "[3/4] Python、muse-cli、套件"
Get-ChildItem Env: | Where-Object { $_.Name -like "UV_*" -or $_.Name -eq "VIRTUAL_ENV" } | ForEach-Object { Remove-Item "Env:$($_.Name)" }
Invoke-Checked $uv @("python", "install", "-q", "--no-bin", "--no-registry", "--install-dir", "$Out\py", $Python)
$found = Get-ChildItem "$Out\py" -Directory | Where-Object { $_.Name -match "^cpython-\d+\.\d+\.\d+-" -and -not $_.LinkType } | Select-Object -First 1
Move-Item $found.FullName "$rt\python"
Remove-Item "$Out\py" -Recurse -Force
foreach ($x in "include", "libs", "tcl", "Lib\test", "Lib\idlelib", "Lib\tkinter", "Lib\turtledemo", "Lib\ensurepip") {  # 用不到的
  if (Test-Path "$rt\python\$x") { Remove-Item "$rt\python\$x" -Recurse -Force }
}
$env:UV_CACHE_DIR = "$Out\cache"; $env:UV_TOOL_DIR = "$rt\tools"; $env:UV_TOOL_BIN_DIR = "$rt\bin"
$env:UV_PYTHON = "$rt\python\python.exe"; $env:UV_LINK_MODE = "copy"
$env:PYTHONUTF8 = "1"; $env:PYTHONDONTWRITEBYTECODE = "1"
Invoke-Checked $uv @("tool", "install", "-q", "muse-cli")
# 每支程式要的套件（.whl）放在 runtime\wheels，第一次打開不用等下載（kit.ps1 的 UV_FIND_LINKS）。
# 不直接附 uv 的 cache：幾千個小檔、路徑很長，Windows 解壓縮又慢又可能失敗
$needs = foreach ($s in "app", "kit", "audio_split", "doc_tools", "notebooklm_worker") {
  $m = [regex]::Match((Get-Content "$kit\tools\$s.py" -Raw -Encoding UTF8), '(?m)^# dependencies = (\[.*\])')
  if (-not $m.Success) { throw "$s.py 裡找不到 dependencies" }
  $m.Groups[1].Value | ConvertFrom-Json
}
$needs = @($needs | ForEach-Object { $_ } | Sort-Object -Unique)
Set-Content "$Out\needs.txt" $needs -Encoding Ascii
Invoke-Checked $uv @("tool", "run", "-q", "pip", "download", "-q", "--disable-pip-version-check", "--only-binary=:all:", "-d", "$rt\wheels", "-r", "$Out\needs.txt")

# 附了哪些別人的程式、各是什麼授權
Invoke-Checked "$rt\python\python.exe" @("$PSScriptRoot\notices.py", $rt, $UvVersion)

Write-Output "[4/4] 整理、壓縮"
Remove-Item "$Out\cache", "$Out\needs.txt" -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem $kit -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
if (Test-Path "$rt\bin") { Remove-Item "$rt\bin" -Recurse -Force }
$files = Get-ChildItem $kit -Recurse -File -Force
$long = ($files | ForEach-Object { $_.FullName.Length - $Out.Length - 1 } | Measure-Object -Maximum).Maximum
Write-Output ("{0} 個檔案，{1:N0} MB，最長的路徑 {2} 個字" -f $files.Count, (($files | Measure-Object Length -Sum).Sum / 1MB), $long)
if ($long -gt 170) { throw "路徑太長：Windows 解壓縮會失敗" }
# 用附的 Python 壓縮：中文檔名會標成 UTF-8（Windows Server 內建的 tar.exe 碰到中文檔名會當掉）
Invoke-Checked "$rt\python\python.exe" @("-c", "import shutil,sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2], 'ai-lazy-kit')", "$Out\ai-lazy-kit-windows", $Out)
Write-Output ("好了：{0:N0} MB" -f ((Get-Item "$Out\ai-lazy-kit-windows.zip").Length / 1MB))

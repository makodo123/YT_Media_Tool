<#
.SYNOPSIS
  下載並驗證要隨附的 FFmpeg / FFprobe（Windows x64），放入 vendor\ffmpeg。

.DESCRIPTION
  版本、下載網址與 SHA256 均來自 packaging\ffmpeg_manifest.json，確保建置可重現。
  - manifest 中 sha256 有值：下載後必須完全符合，否則中止。
  - sha256 為空：預設中止；加上 -AllowUnpinned 時會下載並顯示計算出的 SHA256，
    請人工比對官方公布的雜湊後寫回 manifest 並提交。
  也可用 -ZipPath 指定已下載的壓縮檔（離線建置）。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\fetch_ffmpeg.ps1
  powershell -ExecutionPolicy Bypass -File scripts\fetch_ffmpeg.ps1 -ZipPath D:\ffmpeg-9.0.2-essentials_build.zip
#>
[CmdletBinding()]
param(
    [string]$ZipPath = "",
    [switch]$AllowUnpinned,
    [switch]$Force
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Windows PowerShell 5.1 顯示進度列時下載大型檔案會非常慢

# 雜湊與解壓縮直接使用 .NET，不依賴 Get-FileHash / Expand-Archive：
# 從 PowerShell 7 啟動 Windows PowerShell 5.1 時，繼承的 PSModulePath 可能使這些 cmdlet 無法載入。
Add-Type -AssemblyName System.IO.Compression.FileSystem
function Get-Sha256([string]$Path) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $stream = [System.IO.File]::OpenRead($Path)
    try {
        return ([System.BitConverter]::ToString($sha.ComputeHash($stream)) -replace "-", "").ToLowerInvariant()
    } finally {
        $stream.Dispose()
        $sha.Dispose()
    }
}
$Root = Split-Path -Parent $PSScriptRoot
$Manifest = Get-Content (Join-Path $Root "packaging\ffmpeg_manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$Vendor = Join-Path $Root "vendor\ffmpeg"
$BinDir = Join-Path $Vendor "bin"
$Downloads = Join-Path $Root "vendor\downloads"

$ExistingVersion = Join-Path $Vendor "VERSION.json"
if ((Test-Path (Join-Path $BinDir "ffmpeg.exe")) -and (Test-Path (Join-Path $BinDir "ffprobe.exe")) -and
    (Test-Path $ExistingVersion) -and -not $Force) {
    $existing = Get-Content $ExistingVersion -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($existing.sha256 -and $Manifest.sha256 -and $existing.sha256 -eq $Manifest.sha256) {
        Write-Host "vendor\ffmpeg 已是 manifest 指定的版本，略過（使用 -Force 重新下載）。"
        exit 0
    }
    Write-Host "vendor\ffmpeg 與 manifest 指定的版本不同，重新下載。"
}

New-Item -ItemType Directory -Force -Path $Downloads | Out-Null
if (-not $ZipPath) {
    $ZipPath = Join-Path $Downloads ([System.IO.Path]::GetFileName($Manifest.url))
    if (-not (Test-Path $ZipPath)) {
        Write-Host "下載 FFmpeg $($Manifest.version)：$($Manifest.url)"
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        try {
            Invoke-WebRequest -Uri $Manifest.url -OutFile $ZipPath -UseBasicParsing
        } catch {
            # 每日建置約兩週後會被建置者刪除：改用本專案保存的副本（ffmpeg-mirror 分支），下方一樣核對 SHA256
            Remove-Item $ZipPath -ErrorAction SilentlyContinue
            if (-not $Manifest.mirror_url) { throw }
            Write-Warning "原始網址無法下載（$($_.Exception.Message)），改用本專案保存的副本：$($Manifest.mirror_url)"
            Invoke-WebRequest -Uri $Manifest.mirror_url -OutFile $ZipPath -UseBasicParsing
        }
    }
}

$Hash = Get-Sha256 $ZipPath
if ($Manifest.sha256) {
    if ($Hash -ne $Manifest.sha256.ToLowerInvariant()) {
        Remove-Item $ZipPath -ErrorAction SilentlyContinue
        throw "SHA256 不符！預期 $($Manifest.sha256)，實際 $Hash。檔案可能損毀或遭竄改，已中止。"
    }
    Write-Host "SHA256 驗證通過：$Hash"
} elseif ($AllowUnpinned) {
    Write-Warning "manifest 尚未設定 sha256。本次檔案的 SHA256：$Hash"
    Write-Warning "請與官方公布的雜湊比對後，寫入 packaging\ffmpeg_manifest.json 的 sha256 欄位並提交。"
} else {
    throw "packaging\ffmpeg_manifest.json 未設定 sha256。計算值為 $Hash；請比對官方雜湊後寫入 manifest，或使用 -AllowUnpinned。"
}

$Extract = Join-Path $Downloads "extract"
if (Test-Path $Extract) { Remove-Item -Recurse -Force $Extract }
[System.IO.Compression.ZipFile]::ExtractToDirectory((Resolve-Path $ZipPath).Path, $Extract)
$Ffmpeg = Get-ChildItem -Path $Extract -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
$Ffprobe = Get-ChildItem -Path $Extract -Recurse -Filter "ffprobe.exe" | Select-Object -First 1
if (-not $Ffmpeg -or -not $Ffprobe) { throw "壓縮檔中找不到 ffmpeg.exe 或 ffprobe.exe" }

if (Test-Path $Vendor) { Remove-Item -Recurse -Force $Vendor }
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
# 複製 bin 中除了播放器 ffplay 以外的所有檔案：
# 共用函式庫（shared）建置的 ffmpeg.exe / ffprobe.exe 需要同資料夾中的 DLL 才能執行
if ($Ffmpeg.Directory.FullName -ne $Ffprobe.Directory.FullName) { throw "ffmpeg.exe 與 ffprobe.exe 不在同一資料夾" }
Get-ChildItem -Path $Ffmpeg.Directory.FullName -File | Where-Object { $_.Name -notlike "ffplay*" } |
    ForEach-Object { Copy-Item $_.FullName $BinDir }
$PackageRoot = Split-Path -Parent $Ffmpeg.Directory.FullName
Get-ChildItem -Path $PackageRoot -File | Where-Object { $_.Name -match '^(LICENSE|README)' } |
    ForEach-Object { Copy-Item $_.FullName $Vendor }

$VersionLine = (& (Join-Path $BinDir "ffmpeg.exe") -hide_banner -version | Select-Object -First 1)
$Info = [ordered]@{
    version        = $Manifest.version
    build          = $Manifest.build
    version_output = $VersionLine
    url            = $Manifest.url
    sha256         = $Hash
    license        = $Manifest.license
    license_url    = $Manifest.license_url
    source_code    = $Manifest.source_code
    fetched_at     = (Get-Date).ToUniversalTime().ToString("o")
}
# 以不含 BOM 的 UTF-8 寫入（Windows PowerShell 5.1 的 Set-Content -Encoding UTF8 會加上 BOM）
[System.IO.File]::WriteAllText((Join-Path $Vendor "VERSION.json"), ($Info | ConvertTo-Json), (New-Object System.Text.UTF8Encoding $false))
Remove-Item -Recurse -Force $Extract
Write-Host "完成：$BinDir"
Write-Host $VersionLine

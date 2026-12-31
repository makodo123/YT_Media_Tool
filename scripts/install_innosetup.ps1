<#
.SYNOPSIS
  下載並安裝指定版本的 Inno Setup（產生安裝程式用）。

.DESCRIPTION
  從官方 GitHub 下載，核對 SHA256 與數位簽章後才執行；任何一項不符就中止。
  以系統管理員執行時安裝給所有使用者，否則只安裝給目前使用者。
  在 GitHub Actions 中會設定環境變數 ISCC，讓 build_installer.py 使用這個版本。
  更新版本時：同時修改 $Version、$Tag 與 $Sha256。
#>
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Version = "6.7.4"
$Tag = "is-6_7_4"
$Sha256 = "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c"
$Signer = "Pyrsys B.V."

$folder = Join-Path ([IO.Path]::GetTempPath()) ("innosetup_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $folder | Out-Null
try {
    $setup = Join-Path $folder "innosetup-$Version.exe"
    $url = "https://github.com/jrsoftware/issrc/releases/download/$Tag/innosetup-$Version.exe"
    Write-Host "下載 $url"
    Invoke-WebRequest -Uri $url -OutFile $setup -UseBasicParsing
    $actual = (Get-FileHash -Path $setup -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $Sha256) { throw "Inno Setup 安裝檔的 SHA256 不符：$actual" }
    $signature = Get-AuthenticodeSignature -FilePath $setup
    if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notlike "*$Signer*") {
        throw "Inno Setup 安裝檔的數位簽章不正確：$($signature.Status) $($signature.SignerCertificate.Subject)"
    }
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    $scope = if ($admin) { "/ALLUSERS" } else { "/CURRENTUSER" }
    $process = Start-Process -FilePath $setup -Wait -PassThru -ArgumentList @(
        "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", $scope)
    if ($process.ExitCode -ne 0) { throw "Inno Setup 安裝失敗（結束碼 $($process.ExitCode)）" }
}
finally {
    Remove-Item -Path $folder -Recurse -Force -ErrorAction SilentlyContinue
}

$key = "Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1"
$roots = if ($admin) { @("HKLM:\SOFTWARE\WOW6432Node\$key", "HKLM:\SOFTWARE\$key") } else { @("HKCU:\SOFTWARE\$key") }
$installed = $roots | Where-Object { Test-Path $_ } | ForEach-Object { Get-ItemProperty $_ } | Select-Object -First 1
if ($null -eq $installed) { throw "安裝後找不到 Inno Setup 6" }
if ($installed.DisplayVersion -ne $Version) { throw "安裝的 Inno Setup 版本不符：$($installed.DisplayVersion)" }
$iscc = Join-Path $installed.InstallLocation "ISCC.exe"
if (-not (Test-Path $iscc)) { throw "找不到 $iscc" }
Write-Host "已安裝 Inno Setup ${Version}：$iscc"
if ($env:GITHUB_ENV) {
    Add-Content -Path $env:GITHUB_ENV -Value "ISCC=$iscc" -Encoding utf8
    Write-Host "::notice title=Inno Setup::$Version（$($signature.SignerCertificate.Subject)）"
}

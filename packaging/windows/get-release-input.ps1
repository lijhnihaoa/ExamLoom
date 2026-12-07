# 取得维护者核对的构建输入。URL 和摘要通过环境传入，避免写入命令或日志。
param(
    [Parameter(Mandatory)][string]$OutputPath
)
$ErrorActionPreference = 'Stop'
[uri]$url = $env:INPUT_URL
if (!$url.IsAbsoluteUri -or $url.Scheme -ne 'https' -or $env:INPUT_SHA256 -notmatch '^[a-fA-F0-9]{64}$') {
    throw '请设置此构建输入的 HTTPS 地址和 64 位 SHA-256。'
}
$headers = @{}
if ($env:GITHUB_TOKEN -and $url.Host -eq 'api.github.com' -and $url.IsDefaultPort -and
    $url.AbsolutePath -match '^/repos/[^/]+/[^/]+/releases/assets/[0-9]+) {
    $headers = @{ Authorization = "Bearer $env:GITHUB_TOKEN"; Accept = 'application/octet-stream' }
}
Invoke-WebRequest -Uri $url -Headers $headers -OutFile $OutputPath
if ((Get-FileHash -LiteralPath $OutputPath -Algorithm SHA256).Hash -ne $env:INPUT_SHA256) {
    throw '下载的构建输入与预期 SHA-256 不匹配。'
}
) {
    $headers = @{ Authorization = "Bearer $env:GITHUB_TOKEN"; Accept = 'application/octet-stream' }
}
Invoke-WebRequest -Uri $url -Headers $headers -OutFile $OutputPath
if ((Get-FileHash -LiteralPath $OutputPath -Algorithm SHA256).Hash -ne $env:INPUT_SHA256) {
    throw '下载的构建输入与预期 SHA-256 不匹配。'
}

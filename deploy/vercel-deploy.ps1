# ============================================================
#  One-shot Vercel + Turso deploy for Spirit-Filled Proclamation
#  Run from D:\vimal after you've done the two browser logins.
#
#  PREREQS (one-time, you do these — they need a browser):
#    1. Create a Turso DB at https://app.turso.tech  (or `turso db create`)
#         - copy the Database URL   (libsql://...-...turso.io)
#         - create a token, copy it (eyJ...)
#    2. vercel login
#
#  THEN run:
#    powershell -ExecutionPolicy Bypass -File deploy\vercel-deploy.ps1 `
#       -TursoUrl "libsql://xxx.turso.io" `
#       -TursoToken "eyJ..." `
#       -AdminPassword "choose-a-strong-password"
# ============================================================
param(
  [Parameter(Mandatory=$true)] [string]$TursoUrl,
  [Parameter(Mandatory=$true)] [string]$TursoToken,
  [Parameter(Mandatory=$true)] [string]$AdminPassword,
  [string]$BaseUrl = "https://spiritfilledproclamation.vercel.app"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

function Rand([int]$n) {
  $bytes = New-Object byte[] $n
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
}

# --- read secret values out of the local .env ---
$envMap = @{}
Get-Content .env | ForEach-Object {
  if ($_ -match '^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)$') {
    $envMap[$matches[1]] = $matches[2].Trim()
  }
}

# --- the full env var set Vercel needs ---
$vars = [ordered]@{
  TURSO_DATABASE_URL = $TursoUrl
  TURSO_AUTH_TOKEN   = $TursoToken
  ADMIN_PASSWORD     = $AdminPassword
  SECRET_KEY         = (Rand 48)
  CRON_TOKEN         = (Rand 32)
  SCHEDULER_ENABLED  = "0"
  FLASK_ENV          = "production"
  BASE_URL           = $BaseUrl
  UPLOAD_FOLDER      = "/tmp/uploads/audio"
  ADMIN_EMAIL        = $envMap["ADMIN_EMAIL"]
  ADMIN_NAME         = "Father"
  MAIL_DEFAULT_SENDER  = $envMap["MAIL_DEFAULT_SENDER"]
  MAIL_USERNAME        = $envMap["MAIL_USERNAME"]
  GOOGLE_CLIENT_ID     = $envMap["GOOGLE_CLIENT_ID"]
  GOOGLE_CLIENT_SECRET = $envMap["GOOGLE_CLIENT_SECRET"]
  YOUTUBE_API_KEY      = $envMap["YOUTUBE_API_KEY"]
  YOUTUBE_CHANNEL_ID   = $envMap["YOUTUBE_CHANNEL_ID"]
  TURNSTILE_SITE_KEY   = $envMap["TURNSTILE_SITE_KEY"]
  TURNSTILE_SECRET     = $envMap["TURNSTILE_SECRET"]
}

Write-Host "==> 1/4  Linking the Vercel project (accept defaults)..." -ForegroundColor Cyan
vercel link --yes | Out-Host

Write-Host "==> 2/4  Setting $($vars.Count) environment variables..." -ForegroundColor Cyan
foreach ($k in $vars.Keys) {
  $v = $vars[$k]
  if ([string]::IsNullOrWhiteSpace($v)) { Write-Host "    skip $k (empty)"; continue }
  # remove any existing value, then add (idempotent)
  vercel env rm $k production --yes 2>$null | Out-Null
  $v | vercel env add $k production 2>$null | Out-Null
  Write-Host "    set  $k"
}

Write-Host "==> 3/4  Pushing latest commit to GitHub..." -ForegroundColor Cyan
git push origin main 2>$null
if ($LASTEXITCODE -ne 0) { Write-Host "    (git push skipped/failed — continuing; Vercel deploys from local upload)" -ForegroundColor Yellow }

Write-Host "==> 4/4  Deploying to production..." -ForegroundColor Cyan
vercel --prod --yes | Out-Host

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " Deployed. Open the URL above. The owner login is:" -ForegroundColor Green
Write-Host "   email:    $($vars['ADMIN_EMAIL'])"
Write-Host "   password: (the one you passed)"
Write-Host " After logging in once, remove ADMIN_PASSWORD:" -ForegroundColor Yellow
Write-Host "   vercel env rm ADMIN_PASSWORD production --yes  ;  vercel --prod --yes"
Write-Host "============================================================" -ForegroundColor Green

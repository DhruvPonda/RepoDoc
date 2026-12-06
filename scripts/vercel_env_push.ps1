# Copies RepoDoc's production settings from your local .env to the linked Vercel project.
# Run from the project folder after `npx vercel login` and `npx vercel link`:
#     powershell -ExecutionPolicy Bypass -File scripts\vercel_env_push.ps1
# Values are sent straight from this machine to Vercel; nothing is printed.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Only these keys go to production. DATABASE_URL is NOT copied: Vercel's Neon integration provides it,
# and your local one points at your own PC. DJANGO_DEBUG is never copied (production is always off).
$secretKeys = @('GROQ_API_KEY_1', 'GROQ_API_KEY_2', 'GROQ_API_KEYS', 'NVIDIA_API_KEY', 'NVIDIA_API_KEYS',
                'GITHUB_TOKEN', 'EMAIL_HOST_PASSWORD')
$configKeys = @('GROQ_MODEL', 'GROQ_FALLBACK_MODELS', 'GROQ_REASONING_EFFORT', 'GROQ_CONTEXT_CHARS', 'GROQ_MAX_TOKENS',
                'NVIDIA_MODEL', 'NVIDIA_THINKING', 'NVIDIA_CONTEXT_CHARS', 'NVIDIA_MAX_TOKENS',
                'SITE_URL', 'SITE_OPERATOR', 'CONTACT_EMAIL', 'LEGAL_JURISDICTION', 'AI_ACTIONS_PER_HOUR',
                'EMAIL_HOST', 'EMAIL_PORT', 'EMAIL_HOST_USER', 'EMAIL_USE_TLS', 'DEFAULT_FROM_EMAIL')

$values = @{}
Get-Content -Encoding UTF8 '.env' | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith('#') -and $line.Contains('=')) {
        $i = $line.IndexOf('=')
        $k = $line.Substring(0, $i).Trim()
        $v = $line.Substring($i + 1).Trim().Trim('"').Trim("'")
        if ($v) { $values[$k] = $v }
    }
}

function Push-Var($name, $value, $sensitive) {
    $flag = '--no-sensitive'
    if ($sensitive) { $flag = '--sensitive' }
    $previousErrorActionPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $output = npx --yes vercel env add $name --environment production --force --yes $flag --value $value 2>&1 | Out-String
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousErrorActionPreference
    }
    if ($exitCode -ne 0) {
        $details = $output.Trim()
        if ($details) { throw "Could not set $name. Vercel reported:`n$details" }
        throw "Could not set $name (is the project linked? run: npx vercel link)"
    }
    Write-Host "  set $name" -ForegroundColor Green
}

Write-Host 'Pushing RepoDoc settings to Vercel (production)...'
# A fresh secret key for production, different from your local one.
$secret = & .\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
Push-Var 'DJANGO_SECRET_KEY' $secret.Trim() $true

foreach ($k in $secretKeys) { if ($values.ContainsKey($k)) { Push-Var $k $values[$k] $true } }
foreach ($k in $configKeys) { if ($values.ContainsKey($k)) { Push-Var $k $values[$k] $false } }

$missing = @()
if (-not $values.ContainsKey('GITHUB_TOKEN')) { $missing += 'GITHUB_TOKEN (strongly recommended: without it all visitors share 60 GitHub requests per hour)' }
if (-not $values.ContainsKey('CONTACT_EMAIL')) { $missing += 'CONTACT_EMAIL (shown on the Privacy Policy and Terms)' }
if (-not $values.ContainsKey('EMAIL_HOST')) { $missing += 'EMAIL_HOST and friends (password-reset emails are not sent without SMTP)' }
if ($missing.Count) {
    Write-Host "`nNot set yet (add them to .env and run this again, or in the Vercel dashboard):" -ForegroundColor Yellow
    $missing | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
}
Write-Host "`nDone. DATABASE_URL comes from the Neon integration." -ForegroundColor Cyan

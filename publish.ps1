# publish.ps1 -- Build trip outputs and deploy to Netlify.
#
# One-time setup:
#   npm install -g netlify-cli
#   netlify login                         # browser auth
#   cd S:\James\Programming\france-trip
#   netlify init                          # link this folder to a new Netlify site
#                                         # choose "Create & configure a new site"
#                                         # publish directory: dist
#                                         # build command: (leave blank)
#
# After that:
#   .\publish.ps1                          # fetch routes (if cache miss) + build + deploy
#   .\publish.ps1 -SkipFetch               # skip OSRM (use cached routes only)
#   .\publish.ps1 -SkipBuild -SkipFetch    # deploy current dist/ only
#   .\publish.ps1 -DraftOnly               # preview URL, not the live site

[CmdletBinding()]
param(
    [switch]$SkipFetch,
    [switch]$SkipBuild,
    [switch]$DraftOnly
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

function Step($msg) {
    Write-Host ""
    Write-Host "==> $msg" -ForegroundColor Cyan
}

if (-not $SkipFetch) {
    Step "Fetching road routes from OSRM (cache hits are free)"
    python routes.py
}

if (-not $SkipBuild) {
    Step "Building HTML + KML from trip.json"
    python build_map.py
}

Step "Staging dist/ for deploy"
$dist = Join-Path $here "dist"
if (Test-Path $dist) { Remove-Item -Recurse -Force $dist }
New-Item -ItemType Directory -Path $dist | Out-Null

# index.html so the site root serves the map directly
Copy-Item (Join-Path $here "france_trip.html") (Join-Path $dist "index.html")
# Keep the KML reachable at /france_trip.kml so the download link in the HTML resolves
Copy-Item (Join-Path $here "france_trip.kml") (Join-Path $dist "france_trip.kml")

# Add a tiny _redirects so a friend hitting /map or /trip lands on the home page too
$redirects = @"
/map     /  301
/trip    /  301
"@
Set-Content -Path (Join-Path $dist "_redirects") -Value $redirects -Encoding UTF8

Step "Deploying to Netlify"
$deployArgs = @("deploy", "--dir=dist")
if (-not $DraftOnly) { $deployArgs += "--prod" }

# netlify-cli writes the URL to stdout; surface it loudly at the end
& netlify @deployArgs
if ($LASTEXITCODE -ne 0) {
    Write-Host "Netlify CLI failed (exit $LASTEXITCODE). Common fixes:" -ForegroundColor Red
    Write-Host "  - run 'netlify login' if you've never authenticated"
    Write-Host "  - run 'netlify init' to link this folder to a site"
    Write-Host "  - run 'npm install -g netlify-cli' if the command isn't found"
    exit $LASTEXITCODE
}

Step "Done."

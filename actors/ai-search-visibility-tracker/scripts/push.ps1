# Windows version of push.sh: vendor the pinned core, push the Actor to Apify (stays private), remove the copy.
# Usage, from the Actor folder:  powershell -ExecutionPolicy Bypass -File .\scripts\push.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$core = Join-Path $root "..\..\core"
$want = ((Get-Content (Join-Path $root "core.lock") -Raw).Trim() -split "==")[1]
$got = (Select-String -Path (Join-Path $core "pyproject.toml") -Pattern '^version\s*=\s*"(.*)"').Matches[0].Groups[1].Value
if ($want -ne $got) { throw "core is $got but core.lock pins $want" }
$dest = Join-Path $root "_core"
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
New-Item -ItemType Directory $dest | Out-Null
Copy-Item (Join-Path $core "pyproject.toml") $dest
Copy-Item -Recurse (Join-Path $core "sv_core") $dest
Get-ChildItem $dest -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Write-Host "vendored sv-core $got"
Push-Location $root
try { npx.cmd apify push @args } finally { Pop-Location; Remove-Item -Recurse -Force $dest }

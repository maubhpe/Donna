# Copy the Donna Word manifest into a local catalog folder next to this script.
# Does not talk to Microsoft 365. Does not print usernames or machine ids.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$catalog = Join-Path $here "catalog"
New-Item -ItemType Directory -Force -Path $catalog | Out-Null
Copy-Item (Join-Path $here "manifest.xml") (Join-Path $catalog "DonnaManifest.xml") -Force
Write-Output "Copied manifest into apps/web/office/catalog."
Write-Output "In Word: File > Options > Trust Center > Trusted Add-in Catalogs."
Write-Output "Add the catalog folder path, enable Show in Menu, restart Word."
Write-Output "Then Insert > My Add-ins > Shared Folder > Donna."
Write-Output "The task pane URL comes from the manifest SourceLocation (local API)."

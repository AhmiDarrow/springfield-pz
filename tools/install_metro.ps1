# Install the Springfield metro map for a test (pre-flight P4).
#
#   pwsh -File tools\install_metro.ps1            # dry run: says what it would do, changes nothing
#   pwsh -File tools\install_metro.ps1 -Apply     # do it
#
# The only script that writes into the game's folders: the Python tools refuse
# them (tools/lots_target.py) and stay that way. This one:
#   1. refuses while ProjectZomboid64 is running;
#   2. checks the new map folder is whole (map.info, lot headers, packs, chunkdata);
#   3. moves the installed map folder and the mod's other files into a dated backup
#      OUTSIDE media\maps (a folder left in maps would load as a second map);
#   4. copies the new map in as "<name>.new", then renames it into place;
#   5. syncs the mod's Lua, scripts and jar (tools/sync_mod.py) into a staging copy
#      of the mod (never the game folder), then copies that over the Workshop mod.
# Any failure before step 4's rename leaves the installed map as it was; after
# it, -Restore <backup folder> puts the backup back.
#
# Test against a fake game folder: -WorkshopMod <dir> -BackupRoot <dir>.

param(
  [switch]$Apply,
  [string]$Source = (Join-Path (Split-Path $PSScriptRoot -Parent) 'output\metro\Springfield, Missouri\media\maps\Springfield, Missouri'),
  [string]$WorkshopMod = (Join-Path $env:USERPROFILE 'Zomboid\Workshop\SpringfieldMO\Contents\mods\SpringfieldMO'),
  [string]$BackupRoot = (Join-Path $env:USERPROFILE 'Zomboid\SpringfieldMO_backups'),
  [string]$Restore = '',
  [int]$MinCells = 1000          # the metro has ~27,000; tests pass a small number
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$MapName = 'Springfield, Missouri'
$MapsDir = Join-Path $WorkshopMod 'common\media\maps'
$Installed = Join-Path $MapsDir $MapName
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

function Say([string]$m) { Write-Host ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m) }
function Fail([string]$m, [int]$code = 1) { Say "REFUSED: $m"; exit $code }

if (Get-Process -Name 'ProjectZomboid64' -ErrorAction SilentlyContinue) {
  Fail 'ProjectZomboid64 is running. Quit the game, then run this again.' 3
}
if (-not (Test-Path -LiteralPath $WorkshopMod)) { Fail "no mod folder at $WorkshopMod" }

if ($Restore) {
  $bmap = Join-Path $Restore $MapName
  if (-not (Test-Path -LiteralPath $bmap)) { Fail "no map in backup $Restore" }
  Say "restore: $bmap -> $Installed"
  if ($Apply) {
    if (Test-Path -LiteralPath $Installed) {
      Move-Item -LiteralPath $Installed -Destination (Join-Path $BackupRoot "replaced-by-restore-$Stamp") -Force
    }
    Move-Item -LiteralPath $bmap -Destination $Installed
    Say 'restored'
  }
  exit 0
}

# 2. The new map is whole.
if (-not (Test-Path -LiteralPath (Join-Path $Source 'map.info'))) { Fail "no map.info in $Source" }
$headers = @(Get-ChildItem -LiteralPath $Source -Filter '*.lotheader' -File)
$packs = @(Get-ChildItem -LiteralPath $Source -Filter 'world_*.lotpack' -File)
if ($headers.Count -lt $MinCells) { Fail "only $($headers.Count) lot headers in $Source (the metro has ~27,000)" }
if ($packs.Count -ne $headers.Count) { Fail "$($headers.Count) headers but $($packs.Count) packs in $Source" }
$srcGB = [math]::Round(((Get-ChildItem -LiteralPath $Source -File | Measure-Object Length -Sum).Sum) / 1GB, 1)
$free = [math]::Round((Get-PSDrive ($WorkshopMod.Substring(0, 1))).Free / 1GB, 1)
Say "new map: $($headers.Count) cells, $srcGB GB; $free GB free on the game's drive"
if ($free -lt ($srcGB + 5)) { Fail "not enough free space ($free GB) for $srcGB GB plus 5 GB" }

$backup = Join-Path $BackupRoot $Stamp
$staging = Join-Path $Root "output\metro\install\SpringfieldMO"
Say "backup to:  $backup  (outside media\maps)"
Say "staging:    $staging"
Say "installed:  $Installed"
if (-not $Apply) { Say 'dry run: nothing changed. Add -Apply to install.'; exit 0 }

New-Item -ItemType Directory -Force -Path $backup | Out-Null

# 5a. Stage the mod (without its maps) and sync our files into the stage.
if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
New-Item -ItemType Directory -Force -Path $staging | Out-Null
robocopy $WorkshopMod $staging /E /XD $MapsDir /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "robocopy staging failed ($LASTEXITCODE)" }
$env:SPRINGFIELD_MOD = $staging
& py -3 -I (Join-Path $Root 'tools\sync_mod.py') --mod-root $staging
if ($LASTEXITCODE -ne 0) { Fail "sync_mod into the stage failed ($LASTEXITCODE); the game folder is untouched" }

# Keep the extended Square sheet and the cave wall textures in step with SpringfieldDisplays.lua.
& py -3 -I (Join-Path $Root 'tools\stage_landmarks.py')
if ($LASTEXITCODE -ne 0) { Fail "landmark packs failed in staging; the game folder is untouched" }

# 3. Back up the mod's files (not maps) and the installed map.
robocopy $WorkshopMod (Join-Path $backup 'mod') /E /XD $MapsDir /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "robocopy mod backup failed ($LASTEXITCODE); the game folder is untouched" }

# 4. The new map in as .new, then the swap.
$new = "$Installed.new"
if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force }
robocopy $Source $new /E /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue; Fail "copying the new map failed ($LASTEXITCODE); the installed map is untouched" }
$got = @(Get-ChildItem -LiteralPath $new -Filter '*.lotheader' -File).Count
if ($got -ne $headers.Count) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "copied $got of $($headers.Count) headers; the installed map is untouched" }
# 4b. Tile names in the game's spelling, on the new copy only (tools/unpad_names.py: the
#     underground tools' zero-padded names are missing tiles in the game; the build's lots keep them).
& py -3 -I (Join-Path $Root 'tools\unpad_names.py') $new --write --backup (Join-Path $backup 'padded_headers')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "unpad_names failed ($LASTEXITCODE); the installed map is untouched" }
#     And no water edge tiles on paved squares (tools/dry_paving.py: a road beside water read as river).
& py -3 -I (Join-Path $Root 'tools\dry_paving.py') $new --write --backup (Join-Path $backup 'wet_paving_packs')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "dry_paving failed ($LASTEXITCODE); the installed map is untouched" }
#     And no street light's head on the ground, no street light on a carriageway (tools/short_lights.py:
#     KnoxMap lays its street lamps as the head tile alone, every 18 squares along both sides of every road).
& py -3 -I (Join-Path $Root 'tools\short_lights.py') $new --write --backup (Join-Path $backup 'short_light_packs')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "short_lights failed ($LASTEXITCODE); the installed map is untouched" }
#     And no street past the map's cells (tools/clip_streets.py: the in-game map named streets over
#     empty land and the game refused 2,203 road zones past its grid at every load).
& py -3 -I (Join-Path $Root 'tools\clip_streets.py') $new --write --backup (Join-Path $backup 'wide_streets')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "clip_streets failed ($LASTEXITCODE); the installed map is untouched" }
#     And the top piece on every bridge ramp (tools/ramp_tops.py: every ramp stopped at 95 % of the
#     climb), then drives and alleys off the maps' streets (tools/quiet_map.py, after clip_streets).
& py -3 -I (Join-Path $Root 'tools\ramp_tops.py') $new --write --backup (Join-Path $backup 'ramp_cells')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "ramp_tops failed ($LASTEXITCODE); the installed map is untouched" }
& py -3 -I (Join-Path $Root 'tools\quiet_map.py') $new --write --backup (Join-Path $backup 'cluttered_maps')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "quiet_map failed ($LASTEXITCODE); the installed map is untouched" }
#     And the parks that are only a name get their walks, benches and playground (tools/make_parks.py).
& py -3 -I (Join-Path $Root 'tools\make_parks.py') $new --write --backup (Join-Path $backup 'park_cells')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "make_parks failed ($LASTEXITCODE); the installed map is untouched" }
#     And bare rooms get their kind's pieces, the malls their seating islands and fountain (tools/furnish_rooms.py).
& py -3 -I (Join-Path $Root 'tools\furnish_rooms.py') $new --write --backup (Join-Path $backup 'bare_rooms')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "furnish_rooms failed ($LASTEXITCODE); the installed map is untouched" }
#     And street lights thinned to the base game's rate (tools/thin_lights.py), the in-game map's town
#     roads at the towns' scale (tools/narrow_map_roads.py, after quiet_map).
& py -3 -I (Join-Path $Root 'tools\thin_lights.py') $new --write --backup (Join-Path $backup 'crowded_lights')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "thin_lights failed ($LASTEXITCODE); the installed map is untouched" }
& py -3 -I (Join-Path $Root 'tools\narrow_map_roads.py') $new --write --backup (Join-Path $backup 'wide_town_map')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "narrow_map_roads failed ($LASTEXITCODE); the installed map is untouched" }
#     And plant on the flat roofs (tools/roof_plant.py): ducting, fans, pipes and vents among the generator's cubes.
& py -3 -I (Join-Path $Root 'tools\roof_plant.py') $new --write --backup (Join-Path $backup 'bare_roofs')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "roof_plant failed ($LASTEXITCODE); the installed map is untouched" }
#     And the underground in rock with lamps, the Kearney gate in its headhouse and yard (tools/polish_underground.py:
#     the cave build's wood floor and sheet-metal walls; needs the SpringfieldCaves pack, tools/make_cave_tiles.py).
& py -3 -I (Join-Path $Root 'tools\polish_underground.py') $new --write --backup (Join-Path $backup 'underground_cells')
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "polish_underground failed ($LASTEXITCODE); the installed map is untouched" }
#     And what the build of 2026-11-22 still holds: zone blocks run together in objects.lua (the game
#     loads no zone at all) and stations stamped without their roof. A build by the fixed tools has neither.
& py -3 -I (Join-Path $Root 'tools\zone_block.py') (Join-Path $new 'objects.lua') --write
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "zone_block failed ($LASTEXITCODE); the installed map is untouched" }
& py -3 -I (Join-Path $Root 'tools\town_stations.py') --roofs $new --write
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "town_stations --roofs failed ($LASTEXITCODE); the installed map is untouched" }
# The lot tools only write to local staging. Copy back the verified changed pairs.
$cityTool = Join-Path $Root 'tools\city_landmarks.py'
$cityCells = & py -3 -I $cityTool --list-cells
if ($LASTEXITCODE -ne 0) { Fail "Could not list landmark cells" }
$cityStage = Join-Path $Root ('output\metro\city-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $cityStage | Out-Null
foreach ($cell in $cityCells) {
    $header = Join-Path $new "$cell.lotheader"
    if (Test-Path -LiteralPath $header) {
        Copy-Item -LiteralPath $header,(Join-Path $new "world_$cell.lotpack") -Destination $cityStage -ErrorAction Stop
    }
}
$priorLots = $env:SPRINGFIELD_LOTS
try {
    $env:SPRINGFIELD_LOTS = $cityStage
    $report = Join-Path $cityStage 'placements.json'
    & py -3 -I $cityTool --write --report $report
    if ($LASTEXITCODE -ne 0) { Fail "Landmark placement failed. Installed map untouched" }
    foreach ($cell in (Get-Content -Raw -LiteralPath $report | ConvertFrom-Json).cells) {
        Copy-Item -LiteralPath (Join-Path $cityStage "$cell.lotheader"),(Join-Path $cityStage "world_$cell.lotpack") -Destination $new -ErrorAction Stop
    }
} finally {
    $env:SPRINGFIELD_LOTS = $priorLots
}

#     A gate, not a mend: no chunk that holds a roof, a storey or a cave may have an empty ground square
#     (the game clears such a chunk's other levels: tools/whole_chunks.py). pack_ground keeps them whole.
& py -3 -I (Join-Path $Root 'tools\whole_chunks.py') $new --jobs 6
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $new -Recurse -Force; Fail "the new map has chunks the game would clear (whole_chunks, exit $LASTEXITCODE); pack it with the fixed pack_ground. The installed map is untouched" }
if (Test-Path -LiteralPath $Installed) { Move-Item -LiteralPath $Installed -Destination (Join-Path $backup $MapName) }
Move-Item -LiteralPath $new -Destination $Installed
Say "map installed; old map in $backup"

# 5b. The staged mod files over the Workshop mod (maps left alone).
robocopy $staging $WorkshopMod /E /XD (Join-Path $staging 'common\media\maps') /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "copying the mod files failed ($LASTEXITCODE); map installed, restore the mod files from $backup\mod" }
Say "mod files synced. Backup: $backup  (restore the map with -Restore `"$backup`" -Apply)"
exit 0

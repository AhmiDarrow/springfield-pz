# Fold the metro worktree into the main checkout, so the repo is one folder.
#
#   pwsh -File tools\fold_metro_worktree.ps1           dry run: say what would move, change nothing
#   pwsh -File tools\fold_metro_worktree.ps1 -Apply    do it
#
# Run it from the main checkout (the repository root),
# with the game closed and nothing running in the worktree.
#
# What it does, in order:
#   1. Checks: this is the main checkout; the worktree is one of its worktrees; the
#      worktree has no uncommitted work; its commit is already in your local master
#      (pull master first). Nothing touches the network. Every step prints a timed
#      line, and the long walk prints a progress line every 5,000 items.
#   2. Moves every git-ignored file of the worktree (the generated metro map in
#      tools\knoxmap\KnoxMap\output\SpringfieldMetro, output\metro, caches, logs ...)
#      to the same place in the main checkout. Folders the main checkout lacks are
#      moved whole (a rename on the same drive: instant). Where both have the same
#      file, the main checkout's copy stays and the worktree's goes to
#      output\worktree_leftovers\ so nothing is deleted. Look there, then delete it.
#   3. Removes the worktree (git worktree remove, no --force: it fails rather than
#      delete anything left), puts the main checkout on master, pulls, and deletes
#      the merged local rebuild-metro branch.
#
# Exit codes: 0 done (or dry run), 2 refused, 3 the game is running.
param(
    [string]$Worktree,
    [switch]$Apply
)
$ErrorActionPreference = 'Stop'

$main = (Resolve-Path (Split-Path -Parent $PSScriptRoot)).Path
if (-not $Worktree) { $Worktree = "$main-metro" }
$leftovers = Join-Path $main 'output\worktree_leftovers'
$dry = -not $Apply
$moved = 0; $kept = 0; $seen = 0
$log = Join-Path $main 'output\fold_metro_worktree.log'
$clock = [Diagnostics.Stopwatch]::StartNew()
function Step([string]$what) { "[{0,6:n1}s] {1}" -f $clock.Elapsed.TotalSeconds, $what }

# Not named "Git": PowerShell names ignore case, so a function "Git" would
# shadow git.exe and call itself forever.
function Invoke-Git([string]$Dir) {
    # stderr goes to the console (git writes progress there); only stdout is returned.
    $out = & git.exe -C $Dir -c core.quotepath=off @args
    if ($LASTEXITCODE) { throw "git -C $Dir $($args -join ' ') failed (exit $LASTEXITCODE)" }
    return $out
}
function Norm([string]$p) { return ([IO.Path]::GetFullPath(($p -replace '/', '\'))).TrimEnd('\').ToLowerInvariant() }
function Refuse([string]$why) { "REFUSED: $why"; exit 2 }

# ---- 1. checks (all local: nothing here touches the network)
Step "checking $main and $Worktree"
if (-not (Test-Path -LiteralPath $Worktree)) { Refuse "no worktree at $Worktree (already folded?)" }
$Worktree = (Resolve-Path -LiteralPath $Worktree).Path

# In the main checkout the git folder and the common git folder are the same;
# in a worktree the git folder is .git\worktrees\<name>.
$gitDir = Invoke-Git $main rev-parse --path-format=absolute --git-dir
$common = Invoke-Git $main rev-parse --path-format=absolute --git-common-dir
if ((Norm $gitDir) -ne (Norm $common)) {
    Refuse "$main is not the main checkout (run this script from the main checkout's tools folder)"
}
$listed = (Invoke-Git $main worktree list --porcelain) | Where-Object { $_ -like 'worktree *' } |
    ForEach-Object { Norm $_.Substring(9) }
if ($listed -notcontains (Norm $Worktree)) {
    Refuse "$Worktree is not a worktree of $main. If you moved it, run: git -C `"$main`" worktree repair `"$Worktree`""
}
Step 'checking the worktree for uncommitted changes'
# Tracked files only (fast). New untracked files are caught at the end:
# git worktree remove refuses while any are left, and deletes nothing.
$dirty = Invoke-Git $Worktree status --porcelain --untracked-files=no
if ($dirty) { Refuse "the worktree has uncommitted work:`n$($dirty -join "`n")`nCommit and merge it first." }
Step 'checking the worktree commit is in master (pull master first)'
& git.exe -C $Worktree merge-base --is-ancestor HEAD master
if ($LASTEXITCODE) { Refuse "the worktree's commit is not in your local master. Run: git -C `"$main`" pull origin master" }

# A process that has exited but still holds a handle shows with a few KB; only real memory is the game.
$pz = Get-Process -Name ProjectZomboid64 -ErrorAction SilentlyContinue | Where-Object { $_.WorkingSet64 -gt 50MB }
if ($pz) { 'REFUSED: Project Zomboid is running. Quit it first.'; exit 3 }

# ---- 2. move the ignored files
function Tick {
    $script:seen++
    if ($script:seen % 5000 -eq 0) { Step "  ... $($script:seen) items looked at ($($script:moved) to move, $($script:kept) both have)" }
}
function Move-Into([string]$Src, [string]$Dst, [string]$Rel) {
    Tick
    $dstExists = [IO.Directory]::Exists($Dst) -or [IO.File]::Exists($Dst)
    if (-not $dstExists) {
        "  move  $Rel"
        if (-not $dry) {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Dst) | Out-Null
            Move-Item -LiteralPath $Src -Destination $Dst
        }
        $script:moved++
        return
    }
    if ([IO.Directory]::Exists($Src) -and [IO.Directory]::Exists($Dst)) {
        foreach ($child in [IO.Directory]::EnumerateFileSystemEntries($Src)) {
            $name = [IO.Path]::GetFileName($child)
            Move-Into $child ([IO.Path]::Combine($Dst, $name)) ([IO.Path]::Combine($Rel, $name))
        }
        return
    }
    # Both have it: keep the main checkout's, set the worktree's aside. Listed in
    # the log, not on screen (there can be many thousands).
    $script:keptList.Add($Rel)
    if (-not $dry) {
        $aside = Join-Path $leftovers $Rel
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $aside) | Out-Null
        Move-Item -LiteralPath $Src -Destination $aside
    }
    $script:kept++
}

"Main checkout: $main"
"Worktree:      $Worktree"
if ($dry) { 'Dry run (add -Apply to do it):' }
Step 'listing the worktree''s ignored files'
$keptList = [Collections.Generic.List[string]]::new()
$ignored = (Invoke-Git $Worktree status --ignored --porcelain=v1 --untracked-files=normal) | Where-Object { $_ -like '!! *' } |
    ForEach-Object { $_.Substring(3).Trim('"').TrimEnd('/') -replace '/', '\' }
Step "$(@($ignored).Count) ignored entries; working out the moves"
foreach ($rel in $ignored) {
    Move-Into (Join-Path $Worktree $rel) (Join-Path $main $rel) $rel
}
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $log) | Out-Null
$keptList | Set-Content -LiteralPath $log -Encoding utf8
Step "$moved to move, $kept both have (the main checkout's copy stays; list in $log)"

foreach ($name in 'SPRINGFIELD_LOTS', 'SPRINGFIELD_MOD', 'SPRINGFIELD_PROJECT') {
    $v = [Environment]::GetEnvironmentVariable($name, 'User')
    if ($v -and (Norm $v).StartsWith((Norm $Worktree))) {
        $new = $main + $v.Substring($Worktree.Length)
        "NOTE: your user variable $name points into the worktree. Point it at the main checkout:"
        "  [Environment]::SetEnvironmentVariable('$name', '$new', 'User')"
    }
}
if ($dry) { exit 0 }

# ---- 3. remove the worktree, main checkout on master
Invoke-Git $main worktree remove $Worktree | Out-Null
Invoke-Git $main worktree prune | Out-Null
Invoke-Git $main switch master | Out-Null
Invoke-Git $main pull --ff-only origin master | Out-Null
& git.exe -C $main branch -d rebuild-metro 2>$null | Out-Null
"Done. The worktree is gone; $main is on master."
if ($kept) { "Check output\worktree_leftovers ($kept items), then delete it." }

# ModelGen's setup runs this after copying the program files. It checks the PC and installs only
# what is missing:
#   1. ClaudeIn   - ModelGen reaches Claude only through it. When it is missing, the setup of the
#                   latest release of -ClaudeInRepo (GitHub) is downloaded and run with its window.
#   2. Python 3.14 - used if found; otherwise python.org's installer is downloaded, its digital
#                   signature checked, and installed quietly for this user only.
#   3. Packages   - ModelGen's own environment in .venv, with the packages from requirements.txt
#                   and the ClaudeIn client the setup carries.
#   4. Blender    - an installed Blender 5.2 or newer is used; otherwise (none, or an older one)
#                   Blender 5.2 (blender.org) is downloaded, checked against blender.org's SHA-256
#                   and unpacked into ModelGen's blender\ folder. The person's own Blender is left alone.
#   5. Motion from words - optional (config.yaml characters.text_motion): the QtMesh T2M model's files
#                   (about 740 MB, Hugging Face, each checked against its SHA-256) go into
#                   data\text_motion\qtmesh_t2m, with ONNX Runtime and llama.cpp's Python package.
#                   When this step fails the setup still finishes: ModelGen then uses library clips.
# Then it writes installed.json, which marks this folder as an installed copy (for auto-update).
# Windows PowerShell 5.1. Exit code 0 = ready, anything else = something is missing (see install.log).

param(
    [Parameter(Mandatory = $true)][string]$AppDir,
    [string]$Version = "",
    [string]$ClaudeInRepo = "ikverse/ClaudeIn"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest is many times slower with its progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$PythonVersion = "3.14.6"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-amd64.exe"
$BlenderUrl = "https://download.blender.org/release/Blender5.2/blender-5.2.3-windows-x64.zip"
$BlenderSha256 = "723f08a4401502561eb763cdeacf8745b31e5f3f154d287d3830d97cf75dc2fb"
$BlenderMinimum = [version]"5.2"   # ModelGen is built and tested on Blender 5.2
$ClaudeInWaitS = 120               # how long to wait for a just-installed ClaudeIn to start
$Log = Join-Path $AppDir "install.log"
$Temp = Join-Path $env:TEMP "modelgen-setup"
New-Item -ItemType Directory -Force $Temp | Out-Null

function Say([string]$text) {
    Write-Host $text
    Add-Content -Path $Log -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text) -Encoding UTF8
}

function Fail([string]$text) {
    Say "STOPPED: $text"
    exit 1
}

function Download([string]$url, [string]$dest) {
    Say "Downloading $url ..."
    $part = "$dest.part"
    Invoke-WebRequest -Uri $url -OutFile $part -UseBasicParsing -UserAgent "ModelGen-setup"
    Move-Item -Force $part $dest
}

Say "ModelGen $Version setup: checking this PC"

# --- 1. ClaudeIn ----------------------------------------------------------------------------------
$claudeinJson = Join-Path $env:USERPROFILE ".claudein\local.json"
if (-not (Test-Path $claudeinJson)) {
    Say "ClaudeIn is not installed. Looking for it on GitHub ($ClaudeInRepo) ..."
    try {
        $release = Invoke-RestMethod -Uri "https://api.github.com/repos/$ClaudeInRepo/releases/latest" `
                                     -UserAgent "ModelGen-setup" -Headers @{ Accept = "application/vnd.github+json" }
    } catch {
        Fail "ClaudeIn isn't installed, and no ClaudeIn download was found on GitHub (none published yet, or no internet). Install ClaudeIn, then run ModelGen's setup again."
    }
    # only ClaudeIn's own installer, only from this repository's release downloads
    $asset = $release.assets | Where-Object { $_.name -match '^ClaudeIn-Setup-[0-9][0-9A-Za-z.\-]*\.exe$' } | Select-Object -First 1
    $prefix = "https://github.com/$ClaudeInRepo/releases/download/"
    if (-not $asset -or -not $asset.browser_download_url.StartsWith($prefix)) {
        Fail "ClaudeIn's latest release ($($release.tag_name)) has no installer. Install ClaudeIn, then run ModelGen's setup again."
    }
    $setup = Join-Path $Temp $asset.name
    Download $asset.browser_download_url $setup
    Say "Running ClaudeIn's setup ($($asset.name)). Choose its options and sign in to Claude there."
    $p = Start-Process -FilePath $setup -Wait -PassThru
    if ($p.ExitCode -ne 0) { Fail "ClaudeIn's setup did not finish (code $($p.ExitCode)). Run ModelGen's setup again to retry." }
    Say "Waiting for ClaudeIn to start ..."
    for ($i = 0; $i -lt $ClaudeInWaitS -and -not (Test-Path $claudeinJson); $i++) { Start-Sleep -Seconds 1 }
}
if (Test-Path $claudeinJson) {
    try {
        $port = (Get-Content $claudeinJson -Raw | ConvertFrom-Json).port
        $listening = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
        if ($listening) { Say "ClaudeIn: found and running." }
        else { Say "ClaudeIn: found, but not running now. Start it before using ModelGen." }
    } catch {
        Say "ClaudeIn: found (could not tell whether it is running)."
    }
} else {
    Say "ClaudeIn: installed, but it has not started yet. Start ClaudeIn (from the Start menu) before using ModelGen."
}

# --- 2. Python 3.14 -------------------------------------------------------------------------------
function Find-Python {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python314\python.exe"),
        "C:\Python314\python.exe",
        (Join-Path $env:ProgramFiles "Python314\python.exe")
    )
    foreach ($c in $candidates) { if (Test-Path $c) { return $c } }
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        try {
            $exe = & $py.Source -3.14 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe.Trim())) { return $exe.Trim() }
        } catch { }
    }
    return $null
}

$python = Find-Python
if ($python) {
    Say "Python 3.14: found ($python)."
} else {
    $setup = Join-Path $Temp "python-$PythonVersion-amd64.exe"
    Download $PythonUrl $setup
    $sig = Get-AuthenticodeSignature $setup
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "Python Software Foundation") {
        Remove-Item -Force $setup
        Fail "The Python installer's digital signature did not check out, so it was deleted and not run."
    }
    Say "Installing Python $PythonVersion for this user (a minute or two) ..."
    $pyArgs = "/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=1 InstallLauncherAllUsers=0 Include_test=0 Include_doc=0 Shortcuts=0"
    $p = Start-Process -FilePath $setup -ArgumentList $pyArgs -Wait -PassThru
    if ($p.ExitCode -ne 0) { Fail "Python's installer stopped with code $($p.ExitCode)." }
    $python = Find-Python
    if (-not $python) { Fail "Python was installed but could not be found afterwards." }
    Say "Python 3.14: installed ($python)."
}

# --- 3. ModelGen's environment and packages ------------------------------------------------------
$venvPython = Join-Path $AppDir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Say "Making ModelGen's Python environment ..."
    & $python -m venv (Join-Path $AppDir ".venv")
    if ($LASTEXITCODE -ne 0) { Fail "Could not make the Python environment." }
}
$wheel = Get-ChildItem (Join-Path $AppDir "installer\wheels") -Filter "claudein_client-*.whl" | Select-Object -First 1
if (-not $wheel) { Fail "The ClaudeIn client is missing from this setup." }
Say "Installing packages (needs the internet the first time) ..."
& $venvPython -m pip install --disable-pip-version-check --quiet $wheel.FullName
if ($LASTEXITCODE -ne 0) { Fail "Installing the ClaudeIn client failed." }
& $venvPython -m pip install --disable-pip-version-check --quiet -r (Join-Path $AppDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { Fail "Installing the packages failed. Check the internet connection and run the setup again." }
Say "Packages: ready."

# --- 4. Blender -----------------------------------------------------------------------------------
function Blender-Version([string]$exe) {
    # "Blender 5.2.3 LTS" -> 5.2.3; $null when it cannot be told
    try {
        $line = & $exe --version 2>$null | Select-Object -First 1
        if ("$line" -match 'Blender\s+(\d+\.\d+(\.\d+)?)') { return [version]$Matches[1] }
    } catch { }
    return $null
}

$found = & $venvPython -c "import sys; sys.path.insert(0, sys.argv[1]); from modelgen import config; print(config.blender_path())" $AppDir 2>$null
$found = "$found".Trim()
$have = $null
if ($LASTEXITCODE -eq 0 -and $found -and (Test-Path $found)) { $have = Blender-Version $found }
if ($have -and $have -ge $BlenderMinimum) {
    Say "Blender: found $have ($found)."
} else {
    if ($have) { Say "Blender $have is installed, but ModelGen needs $BlenderMinimum or newer. Your Blender is left as it is." }
    elseif ($found) { Say "Blender was found ($found) but its version could not be read." }
    else { Say "Blender is not installed." }
    $zip = Join-Path $Temp "blender-5.2.3-windows-x64.zip"
    if (-not (Test-Path $zip) -or (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $BlenderSha256) {
        Say "Downloading Blender 5.2 from blender.org for ModelGen (about 400 MB) ..."
        Download $BlenderUrl $zip
    }
    if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $BlenderSha256) {
        Remove-Item -Force $zip
        Fail "The Blender download did not match blender.org's SHA-256, so it was deleted."
    }
    Say "Unpacking Blender (a few minutes) ..."
    $target = Join-Path $AppDir "blender"
    $unpack = Join-Path $target "unpack"
    if (Test-Path $unpack) { Remove-Item -Recurse -Force $unpack }
    New-Item -ItemType Directory -Force $unpack | Out-Null
    & tar.exe -xf $zip -C $unpack
    if ($LASTEXITCODE -ne 0) { Fail "Unpacking Blender failed." }
    $inner = Get-ChildItem $unpack -Directory | Select-Object -First 1
    $final = Join-Path $target "Blender 5.2"
    if (Test-Path $final) { Remove-Item -Recurse -Force $final }
    Move-Item $inner.FullName $final
    Remove-Item -Recurse -Force $unpack
    Remove-Item -Force $zip
    if (-not (Test-Path (Join-Path $final "blender.exe"))) { Fail "Blender was unpacked but blender.exe is missing." }
    Say "Blender: installed ($final)."
}

# --- 5. Motion from words (optional) --------------------------------------------------------------
# The files of modelgen\tools\text_motion.py, from one fixed revision of the model's repository.
$MotionBase = "https://huggingface.co/fernandotonon/QtMeshEditor-t2m/resolve/1cbe103858dd1bb392474a9cd0f71fc8bd1d69bd"
$MotionFiles = @(
    @{ name = "t2m-text.json"; path = "qtmesh_t2m/t2m-text.json"; sha = "c850f82603308ccb4a4ba73556c519dd1e2ab38ffa1f8fb0952ac97b1327afd3" },
    @{ name = "ATTRIBUTION.md"; path = "qtmesh_t2m/ATTRIBUTION.md"; sha = "c2040069dd0215bfa1fda5a84f1409964ba55628f048b0014a8641c4100b2818" },
    @{ name = "LICENSES.md"; path = "LICENSES.md"; sha = "81d3a2d45d3be043ddb1fd1ebcfba404cffe272902d7ccbe26baad1cb1ac04d0" },
    @{ name = "LICENSE-Qwen3-Embedding.txt"; path = "qtmesh_t2m/LICENSE-Qwen3-Embedding.txt"; sha = "d5dc751212c17408cc8c00035e2ee502b609803068f2e98f415d098efd0f1e03" },
    @{ name = "t2m-text.onnx"; path = "qtmesh_t2m/t2m-text.onnx"; sha = "679854e2621536c413abafb1ddfdc3c33f8b8d774097c24ceb403799ba610da3" },
    @{ name = "Qwen3-Embedding-0.6B-Q8_0.gguf"; path = "qtmesh_t2m/Qwen3-Embedding-0.6B-Q8_0.gguf"; sha = "06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439" }
)
# llama.cpp's Python package has no Windows build on PyPI; this is its own release's (processor only)
$LlamaWheel = "llama_cpp_python-0.3.36-py3-none-win_amd64.whl"
$LlamaUrl = "https://github.com/abetlen/llama-cpp-python/releases/download/v0.3.36/$LlamaWheel"
$LlamaSha256 = "ae5e88a2cf464e5a2dde7c8898c2d5c71cc24d03cac6396bf7509456bde0b9fb"

function Sha256-Is([string]$file, [string]$sha) {
    return (Test-Path $file) -and ((Get-FileHash $file -Algorithm SHA256).Hash.ToLower() -eq $sha)
}

function Motion-Packages {
    try {
        & $venvPython -c "import llama_cpp, onnxruntime" 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

try {
    $state = & $venvPython -c "import sys; sys.path.insert(0, sys.argv[1]); from modelgen.tools import text_motion as t; print(int(t.switched_on()), int(t.installed()), t.model_dir(), sep='|')" $AppDir 2>$null
    $bits = "$state".Trim().Split("|")
    if ($LASTEXITCODE -ne 0 -or $bits.Count -ne 3) { throw "ModelGen's settings could not be read" }
    if ($bits[0] -ne "1") {
        Say "Motion from words: switched off in config.yaml, so nothing to install."
    } elseif ($bits[1] -eq "1") {
        Say "Motion from words: found."
    } else {
        $modelDir = $bits[2]
        if (-not (Motion-Packages)) {
            $wheelFile = Join-Path $Temp $LlamaWheel
            if (-not (Sha256-Is $wheelFile $LlamaSha256)) { Download $LlamaUrl $wheelFile }
            if (-not (Sha256-Is $wheelFile $LlamaSha256)) {
                Remove-Item -Force $wheelFile
                throw "the llama.cpp package did not match its SHA-256, so it was deleted"
            }
            Say "Installing the packages for motion from words ..."
            & $venvPython -m pip install --disable-pip-version-check --quiet $wheelFile onnxruntime
            if ($LASTEXITCODE -ne 0 -or -not (Motion-Packages)) { throw "its packages could not be installed" }
            Remove-Item -Force $wheelFile
        }
        New-Item -ItemType Directory -Force $modelDir | Out-Null
        foreach ($f in $MotionFiles) {
            $dest = Join-Path $modelDir $f.name
            if (Sha256-Is $dest $f.sha) { continue }
            if ($f.name -like "*.gguf") { Say "Downloading the motion model's text reader (about 640 MB) ..." }
            $got = Join-Path $Temp $f.name
            Download "$MotionBase/$($f.path)" $got
            if (-not (Sha256-Is $got $f.sha)) {
                Remove-Item -Force $got
                throw "$($f.name) did not match its SHA-256, so it was deleted"
            }
            Move-Item -Force $got $dest
        }
        Say "Motion from words: installed ($modelDir)."
    }
} catch {
    Say "Motion from words: not set up ($($_.Exception.Message)). ModelGen works without it: a motion asked for in words takes the closest library clip. Run the setup again to retry."
}

# --- done -----------------------------------------------------------------------------------------
$marker = @{ version = $Version; installed_at = (Get-Date -Format "s") } | ConvertTo-Json
Set-Content -Path (Join-Path $AppDir "installed.json") -Value $marker -Encoding UTF8
Say "ModelGen is ready."
exit 0

[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($PSVersionTable.PSVersion.Major -ge 7) {
    $PSNativeCommandUseErrorActionPreference = $false
}

function Assert-Contains {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Actual,
        [Parameter(Mandatory = $true)]
        [string]$Expected,
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    if (-not $Actual.Contains($Expected, [System.StringComparison]::Ordinal)) {
        throw ($Label + ' did not contain expected text: ' + $Expected)
    }
}

function Assert-Equal {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Actual,
        [Parameter(Mandatory = $true)]
        [string]$Expected,
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    if (-not [string]::Equals($Actual, $Expected, [System.StringComparison]::Ordinal)) {
        throw ($Label + ' differed. Actual: ' + $Actual + '; expected: ' + $Expected)
    }
}

function Invoke-Aether {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    $output = (& cargo run -q -p aether-cli -- @Arguments 2>&1 | Out-String)
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw ('aether ' + ($Arguments -join ' ') + ' failed with exit ' + $exitCode + [Environment]::NewLine + $output)
    }

    return $output
}

function Invoke-AetherFailure {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    $output = (& cargo run -q -p aether-cli -- @Arguments 2>&1 | Out-String)
    $exitCode = $LASTEXITCODE
    if ($exitCode -eq 0) {
        throw ('aether ' + ($Arguments -join ' ') + ' unexpectedly succeeded' + [Environment]::NewLine + $output)
    }

    return $output
}

function Save-Evidence {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,
        [Parameter(Mandatory = $true)]
        [string]$Content
    )

    $destination = Join-Path $script:EvidenceRoot $Name
    [System.IO.File]::WriteAllText(
        $destination,
        $Content,
        (New-Object System.Text.UTF8Encoding($false))
    )
}

$scriptDirectory = Split-Path -Parent $PSCommandPath
$showcaseRoot = Split-Path -Parent $scriptDirectory
$repositoryRoot = (Resolve-Path (Join-Path $showcaseRoot '..\..')).Path
$workspace = Join-Path $showcaseRoot 'aether.workspace.json'
$protocolProject = Join-Path $showcaseRoot 'protocol\aether.project.json'
$faultProject = Join-Path $showcaseRoot 'fault\aether.project.json'
$replayTest = Join-Path $showcaseRoot 'replay\resource_test.ae'
$faultTest = Join-Path $showcaseRoot 'fault\task_success_test.ae'
$faultSource = Join-Path $showcaseRoot 'fault\main.ae'
$operatorSource = Join-Path $showcaseRoot 'operator\main.ae'
$fixtureRoot = Join-Path $showcaseRoot 'fixtures'
$corruptFixtureRoot = Join-Path $fixtureRoot 'corrupt'
$alternateFixtureRoot = Join-Path $fixtureRoot 'alternate'

$evidenceName = 'aether-atlas-evidence-' + [guid]::NewGuid().ToString('N')
$script:EvidenceRoot = Join-Path $repositoryRoot ('target\' + $evidenceName)
if (Test-Path -LiteralPath $script:EvidenceRoot) {
    throw ('refusing to reuse evidence directory: ' + $script:EvidenceRoot)
}

New-Item -ItemType Directory -Path $script:EvidenceRoot | Out-Null

Push-Location $repositoryRoot
try {
    $lawVerifier = Join-Path $repositoryRoot 'tools/check-constitution.py'
    $lawOutput = (& python $lawVerifier 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0) {
        throw ('WPAI Constitution verification failed' + [Environment]::NewLine + $lawOutput)
    }
    Save-Evidence 'constitution-verify.txt' $lawOutput

    $workspaceOutput = Invoke-Aether @('workspace', 'verify', $workspace)
    Save-Evidence 'workspace-verify.txt' $workspaceOutput

    $protocolTests = Invoke-Aether @('project', 'test', $protocolProject)
    Save-Evidence 'protocol-tests.txt' $protocolTests

    $faultTests = Invoke-Aether @('project', 'test', $faultProject)
    Save-Evidence 'fault-tests.txt' $faultTests

    $testReport = Join-Path $script:EvidenceRoot 'standalone-tests.json'
    $standaloneTests = Invoke-Aether @('test', $replayTest, $faultTest, '--report', $testReport)
    Save-Evidence 'standalone-tests.txt' $standaloneTests

    $auditArtifact = Join-Path $script:EvidenceRoot 'audit.aeth'
    $auditBuild = Invoke-Aether @('workspace', 'build', $workspace, '--package', 'audit', '--output', $auditArtifact)
    $auditRun = Invoke-Aether @('run', $auditArtifact)
    Assert-Contains $auditRun 'exited with 0' 'cross-package policy audit exit'
    Save-Evidence 'audit-build.txt' $auditBuild
    Save-Evidence 'audit-run.txt' $auditRun

    $replayOne = Join-Path $script:EvidenceRoot 'replay-one.aeth'
    $replayTwo = Join-Path $script:EvidenceRoot 'replay-two.aeth'
    $replayBuildOne = Invoke-Aether @('workspace', 'build', $workspace, '--package', 'replay', '--output', $replayOne)
    $replayBuildTwo = Invoke-Aether @('workspace', 'build', $workspace, '--package', 'replay', '--output', $replayTwo)
    Save-Evidence 'replay-build-one.txt' $replayBuildOne
    Save-Evidence 'replay-build-two.txt' $replayBuildTwo

    $replayHashOne = (Get-FileHash -Algorithm SHA256 -LiteralPath $replayOne).Hash.ToLowerInvariant()
    $replayHashTwo = (Get-FileHash -Algorithm SHA256 -LiteralPath $replayTwo).Hash.ToLowerInvariant()
    Assert-Equal $replayHashOne $replayHashTwo 'deterministic replay artifact hash'

    $replayRun = Invoke-Aether @('run', $replayOne)
    Assert-Contains $replayRun 'atlas-replay' 'pure replay output'
    Assert-Contains $replayRun 'exited with 4720242' 'pure replay exit'
    Save-Evidence 'replay-run.txt' $replayRun

    $operatorArtifact = Join-Path $script:EvidenceRoot 'operator.aeth'
    $operatorBuild = Invoke-Aether @('workspace', 'build', $workspace, '--package', 'operator', '--output', $operatorArtifact)
    Save-Evidence 'operator-build.txt' $operatorBuild

    $workspaceStructure = Invoke-Aether @('workspace', 'structure', $workspace, '--package', 'operator')
    $structure = $workspaceStructure | ConvertFrom-Json
    Assert-Equal $structure.schema 'aether.workspace-structure/v1' 'workspace structure schema'
    Assert-Equal $structure.artifactSha256 (Get-FileHash -Algorithm SHA256 -LiteralPath $operatorArtifact).Hash.ToLowerInvariant() 'operator compiled structure digest'
    Assert-Equal $structure.workspaceManifestSha256 (Get-FileHash -Algorithm SHA256 -LiteralPath $workspace).Hash.ToLowerInvariant() 'workspace structure manifest digest'
    foreach ($target in @('read_text', 'write_text', 'm_protocol__journal_journal_is_accepted', 'm_protocol__journal_text_fingerprint')) {
        if ($target -notin $structure.entryStaticCalls) { throw "missing compiled operator call to $target" }
    }
    if ($structure.PSObject.Properties.Name -contains 'source') { throw 'compiled structure exposed full source' }
    Save-Evidence 'operator.workspace-structure.json' $workspaceStructure

    $unknownPackage = Invoke-AetherFailure @('workspace', 'structure', $workspace, '--package', 'does_not_exist')
    Assert-Contains $unknownPackage 'AE-WORKSPACE-003' 'unknown workspace package'
    $staleRoot = Join-Path $script:EvidenceRoot 'stale-structure'
    Copy-Item -LiteralPath $showcaseRoot -Destination $staleRoot -Recurse
    $staleWorkspace = Join-Path $staleRoot 'aether.workspace.json'
    $staleProjectUnit = Join-Path $staleRoot 'protocol/journal.ae'
    [System.IO.File]::AppendAllText($staleProjectUnit, "# changed after the lock")
    $stale = Invoke-AetherFailure @('workspace', 'structure', $staleWorkspace, '--package', 'operator')
    Assert-Contains $stale 'lock digest mismatch for journal.ae' 'changed locked dependency refused'
    if ($stale.Contains('aether.workspace-structure/v1')) { throw 'stale workspace emitted a structure report' }
    Save-Evidence 'operator.stale-structure-refusal.txt' $stale

    # The report must identify the actual authored dependency bytes passed to the
    # product compiler, not a location in an elaborated or reformatted unit.
    $sourceArgs = @('workspace', 'source-line', $workspace, '--package', 'operator',
        '--unit', 'protocol::journal.ae', '--line', '4')
    $authoredReport = Invoke-Aether $sourceArgs
    $authored = $authoredReport | ConvertFrom-Json
    $authoredFile = Join-Path $showcaseRoot 'protocol/journal.ae'
    $original = [IO.File]::ReadAllBytes($authoredFile)
    Assert-Equal $authored.schema 'aether.workspace-source-line/v1' 'authored line schema'
    Assert-Equal $authored.unit 'protocol::journal.ae' 'authored dependency identity'
    Assert-Equal $authored.line 4 'authored line selection'
    Assert-Equal $authored.workspaceManifestSha256 $structure.workspaceManifestSha256 'same worktree manifest'
    Assert-Equal $authored.artifactSha256 $structure.artifactSha256 'same compiled artifact'
    Assert-Equal $authored.unitSha256 (Get-FileHash -Algorithm SHA256 -LiteralPath $authoredFile).Hash.ToLowerInvariant() 'exact authored unit digest'
    Assert-Equal $authored.source '  bind mixed <- product first 31' 'unchanged authored line'
    $lineBytes = $authored.endByte - $authored.startByte
    Assert-Equal ([Text.Encoding]::UTF8.GetString($original, $authored.startByte, $lineBytes)) $authored.source 'exact half-open UTF-8 byte range'
    Assert-Equal (Invoke-Aether $sourceArgs) $authoredReport 'deterministic source report'
    $exposedBytes = [Text.Encoding]::UTF8.GetByteCount($authoredReport.Trim())
    if ($exposedBytes -ge $original.Length -or $exposedBytes -gt 4096) {
        throw 'focused report did not reduce exposure versus the original unit'
    }
    Save-Evidence 'operator.workspace-source-line.json' $authoredReport
    Save-Evidence 'operator.source-exposure.txt' "$exposedBytes report UTF-8 bytes; $($original.Length) original unit bytes"
    $missingUnit = Invoke-AetherFailure @('workspace', 'source-line', $workspace, '--package',
        'operator', '--unit', 'protocol::journal_test.ae', '--line', '4')
    Assert-Contains $missingUnit 'not in this package input catalog' 'dependency test unit is out of scope'
    $missingLine = Invoke-AetherFailure @('workspace', 'source-line', $workspace, '--package',
        'operator', '--unit', 'protocol::journal.ae', '--line', '999999')
    Assert-Contains $missingLine 'not in the authored unit' 'invalid authored line refused'
    $staleAuthored = Invoke-AetherFailure @('workspace', 'source-line', $staleWorkspace,
        '--package', 'operator', '--unit', 'main.ae', '--line', '1')
    Assert-Contains $staleAuthored 'lock digest mismatch for journal.ae' 'stale dependency blocks unrelated authored line'
    foreach ($failure in @($missingUnit, $missingLine, $staleAuthored)) {
        if ($failure.Contains('aether.workspace-source-line/v1')) { throw 'failed source query emitted a report' }
    }

    # Compare the same intent using a direct text edit, then execute the
    # guarded candidate in an isolated, re-locked Atlas workspace.
    $originalText = [IO.File]::ReadAllText($authoredFile)
    $oldLine = '    revise scaled <- product folded 17'
    $newLine = '    revise scaled <- product folded 19'
    $hits = @(Select-String -LiteralPath $authoredFile -SimpleMatch $oldLine)
    Assert-Equal $hits.Count 1 'one authored target'
    $targetLine = $hits[0].LineNumber
    $editContext = Invoke-Aether @('workspace', 'source-line', $workspace, '--package',
        'operator', '--unit', 'protocol::journal.ae', '--weave', 'text_fingerprint',
        '--statement', $oldLine.Trim())
    $coordinateContext = Invoke-Aether @('workspace', 'source-line', $workspace, '--package',
        'operator', '--unit', 'protocol::journal.ae', '--line', "$targetLine")
    Assert-Equal $editContext $coordinateContext 'scoped selection finds the same exact authored bytes'
    $wrongWeave = Invoke-AetherFailure @('workspace', 'source-line', $workspace, '--package',
        'operator', '--unit', 'protocol::journal.ae', '--weave', 'replay_journal',
        '--statement', $oldLine.Trim())
    Assert-Contains $wrongWeave 'authored statement not found in the selected weave' 'reject cross-weave selection'
    if ($wrongWeave.Contains('aether.workspace-source-line/v1')) { throw 'invalid scope emitted usable context' }
    $editPacket = [ordered]@{ schema = 'aether.workspace-line-edit/v1';
        inspected = ($editContext | ConvertFrom-Json); replacement = $newLine }
    $editPacketText = $editPacket | ConvertTo-Json -Depth 5 -Compress
    Save-Evidence 'operator.workspace-line-edit.json' $editPacketText
    $editPacketPath = Join-Path $script:EvidenceRoot 'operator.workspace-line-edit.json'
    $editedUnit = Join-Path $script:EvidenceRoot 'candidate-journal.ae'
    $noCandidate = Join-Path $script:EvidenceRoot 'refused-edit.ae'
    $edit = Invoke-Aether @('workspace', 'edit-line', $workspace, $editPacketPath,
        '--output-new', $editedUnit)
    Assert-Equal ([IO.File]::ReadAllText($editedUnit)) ($originalText.Replace($oldLine, $newLine)) 'guarded source equals independent text edit'
    Assert-Equal ([IO.File]::ReadAllText($authoredFile)) $originalText 'original unit untouched'
    $secondEdit = Invoke-AetherFailure @('workspace', 'edit-line', $workspace, $editPacketPath,
        '--output-new', $editedUnit)
    Assert-Contains $secondEdit 'AE-EDIT-WRITE' 'no overwrite of first candidate'
    Assert-Equal ([IO.File]::ReadAllText($editedUnit)) ($originalText.Replace($oldLine, $newLine)) 'existing candidate unchanged'
    $staleEdit = Invoke-AetherFailure @('workspace', 'edit-line', $staleWorkspace,
        $editPacketPath, '--output-new', $noCandidate)
    Assert-Contains $staleEdit 'lock digest mismatch for journal.ae' 'stale locked file'
    $editPacket.inspected.startByte += 1
    Save-Evidence 'operator.tampered-edit.json' ($editPacket | ConvertTo-Json -Depth 5 -Compress)
    $badEdit = Invoke-AetherFailure @('workspace', 'edit-line', $workspace,
        (Join-Path $script:EvidenceRoot 'operator.tampered-edit.json'), '--output-new', $noCandidate)
    Assert-Contains $badEdit 'inspection no longer agrees' 'tampered coordinate'
    $editPacket.inspected = $editContext | ConvertFrom-Json
    $editPacket.replacement = '    revise scaled <- not_an_operation folded 19'
    Save-Evidence 'operator.invalid-edit.json' ($editPacket | ConvertTo-Json -Depth 5 -Compress)
    $invalidEdit = Invoke-AetherFailure @('workspace', 'edit-line', $workspace,
        (Join-Path $script:EvidenceRoot 'operator.invalid-edit.json'), '--output-new', $noCandidate)
    Assert-Contains $invalidEdit 'AE-WORKSPACE-007' 'uncompilable candidate'
    Save-Evidence 'operator.oversized-edit.json' ('x' * 8193)
    $oversizedEdit = Invoke-AetherFailure @('workspace', 'edit-line', $workspace,
        (Join-Path $script:EvidenceRoot 'operator.oversized-edit.json'), '--output-new', $noCandidate)
    Assert-Contains $oversizedEdit 'line edit packet exceeds the byte limit' 'oversized edit packet'
    if (Test-Path -LiteralPath $noCandidate) { throw 'failed edit exposed a candidate' }

    $editedRoot = Join-Path $script:EvidenceRoot 'edited-workspace'
    Copy-Item -LiteralPath $showcaseRoot -Destination $editedRoot -Recurse
    [IO.File]::Copy($editedUnit, (Join-Path $editedRoot 'protocol/journal.ae'), $true)
    $editedWorkspace = Join-Path $editedRoot 'aether.workspace.json'
    $operatorCandidate = Join-Path $script:EvidenceRoot 'candidate-operator.aeth'
    $editedProjectLock = Invoke-Aether @('project', 'lock',
        (Join-Path $editedRoot 'protocol/aether.project.json'), '--write')
    $editedWorkspaceLock = Invoke-Aether @('workspace', 'lock', $editedWorkspace, '--write')
    $editedBuild = Invoke-Aether @('workspace', 'build', $editedWorkspace, '--package', 'operator',
        '--output', $operatorCandidate)
    $editedOutput = Join-Path $script:EvidenceRoot 'edited-receipt'
    New-Item -ItemType Directory -Path $editedOutput | Out-Null
    $editedRun = Invoke-Aether @('run', $operatorCandidate, '--grant-read', $fixtureRoot,
        '--grant-write', $editedOutput)
    $expectedFold = 17
    foreach ($glyph in [IO.File]::ReadAllBytes((Join-Path $fixtureRoot 'atlas.journal'))) {
        $expectedFold = ($expectedFold * 19 + $glyph) % 65521
    }
    Assert-Equal ([IO.File]::ReadAllText((Join-Path $editedOutput 'atlas.receipt'))) "ATLAS-ACCEPTED $expectedFold" 'real candidate receipt'
    Save-Evidence 'operator.edited-run.txt' $editedRun
    $editReportBytes = [Text.Encoding]::UTF8.GetByteCount($editContext.Trim())
    $packetBytes = [Text.Encoding]::UTF8.GetByteCount($editPacketText)
    Save-Evidence 'operator.edit-context-bytes.txt' "$editReportBytes inspection + $packetBytes packet UTF-8 bytes; $($original.Length) full unit bytes; resulting receipt $expectedFold"

    # Standalone source inspection still cannot resolve the dependency.
    $operatorStructure = Invoke-AetherFailure @('structure', $operatorSource)
    Assert-Contains $operatorStructure 'AE-SEED-012' 'standalone structure needs workspace context'
    Save-Evidence 'operator.standalone-structure-refusal.txt' $operatorStructure

    $ungraftedOperator = Invoke-AetherFailure @('run', $operatorArtifact)
    Assert-Contains $ungraftedOperator 'AE-HOST-003' 'ungranted operator'
    Save-Evidence 'operator-ungranted.txt' $ungraftedOperator

    $validOutputRoot = Join-Path $script:EvidenceRoot 'operator-valid'
    $corruptOutputRoot = Join-Path $script:EvidenceRoot 'operator-corrupt'
    New-Item -ItemType Directory -Path $validOutputRoot, $corruptOutputRoot | Out-Null

    $validOperator = Invoke-Aether @(
        'run',
        $operatorArtifact,
        '--grant-read',
        $fixtureRoot,
        '--grant-write',
        $validOutputRoot
    )
    Assert-Contains $validOperator 'exited with 20' 'valid operator exit'
    $validReceipt = [System.IO.File]::ReadAllText((Join-Path $validOutputRoot 'atlas.receipt'))
    Assert-Equal $validReceipt 'ATLAS-ACCEPTED 10650' 'valid operator receipt'
    Save-Evidence 'operator-valid-run.txt' $validOperator

    $corruptOperator = Invoke-Aether @(
        'run',
        $operatorArtifact,
        '--grant-read',
        $corruptFixtureRoot,
        '--grant-write',
        $corruptOutputRoot
    )
    Assert-Contains $corruptOperator 'exited with 14' 'corrupt operator exit'
    $corruptReceipt = [System.IO.File]::ReadAllText((Join-Path $corruptOutputRoot 'atlas.receipt'))
    Assert-Equal $corruptReceipt 'ATLAS-REJECTED' 'corrupt operator receipt'
    Assert-Contains $corruptOperator 'ATLAS: invalid journal framing, event or commit' 'malformed diagnostic'
    Save-Evidence 'operator-corrupt-run.txt' $corruptOperator

    $alternateOutputRoot = Join-Path $script:EvidenceRoot 'operator-alternate'
    $deniedOutputRoot = Join-Path $script:EvidenceRoot 'operator-denied'
    $oversizeRoot = Join-Path $script:EvidenceRoot 'operator-oversize'
    New-Item -ItemType Directory -Path $alternateOutputRoot, $deniedOutputRoot, $oversizeRoot | Out-Null
    $alternate = Invoke-Aether @('run', $operatorArtifact, '--grant-read', $alternateFixtureRoot, '--grant-write', $alternateOutputRoot)
    Assert-Contains $alternate 'exited with 20' 'alternate valid operator exit'
    $alternateReceipt = [System.IO.File]::ReadAllText((Join-Path $alternateOutputRoot 'atlas.receipt'))
    Assert-Equal $alternateReceipt 'ATLAS-ACCEPTED 21316' 'alternate journal uses shared parser'
    Save-Evidence 'operator-alternate-run.txt' $alternate

    $readOnly = Invoke-AetherFailure @('run', $operatorArtifact, '--grant-read', $fixtureRoot)
    Assert-Contains $readOnly 'AE-HOST-003' 'operator without write grant'
    $writeOnly = Invoke-AetherFailure @('run', $operatorArtifact, '--grant-write', $deniedOutputRoot)
    Assert-Contains $writeOnly 'AE-HOST-003' 'operator without read grant'
    if (Test-Path -LiteralPath (Join-Path $deniedOutputRoot 'atlas.receipt')) {
        throw 'operator created receipt without read authorization'
    }
    Save-Evidence 'operator-read-only-refusal.txt' $readOnly
    Save-Evidence 'operator-write-only-refusal.txt' $writeOnly

    $payload = [System.IO.File]::ReadAllText((Join-Path $fixtureRoot 'atlas.journal')) + ('0' * 4096)
    [System.IO.File]::WriteAllText((Join-Path $oversizeRoot 'atlas.journal'), $payload)
    $tooLong = Invoke-Aether @('run', $operatorArtifact, '--grant-read', $oversizeRoot, '--grant-write', $oversizeRoot)
    Assert-Contains $tooLong 'exited with 14' 'oversize input rejected'
    Assert-Equal ([System.IO.File]::ReadAllText((Join-Path $oversizeRoot 'atlas.receipt'))) 'ATLAS-REJECTED' 'oversize receipt'
    Assert-Contains $tooLong 'ATLAS: journal exceeds 62 scalars' 'oversize diagnostic'
    Save-Evidence 'operator-oversize-run.txt' $tooLong
    $v2Cases = [ordered]@{'v2-one'='ATLAS-ACCEPTED 52317'; 'v2-two'='ATLAS-ACCEPTED 11249';
        'v2-three'='ATLAS-ACCEPTED 6266'; 'v2-wrong-commit'='ATLAS-REJECTED'; 'v2-torn'='ATLAS-REJECTED'}
    foreach ($name in $v2Cases.Keys) {
        $candidateInput = Join-Path $fixtureRoot $name
        $candidateOutput = Join-Path $script:EvidenceRoot "operator-$name"
        New-Item -ItemType Directory -Path $candidateOutput | Out-Null
        $candidateRun = Invoke-Aether @('run', $operatorArtifact, '--grant-read', $candidateInput,
            '--grant-write', $candidateOutput)
        $observed = [IO.File]::ReadAllText((Join-Path $candidateOutput 'atlas.receipt'))
        Assert-Equal $observed $v2Cases[$name] "$name exact receipt"
        Save-Evidence "operator-$name.txt" $candidateRun
    }

    # The state adapter uses the same validated journal but writes a usable
    # recovery snapshot, independently of the legacy receipt adapter.
    $stateArtifact = Join-Path $script:EvidenceRoot 'state.aeth'
    $stateBuild = Invoke-Aether @('workspace', 'build', $workspace, '--package',
        'state', '--output', $stateArtifact)
    $stateOutput = Join-Path $script:EvidenceRoot 'state-snapshot'
    New-Item -ItemType Directory -Path $stateOutput | Out-Null
    $snapshotPath = Join-Path $stateOutput 'atlas.state'
    $duplicateInput = Join-Path $fixtureRoot 'v2-duplicate'
    $stateRun = Invoke-Aether @('run', $stateArtifact, '--grant-read', $duplicateInput,
        '--grant-write', $stateOutput)
    $expectedState = "ATLAS-STATE/1`n43=11`n41=99`n"
    Assert-Equal ([IO.File]::ReadAllText($snapshotPath)) $expectedState 'last write per key snapshot'
    Assert-Contains $stateRun 'exited with 26' 'state bytes written'
    $stateInvalid = Invoke-Aether @('run', $stateArtifact, '--grant-read',
        (Join-Path $fixtureRoot 'v2-torn'), '--grant-write', $stateOutput)
    Assert-Contains $stateInvalid 'no snapshot written; journal rejected' 'torn state refused'
    Assert-Equal ([IO.File]::ReadAllText($snapshotPath)) $expectedState 'torn input preserves prior output'
    $noState = Invoke-AetherFailure @('run', $stateArtifact, '--grant-read', $duplicateInput)
    Assert-Contains $noState 'AE-HOST-003' 'state write without grant refused'
    Save-Evidence 'state-build.txt' $stateBuild
    Save-Evidence 'state-run.txt' $stateRun

    $faultArtifact = Join-Path $script:EvidenceRoot 'fault.aeth'
    $faultBuild = Invoke-Aether @('workspace', 'build', $workspace, '--package', 'fault', '--output', $faultArtifact)
    Save-Evidence 'fault-build.txt' $faultBuild

    $faultBytes = [System.IO.File]::ReadAllBytes($faultArtifact)
    if ($faultBytes.Length -lt 5 -or
        $faultBytes[0] -ne 65 -or
        $faultBytes[1] -ne 69 -or
        $faultBytes[2] -ne 84 -or
        $faultBytes[3] -ne 72 -or
        $faultBytes[4] -ne 12) {
        throw 'fault artifact is not an AETH v12 task-frame artifact'
    }

    $faultRun = Invoke-Aether @('run', $faultArtifact)
    Assert-Contains $faultRun 'exited with 91' 'fault persona exit'
    Save-Evidence 'fault-run.txt' $faultRun

    $faultStructure = Invoke-Aether @('structure', $faultSource)
    Assert-Contains $faultStructure 'aether.product-structure/v1' 'fault product structure'
    Save-Evidence 'fault.product-structure.json' $faultStructure

    $tamperedArtifact = Join-Path $script:EvidenceRoot 'replay-tampered.aeth'
    $tamperedBytes = [System.IO.File]::ReadAllBytes($replayOne)
    $tamperedBytes[$tamperedBytes.Length - 1] = $tamperedBytes[$tamperedBytes.Length - 1] -bxor 1
    [System.IO.File]::WriteAllBytes($tamperedArtifact, $tamperedBytes)
    $tamperedRun = Invoke-AetherFailure @('run', $tamperedArtifact)
    Assert-Contains $tamperedRun 'Aether artifact error' 'tampered artifact refusal'
    Save-Evidence 'replay-tampered.txt' $tamperedRun

    $bundle = Join-Path $script:EvidenceRoot 'atlas-protocol.bundle'
    $cache = Join-Path $script:EvidenceRoot 'package-cache'
    $installed = Join-Path $script:EvidenceRoot 'atlas-protocol-installed'
    $packagePack = Invoke-Aether @('pkg', 'pack', $protocolProject, '--output', $bundle)
    $packageVerify = Invoke-Aether @('pkg', 'verify', $bundle)
    $packagePublish = Invoke-Aether @('pkg', 'publish', $bundle, '--cache', $cache)
    $packageCacheVerify = Invoke-Aether @('pkg', 'verify-cache', $cache)
    $packageInstall = Invoke-Aether @(
        'pkg',
        'install',
        '--cache',
        $cache,
        '--name',
        'atlas_protocol',
        '--version',
        '0.1.0',
        '--output',
        $installed
    )
    $installedVerify = Invoke-Aether @('project', 'verify', (Join-Path $installed 'aether.project.json'))
    Save-Evidence 'package-pack.txt' $packagePack
    Save-Evidence 'package-verify.txt' $packageVerify
    Save-Evidence 'package-publish.txt' $packagePublish
    Save-Evidence 'package-cache-verify.txt' $packageCacheVerify
    Save-Evidence 'package-install.txt' $packageInstall
    Save-Evidence 'package-installed-verify.txt' $installedVerify

    $summary = @(
        '# Aether Atlas verification evidence',
        '',
        ('Replay artifact SHA-256: {0}' -f $replayHashOne),
        'Replay deterministic hash match: true',
        'Cross-package policy audit exit: 0',
        'Replay runtime exit: 4720242',
        ('Valid operator receipt: {0}' -f $validReceipt),
        ('Corrupt operator receipt: {0}' -f $corruptReceipt),
        ('Alternate valid operator receipt: {0}' -f $alternateReceipt),
        'Fault artifact version: AETH v12',
        'Fault runtime exit: 91',
        'Tampered replay artifact: rejected before execution',
        'M25 protocol bundle/cache/install: verified',
        '',
        ('Evidence directory: {0}' -f $script:EvidenceRoot)
    ) -join [Environment]::NewLine
    Save-Evidence 'SUMMARY.md' ($summary + [Environment]::NewLine)

    Write-Output $summary
}
finally {
    Pop-Location
}

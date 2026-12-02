<#
============================================================================
STAGING ONLY. NOT FOR PRODUCTION.
staging_anon_tests.ps1 - anonymous REST write tests for Phase 1 / Phase 1b

Status: DRAFT FOR REVIEW. Not executed against any real project.

WHAT IT DOES
  Sends anonymous requests (anon key only, no user session) to the staging
  project's REST API, for the 16 in-scope tables, and classifies each result:
    INSERT  POST {"company_id": <my-company id>}  (or {} if the table has no company_id)
    UPDATE  PATCH ?id=eq.<impossible id>           (matches no row)
    DELETE  DELETE ?id=eq.<impossible id>          (matches no row)
  Reads are only counted (HEAD, no body kept).

HOW THE CLASSES PROVE WHAT THEY PROVE
  PostgreSQL checks, in order: table privilege -> RLS WITH CHECK -> NOT NULL /
  CHECK / FK constraints. So for INSERT:
    GRANT_DENIED              "permission denied for table"  -> the grant is gone
    RLS_DENIED                "violates row-level security"  -> grant present, no policy allows it
    POLICY_PASSED_CONSTRAINT  23xxx constraint error          -> grant AND policy allowed it;
                                                                only a constraint stopped the row
    INSERTED                  2xx                             -> a row was written (clean up afterwards)
  UPDATE/DELETE use an id that cannot exist, so no data can change:
    ALLOWED_ZERO_ROWS         2xx                             -> grant present
    GRANT_DENIED              permission denied               -> grant removed

SAFETY
  * Refuses any URL containing the production ref ftlycgfgbboxapxhlpad.
  * Requires https://<20-char ref>.supabase.co, -IConfirmThisIsStaging, and
    -ExpectedStagingRef <the staging ref you verified in the dashboard>. The URL ref must
    equal -ExpectedStagingRef, and -ExpectedStagingRef must not be the production ref.
  * Refuses a service_role / secret key. Only an anon (or publishable) key is accepted.
  * If the key is a JWT, its "ref" claim must equal the URL ref.
  * The key is read from $env:STAGING_ANON_KEY or a hidden prompt. It is never
    printed or written to the results CSV.
  * Writes only to the results folder. Rows it may insert are removed with
    staging_cleanup.sql.

USAGE
  $env:STAGING_ANON_KEY = '<staging anon key>'
  .\staging_anon_tests.ps1 -StagingUrl https://<staging-ref>.supabase.co -ExpectedStagingRef <staging-ref> `
      -Label before -IConfirmThisIsStaging
  .\staging_anon_tests.ps1 -StagingUrl ... -ExpectedStagingRef <staging-ref> -Label after_phase1  -CompareWith .\results\before_<stamp>.csv -IConfirmThisIsStaging
  .\staging_anon_tests.ps1 -StagingUrl ... -ExpectedStagingRef <staging-ref> -Label after_phase1b -CompareWith .\results\after_phase1_<stamp>.csv -IConfirmThisIsStaging
  .\staging_anon_tests.ps1 -SelfTest        # offline logic tests, no network

EXIT CODE  0 = every verdict PASS, 1 = any FAIL, 2 = refused / precondition failed.
============================================================================
#>
[CmdletBinding()]
param(
  [string]$StagingUrl,
  [string]$ExpectedStagingRef,
  [ValidateSet('before', 'after_phase1', 'after_phase1b')]
  [string]$Label,
  [string]$CompareWith,
  [string]$OutDir,
  [switch]$IConfirmThisIsStaging,
  [switch]$SelfTest
)

Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Net.Http

$script:ProdRef  = 'ftlycgfgbboxapxhlpad'
$script:Tables   = @(
  'ap_audit_log', 'ap_intelligence', 'audit_log', 'companies', 'company_config',
  'company_members', 'company_settings', 'gl_accounts', 'goods_receipts',
  'grn_line_items', 'invoices', 'match_results', 'purchase_orders',
  'training_uploads', 'vendor_profiles', 'vendors'
)
$script:KeepInsert = 'invoices'   # public vendor portal: anon INSERT must remain

# ---------------------------------------------------------------- guards ----
function ConvertFrom-Jwt([string]$Jwt) {
  $p = $Jwt.Split('.')
  if ($p.Count -lt 2) { return $null }
  $s = $p[1].Replace('-', '+').Replace('_', '/')
  switch ($s.Length % 4) { 2 { $s += '==' } 3 { $s += '=' } }
  try { return ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($s)) | ConvertFrom-Json) }
  catch { return $null }
}

function Test-StagingTarget([string]$Url, [string]$Key) {
  if ([string]::IsNullOrWhiteSpace($Url)) { return 'StagingUrl is required.' }
  if ($Url.ToLower().Contains($script:ProdRef)) { return 'REFUSED: URL contains the production project ref.' }
  if ($Url -notmatch '^https://([a-z0-9]{20})\.supabase\.co/?$') {
    return 'REFUSED: URL must look like https://<20-char-ref>.supabase.co'
  }
  $ref = $Matches[1]
  if ($ref -eq $script:ProdRef) { return 'REFUSED: production ref.' }
  if ([string]::IsNullOrWhiteSpace($Key)) { return 'REFUSED: no anon key supplied.' }
  if ($Key -like 'sb_secret_*') { return 'REFUSED: secret key supplied. Use the anon / publishable key only.' }
  if ($Key.StartsWith('eyJ')) {
    $c = ConvertFrom-Jwt $Key
    if ($null -eq $c) { return 'REFUSED: key looks like a JWT but cannot be decoded.' }
    $role = ''; if ($c.PSObject.Properties.Name -contains 'role') { $role = [string]$c.role }
    if ($role -ne 'anon') { return "REFUSED: key role is '$role'. Only the anon key is accepted." }
    if ($c.PSObject.Properties.Name -contains 'ref') {
      if ([string]$c.ref -eq $script:ProdRef) { return 'REFUSED: key belongs to the production project.' }
      if ([string]$c.ref -ne $ref) { return 'REFUSED: key ref does not match the URL ref.' }
    }
  }
  elseif ($Key -notlike 'sb_publishable_*') {
    return 'REFUSED: unrecognised key format.'
  }
  return $null
}

# -------------------------------------------------------------- HTTP --------
$script:Http = New-Object System.Net.Http.HttpClient
$script:Http.Timeout = [TimeSpan]::FromSeconds(30)

function Invoke-Api {
  param([string]$BaseUrl, [string]$Key, [string]$Method, [string]$Path,
        [string]$Body, [hashtable]$Extra)
  $req = New-Object System.Net.Http.HttpRequestMessage ([System.Net.Http.HttpMethod]::new($Method)), ($BaseUrl.TrimEnd('/') + $Path)
  [void]$req.Headers.TryAddWithoutValidation('apikey', $Key)
  [void]$req.Headers.TryAddWithoutValidation('Authorization', "Bearer $Key")
  if ($Extra) { foreach ($k in $Extra.Keys) { [void]$req.Headers.TryAddWithoutValidation($k, [string]$Extra[$k]) } }
  if ($PSBoundParameters.ContainsKey('Body') -and $null -ne $Body) {
    $req.Content = New-Object System.Net.Http.StringContent($Body, [Text.Encoding]::UTF8, 'application/json')
  }
  try {
    $resp = $script:Http.SendAsync($req).GetAwaiter().GetResult()
    $text = ''
    if ($Method -ne 'HEAD') { $text = $resp.Content.ReadAsStringAsync().GetAwaiter().GetResult() }
    $range = ''
    $vals = $null
    if ($resp.Content.Headers.TryGetValues('Content-Range', [ref]$vals)) { $range = ($vals -join ',') }
    return [pscustomobject]@{ Status = [int]$resp.StatusCode; Body = $text; Range = $range }
  }
  catch {
    return [pscustomobject]@{ Status = 0; Body = "CLIENT_ERROR: $($_.Exception.Message)"; Range = '' }
  }
}

# ---------------------------------------------------------- classifiers -----
function Get-ErrorParts([string]$Body) {
  $code = ''; $msg = ''
  try {
    $j = $Body | ConvertFrom-Json -ErrorAction Stop
    if ($j -and $j.PSObject.Properties.Name -contains 'code')    { $code = [string]$j.code }
    if ($j -and $j.PSObject.Properties.Name -contains 'message') { $msg  = [string]$j.message }
  } catch { }
  return [pscustomobject]@{ Code = $code; Message = $msg }
}

function Get-InsertClass([int]$Status, [string]$Body) {
  if ($Status -ge 200 -and $Status -lt 300) { return 'INSERTED' }
  $e = Get-ErrorParts $Body
  if ($e.Code -eq '42501') {
    if ($e.Message -match 'row-level security') { return 'RLS_DENIED' }
    if ($e.Message -match 'permission denied')  { return 'GRANT_DENIED' }
    return 'DENIED_42501_OTHER'
  }
  if ($e.Code.StartsWith('23')) { return 'POLICY_PASSED_CONSTRAINT' }
  if ($Status -eq 401 -or $Status -eq 403) { return "DENIED_HTTP_$Status" }
  return "OTHER_${Status}_$($e.Code)"
}

function Get-WriteClass([int]$Status, [string]$Body) {
  if ($Status -ge 200 -and $Status -lt 300) { return 'ALLOWED_ZERO_ROWS' }
  $e = Get-ErrorParts $Body
  if ($e.Code -eq '42501' -and $e.Message -match 'permission denied') { return 'GRANT_DENIED' }
  if ($e.Code -eq 'PGRST204' -or $e.Code -eq '42703') { return 'SKIPPED_NO_ID_COLUMN' }
  if ($Status -eq 401 -or $Status -eq 403) { return "DENIED_HTTP_$Status" }
  return "OTHER_${Status}_$($e.Code)"
}

function Get-Detail([string]$Body) {
  $e = Get-ErrorParts $Body
  if ($e.Code) { $d = "$($e.Code): $($e.Message)" } else { $d = '' }
  if ($d.Length -gt 160) { $d = $d.Substring(0, 160) }
  return $d
}

# ------------------------------------------------------------- the run ------
function Invoke-StagingRun([string]$BaseUrl, [string]$Key) {
  $rows = New-Object System.Collections.ArrayList
  function Add-Row($test, $table, $status, $class, $detail) {
    [void]$rows.Add([pscustomobject]@{
      test = $test; table = $table; http_status = $status; class = $class; detail = $detail })
  }

  # 0. precondition: my-company must exist so the fallback can resolve
  $r = Invoke-Api $BaseUrl $Key 'GET' '/rest/v1/companies?slug=eq.my-company&select=id'
  $companyId = $null
  try { $j = @($r.Body | ConvertFrom-Json); if ($j.Count -eq 1) { $companyId = [string]$j[0].id } } catch { }
  if (-not $companyId) {
    throw "PRECONDITION: anonymous lookup of company slug 'my-company' did not return exactly one row (HTTP $($r.Status)). Run staging_seed.sql first."
  }
  Add-Row 'precondition' 'companies' $r.Status 'MY_COMPANY_FOUND' ''

  # 1. fallback and identity checks (informational but recorded)
  $r = Invoke-Api $BaseUrl $Key 'POST' '/rest/v1/rpc/get_effective_company_id' '{}'
  $cls = 'OTHER'
  if ($r.Status -ge 200 -and $r.Status -lt 300) {
    if ($r.Body.Trim('"', ' ', "`n") -eq $companyId) { $cls = 'ANON_RESOLVES_TO_MY_COMPANY' } else { $cls = 'ANON_RESOLVES_ELSEWHERE' }
  }
  Add-Row 'anon_fallback' 'rpc/get_effective_company_id' $r.Status $cls (Get-Detail $r.Body)

  $r = Invoke-Api $BaseUrl $Key 'POST' '/rest/v1/rpc/is_super_admin' '{}'
  $cls = 'OTHER'
  if ($r.Status -ge 200 -and $r.Status -lt 300) { if ($r.Body.Trim() -eq 'false') { $cls = 'ANON_NOT_SUPER_ADMIN' } else { $cls = 'ANON_IS_SUPER_ADMIN_UNEXPECTED' } }
  Add-Row 'anon_identity' 'rpc/is_super_admin' $r.Status $cls (Get-Detail $r.Body)

  $r = Invoke-Api $BaseUrl $Key 'GET' '/auth/v1/user'
  $cls = 'OTHER'; if ($r.Status -eq 401 -or $r.Status -eq 403) { $cls = 'ANON_KEY_IS_NOT_A_USER' } elseif ($r.Status -ge 200 -and $r.Status -lt 300) { $cls = 'ANON_KEY_TREATED_AS_USER_UNEXPECTED' }
  Add-Row 'anon_identity' 'auth/v1/user' $r.Status $cls (Get-Detail $r.Body)

  # 2. per table
  foreach ($t in $script:Tables) {
    # reads: counted only, nothing stored
    $r = Invoke-Api $BaseUrl $Key 'HEAD' "/rest/v1/${t}?select=*" $null @{ 'Prefer' = 'count=exact'; 'Range-Unit' = 'items'; 'Range' = '0-0' }
    $cnt = ''; if ($r.Range -match '/(\d+|\*)$') { $cnt = $Matches[1] }
    Add-Row 'anon_select_count' $t $r.Status "COUNT_$cnt" ''

    # INSERT
    $body = '{"company_id":"' + $companyId + '"}'
    $r = Invoke-Api $BaseUrl $Key 'POST' "/rest/v1/$t" $body @{ 'Prefer' = 'return=minimal' }
    $payload = 'company_id'
    $e = Get-ErrorParts $r.Body
    if ($r.Status -eq 400 -and ($e.Code -eq 'PGRST204' -or $e.Code -eq '42703')) {
      $r = Invoke-Api $BaseUrl $Key 'POST' "/rest/v1/$t" '{}' @{ 'Prefer' = 'return=minimal' }
      $payload = 'empty'
    }
    Add-Row 'anon_insert' $t $r.Status (Get-InsertClass $r.Status $r.Body) ("payload=$payload; " + (Get-Detail $r.Body))

    # UPDATE / DELETE against an id that cannot match (uuid first, then integer)
    foreach ($idv in @('00000000-0000-0000-0000-000000000000', '-1')) {
      $r = Invoke-Api $BaseUrl $Key 'PATCH' "/rest/v1/${t}?id=eq.$idv" ('{"id":' + $(if ($idv -eq '-1') { '-1' } else { '"' + $idv + '"' }) + '}') @{ 'Prefer' = 'return=minimal' }
      $e = Get-ErrorParts $r.Body
      if ($e.Code -ne '22P02') { break }
    }
    Add-Row 'anon_update' $t $r.Status (Get-WriteClass $r.Status $r.Body) (Get-Detail $r.Body)

    foreach ($idv in @('00000000-0000-0000-0000-000000000000', '-1')) {
      $r = Invoke-Api $BaseUrl $Key 'DELETE' "/rest/v1/${t}?id=eq.$idv" $null @{ 'Prefer' = 'return=minimal' }
      $e = Get-ErrorParts $r.Body
      if ($e.Code -ne '22P02') { break }
    }
    Add-Row 'anon_delete' $t $r.Status (Get-WriteClass $r.Status $r.Body) (Get-Detail $r.Body)
  }
  return , @($rows)
}

# ------------------------------------------------------------- verdicts -----
function Get-Verdicts([object[]]$Rows, [string]$Lab, [object[]]$Prev) {
  $v = New-Object System.Collections.ArrayList
  function Add-V($name, $ok, $note) { [void]$v.Add([pscustomobject]@{ check = $name; verdict = $(if ($ok) { 'PASS' } else { 'FAIL' }); note = $note }) }
  function Rows($test) { @($Rows | Where-Object { $_.test -eq $test }) }

  $ins = Rows 'anon_insert'; $upd = Rows 'anon_update'; $del = Rows 'anon_delete'
  Add-V 'coverage: 16 tables each for insert/update/delete' (($ins.Count -eq 16) -and ($upd.Count -eq 16) -and ($del.Count -eq 16)) "$($ins.Count)/$($upd.Count)/$($del.Count)"

  $idBad = @(($upd + $del) | Where-Object { $_.class -eq 'SKIPPED_NO_ID_COLUMN' })
  Add-V 'update/delete probes could run on every table' ($idBad.Count -eq 0) (($idBad | ForEach-Object { $_.table }) -join ',')

  $fb = Rows 'anon_fallback'
  Add-V 'anon fallback resolves to my-company (unchanged behaviour)' (@($fb | Where-Object { $_.class -eq 'ANON_RESOLVES_TO_MY_COMPANY' }).Count -eq 1) ''
  $id1 = Rows 'anon_identity'
  Add-V 'anon is not super admin and anon key is not a user' ((@($id1 | Where-Object { $_.class -in 'ANON_NOT_SUPER_ADMIN', 'ANON_KEY_IS_NOT_A_USER' }).Count) -eq 2) ''

  switch ($Lab) {
    'before' {
      $g = @(($ins + $upd + $del) | Where-Object { $_.class -eq 'GRANT_DENIED' })
      Add-V 'baseline: no anon write is grant-denied yet' ($g.Count -eq 0) (($g | ForEach-Object { "$($_.test):$($_.table)" }) -join ',')
    }
    'after_phase1' {
      $nd = @(($upd + $del) | Where-Object { $_.class -ne 'GRANT_DENIED' })
      Add-V 'Phase 1: anon UPDATE and DELETE grant-denied on all 16' ($nd.Count -eq 0) (($nd | ForEach-Object { "$($_.test):$($_.table)=$($_.class)" }) -join ',')
      $gi = @($ins | Where-Object { $_.class -eq 'GRANT_DENIED' })
      Add-V 'Phase 1: anon INSERT not yet grant-denied anywhere' ($gi.Count -eq 0) (($gi | ForEach-Object { $_.table }) -join ',')
    }
    'after_phase1b' {
      $nd = @(($upd + $del) | Where-Object { $_.class -ne 'GRANT_DENIED' })
      Add-V 'Phase 1 still holds: UPDATE and DELETE grant-denied on all 16' ($nd.Count -eq 0) (($nd | ForEach-Object { "$($_.test):$($_.table)=$($_.class)" }) -join ',')
      $notDenied = @($ins | Where-Object { $_.table -ne $script:KeepInsert -and $_.class -ne 'GRANT_DENIED' })
      Add-V 'Phase 1b: anon INSERT grant-denied on the 15 tables' ($notDenied.Count -eq 0) (($notDenied | ForEach-Object { "$($_.table)=$($_.class)" }) -join ',')
      $inv = @($ins | Where-Object { $_.table -eq $script:KeepInsert })
      Add-V 'Phase 1b: invoices anon INSERT NOT grant-denied (vendor portal)' (($inv.Count -eq 1) -and ($inv[0].class -ne 'GRANT_DENIED')) ($inv | ForEach-Object { $_.class })
    }
  }

  if ($Prev) {
    $pIns = @($Prev | Where-Object { $_.test -eq 'anon_insert' })
    if ($Lab -eq 'after_phase1') {
      $diff = @(); foreach ($r in $ins) { $p = $pIns | Where-Object { $_.table -eq $r.table } | Select-Object -First 1; if (-not $p -or $p.class -ne $r.class) { $diff += $r.table } }
      Add-V 'vs previous run: INSERT results identical (Phase 1 must not change INSERT)' ($diff.Count -eq 0) ($diff -join ',')
    }
    if ($Lab -eq 'after_phase1b') {
      $p = $pIns | Where-Object { $_.table -eq $script:KeepInsert } | Select-Object -First 1
      $r = $ins | Where-Object { $_.table -eq $script:KeepInsert } | Select-Object -First 1
      Add-V 'vs previous run: invoices INSERT result unchanged' ($p -and $r -and $p.class -eq $r.class) $(if ($p -and $r) { "$($p.class) -> $($r.class)" } else { 'missing' })
    }
    $pSel = @($Prev | Where-Object { $_.test -eq 'anon_select_count' }); $sel = Rows 'anon_select_count'
    $sd = @(); foreach ($r in $sel) { $p = $pSel | Where-Object { $_.table -eq $r.table } | Select-Object -First 1; if ($p -and $p.class -ne $r.class) { $sd += "$($r.table):$($p.class)->$($r.class)" } }
    Add-V 'vs previous run: anon SELECT counts unchanged (reads are out of scope)' ($sd.Count -eq 0) ($sd -join ',')
  }
  return , @($v)
}

# ------------------------------------------------------------ self test -----
function Invoke-SelfTest {
  $fail = 0
  function Check($name, $actual, $expected) {
    if ($actual -eq $expected) { Write-Host "  ok   $name" } else { Write-Host "  FAIL $name  (got '$actual', want '$expected')"; $script:selfFail++ }
  }
  $script:selfFail = 0
  Write-Host 'classifier'
  Check 'insert 201'            (Get-InsertClass 201 '')                                                           'INSERTED'
  Check 'insert grant denied'   (Get-InsertClass 401 '{"code":"42501","message":"permission denied for table invoices"}') 'GRANT_DENIED'
  Check 'insert grant 403'      (Get-InsertClass 403 '{"code":"42501","message":"permission denied for table vendors"}')  'GRANT_DENIED'
  Check 'insert rls denied'     (Get-InsertClass 403 '{"code":"42501","message":"new row violates row-level security policy for table \"vendors\""}') 'RLS_DENIED'
  Check 'insert not-null'       (Get-InsertClass 400 '{"code":"23502","message":"null value in column \"x\""}')   'POLICY_PASSED_CONSTRAINT'
  Check 'insert fk'             (Get-InsertClass 409 '{"code":"23503","message":"fk"}')                           'POLICY_PASSED_CONSTRAINT'
  Check 'insert other'          (Get-InsertClass 500 'oops')                                                      'OTHER_500_'
  Check 'write 204'             (Get-WriteClass 204 '')                                                           'ALLOWED_ZERO_ROWS'
  Check 'write grant denied'    (Get-WriteClass 401 '{"code":"42501","message":"permission denied for table x"}') 'GRANT_DENIED'
  Check 'write no id column'    (Get-WriteClass 400 '{"code":"PGRST204","message":"Could not find the id column"}') 'SKIPPED_NO_ID_COLUMN'

  Write-Host 'target guard'
  $mk = { param($claims) $h = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('{"alg":"HS256"}')).TrimEnd('=').Replace('+', '-').Replace('/', '_'); $p = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($claims)).TrimEnd('=').Replace('+', '-').Replace('/', '_'); "$h.$p.sig" }
  $stg = 'abcdefghijklmnopqrst'
  $okKey   = & $mk ('{"role":"anon","ref":"' + $stg + '"}')
  $svcKey  = & $mk ('{"role":"service_role","ref":"' + $stg + '"}')
  $prodKey = & $mk ('{"role":"anon","ref":"' + $script:ProdRef + '"}')
  $oddKey  = & $mk ('{"role":"anon","ref":"zzzzzzzzzzzzzzzzzzzz"}')
  Check 'staging ok'            ($null -eq (Test-StagingTarget "https://$stg.supabase.co" $okKey)) $true
  Check 'publishable key ok'    ($null -eq (Test-StagingTarget "https://$stg.supabase.co" 'sb_publishable_abc')) $true
  Check 'prod url refused'      ((Test-StagingTarget "https://$($script:ProdRef).supabase.co" $okKey) -like 'REFUSED*') $true
  Check 'prod url uppercase'    ((Test-StagingTarget "https://$($script:ProdRef.ToUpper()).supabase.co" $okKey) -like 'REFUSED*') $true
  Check 'prod ref in path'      ((Test-StagingTarget "https://$stg.supabase.co/$($script:ProdRef)" $okKey) -like 'REFUSED*') $true
  Check 'service_role refused'  ((Test-StagingTarget "https://$stg.supabase.co" $svcKey) -like 'REFUSED*') $true
  Check 'secret key refused'    ((Test-StagingTarget "https://$stg.supabase.co" 'sb_secret_abc') -like 'REFUSED*') $true
  Check 'prod key refused'      ((Test-StagingTarget "https://$stg.supabase.co" $prodKey) -like 'REFUSED*') $true
  Check 'ref mismatch refused'  ((Test-StagingTarget "https://$stg.supabase.co" $oddKey) -like 'REFUSED*') $true
  Check 'http url refused'      ((Test-StagingTarget "http://$stg.supabase.co" $okKey) -like 'REFUSED*') $true
  Check 'custom domain refused' ((Test-StagingTarget 'https://api.example.com' $okKey) -like 'REFUSED*') $true
  Check 'empty key refused'     ((Test-StagingTarget "https://$stg.supabase.co" '') -like 'REFUSED*') $true

  Write-Host 'expected ref guard'
  Check 'expected ref matches'        ($null -eq (Test-ExpectedStagingRef "https://$stg.supabase.co" $stg)) $true
  Check 'expected ref missing'        ((Test-ExpectedStagingRef "https://$stg.supabase.co" '') -like 'REFUSED*') $true
  Check 'expected ref is prod'        ((Test-ExpectedStagingRef "https://$($script:ProdRef).supabase.co" $script:ProdRef) -like 'REFUSED*') $true
  Check 'expected ref prod uppercase' ((Test-ExpectedStagingRef "https://$stg.supabase.co" $script:ProdRef.ToUpper()) -like 'REFUSED*') $true
  Check 'expected ref mismatch'       ((Test-ExpectedStagingRef "https://$stg.supabase.co" 'zzzzzzzzzzzzzzzzzzzz') -like 'REFUSED*') $true
  Check 'expected ref malformed'      ((Test-ExpectedStagingRef "https://$stg.supabase.co" 'short') -like 'REFUSED*') $true
  Check 'expected ref uppercase'      ((Test-ExpectedStagingRef "https://$stg.supabase.co" $stg.ToUpper()) -like 'REFUSED*') $true
  Check 'url not supabase refused'    ((Test-ExpectedStagingRef 'https://api.example.com' $stg) -like 'REFUSED*') $true

  Write-Host 'verdicts'
  function Mk($test, $table, $class) { [pscustomobject]@{ test = $test; table = $table; http_status = 0; class = $class; detail = '' } }
  function MkRun($insClass, $writeClass, $invClass) {
    $r = @(); $r += Mk 'anon_fallback' 'x' 'ANON_RESOLVES_TO_MY_COMPANY'; $r += Mk 'anon_identity' 'a' 'ANON_NOT_SUPER_ADMIN'; $r += Mk 'anon_identity' 'b' 'ANON_KEY_IS_NOT_A_USER'
    foreach ($t in $script:Tables) {
      $ic = $insClass; if ($t -eq 'invoices' -and $invClass) { $ic = $invClass }
      $r += Mk 'anon_insert' $t $ic; $r += Mk 'anon_update' $t $writeClass; $r += Mk 'anon_delete' $t $writeClass; $r += Mk 'anon_select_count' $t 'COUNT_0'
    }
    return , $r
  }
  $before = MkRun 'POLICY_PASSED_CONSTRAINT' 'ALLOWED_ZERO_ROWS' $null
  $p1     = MkRun 'POLICY_PASSED_CONSTRAINT' 'GRANT_DENIED' $null
  $p1b    = MkRun 'GRANT_DENIED' 'GRANT_DENIED' 'POLICY_PASSED_CONSTRAINT'
  $p1bBad = MkRun 'GRANT_DENIED' 'GRANT_DENIED' 'GRANT_DENIED'
  $p1Bad  = MkRun 'POLICY_PASSED_CONSTRAINT' 'ALLOWED_ZERO_ROWS' $null
  $anyFail = { param($vs) @($vs | Where-Object { $_.verdict -eq 'FAIL' }).Count }
  Check 'before passes'                     (& $anyFail (Get-Verdicts $before 'before' $null)) 0
  Check 'phase1 passes'                     (& $anyFail (Get-Verdicts $p1 'after_phase1' $before)) 0
  Check 'phase1 fails if writes still open' ((& $anyFail (Get-Verdicts $p1Bad 'after_phase1' $before)) -gt 0) $true
  Check 'phase1b passes'                    (& $anyFail (Get-Verdicts $p1b 'after_phase1b' $p1)) 0
  Check 'phase1b fails if invoices denied'  ((& $anyFail (Get-Verdicts $p1bBad 'after_phase1b' $p1)) -gt 0) $true
  Check 'phase1 fails if INSERT changed'    ((& $anyFail (Get-Verdicts $p1b 'after_phase1' $before)) -gt 0) $true

  if ($script:selfFail -gt 0) { Write-Host "SELFTEST FAILED: $($script:selfFail)"; exit 1 }
  Write-Host 'SELFTEST PASSED'
  exit 0
}

# ----------------------------------------------------------------- main -----
function Test-ExpectedStagingRef([string]$Url, [string]$Expected) {
  if ([string]::IsNullOrWhiteSpace($Expected)) {
    return 'REFUSED: -ExpectedStagingRef is required. Pass the staging project ref you verified in the dashboard.'
  }
  if ($Expected -ieq $script:ProdRef) { return 'REFUSED: -ExpectedStagingRef is the production project ref.' }
  if ($Expected -cnotmatch '^[a-z0-9]{20}$') {
    return 'REFUSED: -ExpectedStagingRef must be a 20-character lowercase project ref.'
  }
  if ($Url -notmatch '^https://([a-z0-9]{20})\.supabase\.co/?$') { return 'REFUSED: could not read the ref from -StagingUrl.' }
  if ($Matches[1] -cne $Expected) { return 'REFUSED: the ref in -StagingUrl does not equal -ExpectedStagingRef.' }
  return $null
}

function Start-Main {
  if ($SelfTest) { Invoke-SelfTest }

  if (-not $Label) { Write-Host 'REFUSED: -Label is required.'; exit 2 }
  if (-not $IConfirmThisIsStaging) { Write-Host 'REFUSED: pass -IConfirmThisIsStaging after checking the project is staging.'; exit 2 }
  $refWhy = Test-ExpectedStagingRef $StagingUrl $ExpectedStagingRef
  if ($refWhy) { Write-Host $refWhy; exit 2 }

  $key = $env:STAGING_ANON_KEY
  if ([string]::IsNullOrWhiteSpace($key)) {
    $sec = Read-Host 'Staging ANON key (input hidden)' -AsSecureString
    $key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
  }
  $why = Test-StagingTarget $StagingUrl $key
  if ($why) { Write-Host $why; exit 2 }

  $prev = $null
  if ($CompareWith) {
    if (-not (Test-Path -LiteralPath $CompareWith)) { Write-Host "REFUSED: -CompareWith file not found."; exit 2 }
    $prev = @(Import-Csv -LiteralPath $CompareWith)
  }
  elseif ($Label -ne 'before') { Write-Host "NOTE: no -CompareWith given; cross-run checks are skipped." }

  try { $rows = Invoke-StagingRun $StagingUrl.TrimEnd('/') $key } catch { Write-Host $_.Exception.Message; exit 2 }

  if (-not $OutDir) {
    $here = $PSScriptRoot; if (-not $here) { $here = (Get-Location).Path }
    $OutDir = Join-Path $here 'results'
  }
  New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
  $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
  $csv = Join-Path $OutDir "${Label}_$stamp.csv"
  $rows | Select-Object @{n = 'label'; e = { $Label } }, @{n = 'utc'; e = { (Get-Date).ToUniversalTime().ToString('s') } }, test, table, http_status, class, detail |
    Export-Csv -NoTypeInformation -LiteralPath $csv

  $verdicts = Get-Verdicts $rows $Label $prev
  $vcsv = Join-Path $OutDir "${Label}_${stamp}_verdicts.csv"
  $verdicts | Export-Csv -NoTypeInformation -LiteralPath $vcsv

  Write-Host ''
  $rows | Where-Object { $_.test -in 'anon_insert', 'anon_update', 'anon_delete' } | Sort-Object table, test |
    Format-Table table, test, http_status, class -AutoSize | Out-String | Write-Host
  $verdicts | Format-Table check, verdict, note -AutoSize -Wrap | Out-String | Write-Host
  Write-Host "Results : $csv"
  Write-Host "Verdicts: $vcsv"
  Write-Host 'Reminder: rows may have been inserted. Run staging_cleanup.sql before the next phase, then re-run staging_baseline.sql Block 1.'
  Write-Host 'A PASS here is staging behaviour only. It is not production approval.'
  if (@($verdicts | Where-Object { $_.verdict -eq 'FAIL' }).Count -gt 0) { exit 1 }
  exit 0
}

if ($MyInvocation.InvocationName -ne '.') { Start-Main }

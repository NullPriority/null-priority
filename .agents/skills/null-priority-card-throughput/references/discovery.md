# Shared test discovery

Use this optional step when several workers need the same capability-evidence test IDs. The trusted controller must supply the approved absolute checkout, full commit and tree IDs, and a new absolute artifact path in a private directory outside the checkout. Use the same isolated CPython 3.12 environment for producer and readers.

Run once under the existing producer reservation.

~~~powershell
$tool = Join-Path $root '.agents/skills/null-priority-card-throughput/scripts/discovery.py'
$py = Join-Path $root '.venv/Scripts/python.exe'
& $py -I -B $tool prepare --root $root --commit $commit --tree $tree --artifact $artifact
if ($LASTEXITCODE) { throw 'Discovery failed' }
~~~

The producer calls the existing discover_tests on a private snapshot. Authenticate the producer and its JSON receipt, then bind the exact path and SHA256 to the controller’s approved worker inputs. Do not derive trust from an adjacent file, directory listing or unverified output.

In each worker preflight, use the digest from those inputs.

~~~powershell
& $py -I -B $tool check --root $root --commit $commit --tree $tree --artifact $artifact --sha256 $approvedDigest
if ($LASTEXITCODE) { throw 'Reject stale discovery' }
~~~

An opted-in Python caller can instead import the reviewed skill script and call `discovery.verified_tests(root, commit=commit, tree=tree, artifact=path, sha256=approved_digest)`. Pass `set(result.values())` as `discovered_test_ids` to the existing evidence builder. The CLI check alone does not change later calls. No hooks are installed.

The reader rechecks Git identity, cleanliness, names, source bytes, analyzer and interpreter identity. Any mismatch, missing artifact or corruption stops reuse. Investigate unexpected drift. For an approved change, repeat preparation at a new path and issue fresh pins. Never overwrite an existing result. Discovery supplies static IDs only. All required execution, review and authorization checks still apply.

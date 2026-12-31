---
title: "Deployment boundary"
status: "current"
authoritative_source: "implemented single-process local server and security boundary"
verified: "2026-08-05"
audience: "operators and deployment reviewers"
maintenance: "hand-maintained"
---

# Deployment boundary

The planned public host is `nullpriority.com`. Null Priority currently supports
a single-process local deployment on a user-controlled machine. It does not provide a supported public Internet or multi-host mode.

The current runtime uses local SQLite control data, filesystem Game Records,
one in-process actor per loaded game, local Scryfall data and an on-demand
image cache. Multi-process ownership, rate limiting, abuse controls, backup
orchestration and rights-cleared hosted card assets remain separate work.

Do not expose the local server directly to an untrusted network. A hosted
deployment requires a separate architecture and security review covering
identity, authorization, storage, actor ownership, recovery, observability,
network controls, data retention and Scryfall/card-image terms. Until that work
is implemented and documented, use the [local operations guide](local-app.md).

## Use a verified HTTPS tunnel origin

Keep Null Priority bound to `127.0.0.1:8000` as the single application
process. Run a separate loopback [Caddy](https://caddyserver.com/docs/install)
listener on `127.0.0.1:8443` to terminate TLS and proxy HTTP and WebSockets to
that process. Switching the app to native TLS would require replacing the
working HTTP listener. The separate proxy can be verified before switching
the tunnel while one app continues to own SQLite and Game Records.

Set `MTG_SECURE_COOKIES=1` for the app used by either tunnel route. Preserve
the public origin `https://nullpriority.com`. Register Discord's callback as
`https://nullpriority.com/api/v1/auth/discord/callback` and configure the same
URL in the app. Select the token exchange mode in the server environment.
[Discord server settings](../architecture/server-runtime.md#optional-discord-sign-in)

The proxy sends the public Host and HTTPS scheme to the upstream and removes
client IP forwarding headers. Keep both listeners loopback-only. Leave the
application's allowed-origin list empty unless there is a specific additional
trusted browser origin.

### Prepare the certificate and listener

Use OpenSSL 3 and a private CA that you operate. Run Caddy as the
Windows operator who owns the leaf key. Create fresh key directories, grant
the current Windows SID explicit access, and remove inherited access before
generating any private key. Set the CA root path to your offline encrypted
storage.

```powershell
$originKeyRoot = 'C:/NullPriority-origin'
$originCaRoot = 'E:/NullPriority-origin-ca'
$originTrustRoot = 'C:/NullPriority-origin-trust'
$originSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$originGrant = '*' + $originSid + ':(OI)(CI)F'

New-Item -ItemType Directory -Path $originKeyRoot, $originCaRoot -ErrorAction Stop
foreach ($originPrivateRoot in $originKeyRoot, $originCaRoot) {
    icacls.exe $originPrivateRoot /grant:r $originGrant /inheritance:r
    if ($LASTEXITCODE) { throw 'Could not protect the key directory.' }
    icacls.exe $originPrivateRoot
}

openssl.exe genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -aes-256-cbc `
    -out "$originCaRoot/root.key"
if ($LASTEXITCODE) { throw 'Could not create the issuing CA key.' }
openssl.exe req -new -x509 -sha256 -days 1825 -key "$originCaRoot/root.key" `
    -out "$originCaRoot/origin-ca.pem" -subj '/CN=Null Priority private origin CA' `
    -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' `
    -addext 'keyUsage=critical,keyCertSign,cRLSign'
if ($LASTEXITCODE) { throw 'Could not issue the CA certificate.' }
```

The CA key is encrypted with the passphrase you provide to OpenSSL. Keep it
offline except when signing or renewing. Issue the first leaf into a versioned
directory. The leaf private key stays readable only by the operator.

```powershell
$originVersion = Join-Path $originKeyRoot 'v1'
New-Item -ItemType Directory -Path $originVersion -ErrorAction Stop
@'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:nullpriority.com
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
'@ | Set-Content "$originVersion/leaf.cnf" -Encoding ascii

openssl.exe req -new -newkey rsa:3072 -noenc -sha256 -subj '/CN=nullpriority.com' `
    -keyout "$originVersion/origin.key" -out "$originVersion/origin.csr"
if ($LASTEXITCODE) { throw 'Could not create the origin key and CSR.' }
openssl.exe x509 -req -sha256 -days 90 -in "$originVersion/origin.csr" `
    -CA "$originCaRoot/origin-ca.pem" -CAkey "$originCaRoot/root.key" -CAcreateserial `
    -extfile "$originVersion/leaf.cnf" -out "$originVersion/origin-chain.pem"
if ($LASTEXITCODE) { throw 'Could not issue the origin leaf.' }
openssl.exe verify -purpose sslserver -verify_hostname nullpriority.com `
    -CAfile "$originCaRoot/origin-ca.pem" "$originVersion/origin-chain.pem"
if ($LASTEXITCODE) { throw 'Origin certificate verification failed.' }
openssl.exe x509 -in "$originVersion/origin-chain.pem" -noout -dates -ext subjectAltName
icacls.exe "$originVersion/origin.key"

New-Item -ItemType Directory -Path $originTrustRoot
Copy-Item "$originCaRoot/origin-ca.pem" "$originTrustRoot/origin-ca.pem"
```

This CA signs the leaf directly, so Caddy serves only the leaf PEM. When
using an intermediate CA, serve the leaf followed by the intermediate PEMs.
Give the Cloudflare connector account read access to the public
`C:/NullPriority-origin-trust/origin-ca.pem` and directory traversal. Check
those rights under the actual connector account. Keep the connector account
outside both private-key directories. Grant access to the public copy with the
actual Windows service account in place of the example value.

```powershell
$originConnectorAccount = 'REPLACE_WITH_CLOUDFLARED_SERVICE_ACCOUNT'
icacls.exe $originTrustRoot /grant:r "$($originConnectorAccount):(RX)"
icacls.exe "$originTrustRoot/origin-ca.pem" /grant:r "$($originConnectorAccount):(R)"
```

Use the public CA PEM for explicit verification and leave the machine-wide
trust store untouched.

Save the configuration in an operator-owned `Caddyfile`. Adjust the PEM
paths to the protected files.

```caddyfile
{
	admin off
	persist_config off
	auto_https off

	servers {
		protocols h1 h2
		strict_sni_host on
	}
}

https://nullpriority.com:8443 {
	bind 127.0.0.1
	tls "C:/NullPriority-origin/v1/origin-chain.pem" "C:/NullPriority-origin/v1/origin.key"

	@operator_refresh path /api/v1/system/refresh /api/v1/system/refresh/
	respond @operator_refresh 403

	reverse_proxy 127.0.0.1:8000 {
		header_up Host nullpriority.com
		header_up X-Forwarded-Host nullpriority.com
		header_up X-Forwarded-Proto https
		header_up -X-Forwarded-For
		header_up -Forwarded
		header_up -CF-Connecting-IP
		header_up -True-Client-IP
		header_up -X-Real-IP
	}
}
```

Validate the configuration before starting Caddy. Run it with the protected
Windows service or operator account.

```powershell
caddy.exe validate --config Caddyfile --adapter caddyfile
caddy.exe run --config Caddyfile --adapter caddyfile
```

Before switching the tunnel, confirm that the expected build is ready via
the hostname and private trust root. This command connects to the local
proxy and uses the public hostname in TLS verification.

Use the app's CPython to trust the private CA for this check. The socket
dials the loopback listener and OpenSSL verifies the DNS name independently.

```powershell
@'
from http.client import HTTPResponse
import socket
import ssl

ctx = ssl.create_default_context(cafile="C:/NullPriority-origin-trust/origin-ca.pem")
with socket.create_connection(("127.0.0.1", 8443), timeout=10) as tcp:
    with ctx.wrap_socket(tcp, server_hostname="nullpriority.com") as tls:
        tls.sendall(b"GET /api/v1/health HTTP/1.1\r\nHost: nullpriority.com\r\nConnection: close\r\n\r\n")
        response = HTTPResponse(tls)
        response.begin()
        if response.status != 200:
            raise SystemExit(f"Origin returned HTTP {response.status}")
        print(response.read().decode())
'@ | .\.venv\Scripts\python.exe -B -
```

Check expiry regularly with
`openssl.exe x509 -checkend 2592000 -noout -in C:/NullPriority-origin/v1/origin-chain.pem`.
A nonzero exit means the leaf expires within 30 days or could not be read.
For renewal, set `$originVersion` to a fresh directory such as `v2` and repeat
leaf issuance and verification against the same CA. Confirm the key and leaf
match by comparing their public keys from `openssl.exe pkey -pubout` and
`openssl.exe x509 -pubkey -noout`. Point the Caddyfile at the new version,
validate it, restart Caddy at a maintenance boundary, and rerun health and the
authenticated game stream check. Keep the prior unexpired version for rollback.
The Null Priority process continues on HTTP during certificate renewal.

For CA rotation, distribute a bundle that trusts both roots before switching
the leaf, verify, then remove the old root after the rollback window. Caddy's
administrative API remains disabled.

### Switch the Cloudflare route

Change the route at an operator-approved time after local HTTPS and WSS
verification. Use these exact values for the private-CA profile.

| Cloudflare setting | Value |
| --- | --- |
| Public hostname | `nullpriority.com` |
| Service URL | `https://127.0.0.1:8443` |
| Origin Server Name | `nullpriority.com` |
| HTTP Host Header | `nullpriority.com` |
| CA Pool | `C:/NullPriority-origin-trust/origin-ca.pem` readable by the connector account |
| Match SNI to Host | Off |
| Disable TLS certificate verification | Off |

With a [locally managed Tunnel](https://developers.cloudflare.com/tunnel/troubleshooting/https-origins/),
these are the `service`, `originServerName`, `httpHostHeader`, `caPool`,
`matchSNItoHost` and `noTLSVerify` settings. Keep the existing access
policy on the public hostname. Verify the expected build, browser assets and
an authenticated game stream after changing the route. If verification fails,
restore the prior `http://127.0.0.1:8000` service and its origin parameters.
The application stays on the same runtime and data in either case.

## Serve compressed browser assets

The production Vite build creates smaller Brotli and gzip siblings for
eligible text and WebAssembly output. Ship them alongside the original
files. The HTTP server negotiates a variant with `Accept-Encoding`, keeps
the original MIME type and sends `Vary: Accept-Encoding`. Identity probes
and byte ranges use the original bytes. The public starter catalog also
accepts gzip. Private API data, encrypted print packs, game streams, images
and already compressed media bypass this handler. No CDN rewrite is needed.

Verify the same hashed script via the origin and public hostname with
`identity`, `br, gzip` and `gzip`. Check the decoded content against the
release file. Check transfer size separately since the edge can choose
a different encoder. Retain the no-transform policy for the browser shell.

## Verify the public hostname

The apex HTTP redirect uses status 308 and preserves the path and query.
The HTTPS response rules apply only to `nullpriority.com`. Verify the
one-day HSTS policy without preload or subdomain scope, `nosniff`, correct
JavaScript and CSS MIME types and ordinary guest entry. The document
policy restricts the base URL, plug-ins, framing and inline event handlers.
API and shared-deck paths retain their own referrer and content policies.
Check the homepage, guide, sign-in return, live game stream and artwork after
an origin or response-rule change. Avoid replacing a stronger route policy.

The domain is configured for no email. Its apex has a null MX and a
negative SPF policy. DMARC rejects unauthenticated mail, including subdomains,
and wildcard DKIM has an empty public key. Before enabling a mailbox,
forwarding or a domain sender, configure the provider's routing and
authentication records and verify alignment. The separate Outlook contact
uses its provider's mail policy.

## Public search discovery

The static lobby at `/` and the JavaScript-free player guide at `/guide.html`
are the public pages listed in `web/public/sitemap.xml`. The static
`/llms.txt` overview links to the same pages. Update these files and the
homepage metadata together when the public host or game scope changes.
The server adds `X-Robots-Tag: noindex` to other browser shell paths and
query-bearing shell URLs. Crawler directives do not enforce access control.

After a release, check that the public origin serves the sitemap as XML and
`/robots.txt` and `/llms.txt` as plain text. Confirm that the edge allows
public search crawlers and that the guide opens without a session. Submit the
sitemap to the site’s verified search consoles and inspect the two URLs.

## Seller verification

The static file `web/public/ads.txt` declares the authorized Google seller for
`nullpriority.com`. Verify its [public response](https://nullpriority.com/ads.txt)
as plain text after deploying. A successful response does not mean that Google
has approved the site. No advertising scripts run in the game.

Before enabling a unit, verify rights for the content, ad category restrictions,
privacy disclosures and consent requirements for the regions served. Keep
automatic placement off gameplay, private views, player choices and navigation.
Review the [Wizards policy](https://company.wizards.com/en/legal/fancontentpolicy)
and [Google game page guidance](https://support.google.com/adsense/answer/2768340).

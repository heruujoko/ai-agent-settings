---
name: verify-origin-pqc-tls
description: Use when auditing, building, or deploying a web service or reverse proxy behind Cloudflare to check TLS 1.3, hybrid post-quantum key exchange (X25519MLKEM768), and Cloudflare Full (strict) readiness on the origin leg.
---

# Verify Origin PQC TLS

Check whether a service and its reverse proxy support **TLS 1.3**, **hybrid post-quantum key exchange (`X25519MLKEM768`)**, and **Cloudflare Full (strict)** on the **origin leg (Cloudflare → VPS)**, not just the Cloudflare edge.

**Core principle:** Inspect where TLS actually terminates in the repo, and always probe the **origin IP directly**—testing a Cloudflare-proxied domain only proves the client → Cloudflare edge leg.

## Quick Reference

| TLS Terminator | Requirement for `X25519MLKEM768` | Silent Gotchas |
|---|---|---|
| **Go app** (terminates TLS directly) | Go **1.24+** in `go.mod` & build image | `GODEBUG=tlsmlkem=0` or `tls13=0`; custom `tls.Config.CurvePreferences` drops `X25519MLKEM768` unless listed; `MaxVersion < TLS1.3` |
| **Caddy** (default reverse proxy) | Caddy **v2.10+** (built with Go 1.24+) | Floating `caddy:2-alpine` tag hides running version; custom `tls` `protocols`/`curves` overrides |
| **Nginx / Apache** (external proxy) | OpenSSL **3.5+** + compatible build | Custom `ssl_ecdh_curve` or `ssl_protocols` blocking TLS 1.3 / `X25519MLKEM768` |
| **Plain HTTP app** (Rust/Node/Python behind proxy) | N/A in app — check the proxy in front | App listens on `:8080` plain HTTP; PQC/TLS is strictly a reverse-proxy concern |

## 1. Repository Audit

Run these read-only checks before assuming the stack or language:

```bash
# 1. Identify actual runtime and toolchain (don't assume Go)
ls -la && find . -maxdepth 4 -not -path '*/.git/*' \( -name 'go.mod' -o -name 'Cargo.toml' -o -name 'package.json' -o -name 'Dockerfile*' -o -name '*compose*' -o -name 'Caddyfile*' -o -name '*.env*' \) | sort

# 2. Check for TLS overrides, GODEBUG flags, and server binding
grep -rnE "GODEBUG|tlsmlkem|tls13|ListenAndServe|http\.Server|tls\.Config|CurvePreferences|MinVersion|MaxVersion|X25519MLKEM768|ssl_protocols|ssl_ecdh_curve" \
  --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=target --exclude-dir=vendor . || true
```

Report exact file paths and line numbers for:
- Language/toolchain versions (`go.mod`, `Dockerfile`, `.github/workflows/*.yml`).
- Whether the app binds plain HTTP (`0.0.0.0:8080`) or terminates TLS itself (`:443`).
- Reverse proxy image/version (flag floating tags like `caddy:2-alpine`), mapped ports (`80:80`, `443:443`), certificate mounts, and proxy config overrides.

## 2. Live Origin Verification

Distinguish **edge** (client → Cloudflare) from **origin** (Cloudflare → VPS).

```bash
DOMAIN="app.example.com"
ORIGIN_IP="<vps-ip>"

# Step A: Check proxied response headers (confirms Cloudflare + origin proxy)
curl -sI --max-time 10 "https://${DOMAIN}/" | grep -iE "^HTTP/|^(server|via|cf-ray|alt-svc):"

# Step B: Probe ORIGIN IP directly (bypasses Cloudflare edge!)
echo | openssl s_client -connect "${ORIGIN_IP}:443" -servername "${DOMAIN}" -tls1_3 2>&1 \
  | grep -iE "subject=|issuer=|Protocol|Cipher|Negotiated|verify return|error|alert"

# Step C: Force X25519MLKEM768 explicitly on origin
echo | openssl s_client -connect "${ORIGIN_IP}:443" -servername "${DOMAIN}" -tls1_3 -groups X25519MLKEM768 2>&1 \
  | grep -iE "Protocol|Cipher|Negotiated|verify return|error|alert"

# Step D: Confirm origin HTTP response bypassing Cloudflare
curl -sI --max-time 10 --resolve "${DOMAIN}:443:${ORIGIN_IP}" "https://${DOMAIN}/" | grep -iE "^HTTP/|^(server|via|alt-svc):"
```

Optional on the VPS to verify exact proxy build:
```bash
docker compose exec caddy caddy version
docker compose exec caddy caddy build-info | grep -iE "go|version"
```

*(Note: `openssl s_client -groups X25519MLKEM768` requires OpenSSL 3.5+ on the client running the probe; check `openssl version` first.)*

## 3. Verdict Format

Summarize concisely with evidence:
- **TLS 1.3 (origin leg):** Yes / No / Needs change — cite `Protocol:` and `Cipher:`.
- **`X25519MLKEM768` (origin leg):** Yes / No / Needs change — cite `Negotiated TLS1.3 group:`.
- **Cloudflare Full (strict) ready:** Yes / No — cite `subject=`, `issuer=`, and `Verify return code: 0 (ok)`.
- **Minimal changes needed:** Pin floating proxy tags (e.g., `caddy:2.10-alpine`), remove blocking `GODEBUG`/`CurvePreferences` overrides, or mount a valid Let's Encrypt / Cloudflare Origin CA cert.

## Common Mistakes

| Mistake | Fix |
|---|---|
| Testing `https://${DOMAIN}` and claiming origin supports PQC | That tests the Cloudflare edge; always pass `-connect ${ORIGIN_IP}:443 -servername ${DOMAIN}` |
| Assuming the app container terminates TLS | Check `src/main.*`, `Dockerfile`, and `docker-compose*.yml`; many services sit plain-HTTP behind Caddy/Nginx |
| Trusting floating `caddy:2-alpine` without checking | Pin to a known Go 1.24+ release (e.g. `caddy:2.10-alpine`) or verify live on VPS |
| Overriding Go `tls.Config.CurvePreferences` | Omit it or include `tls.X25519MLKEM768` explicitly |
| Missing cert verification for Full (strict) | Confirm `Verify return code: 0 (ok)` with a publicly trusted cert or Cloudflare Origin CA cert |

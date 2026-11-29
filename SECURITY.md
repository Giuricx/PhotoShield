# Security policy

PhotoShield includes cryptographic code (`photoshield/trust.py` and the browser verifier in `docs/index.html`).

## Reporting a vulnerability
Please **do not open a public issue** for a security problem. Use GitHub's private reporting:
the repository's **Security** tab → **Report a vulnerability**. Describe what you found and how to reproduce it.

## Scope worth knowing
- The private key (`photoshield_private.pem`) is encrypted with your passphrase and must never be shared or committed.
- A valid signature proves that *a key* signed a file, not who owns that key: always compare the fingerprint
  with the one the person publishes on their official channels.
- The image protection is experimental and gives no guarantee; that is a known limitation, not a vulnerability.

## What we use
Ed25519 signatures via the Python `cryptography` package and the browser's Web Crypto API; SHA-256 hashes.
No custom cryptography is implemented.

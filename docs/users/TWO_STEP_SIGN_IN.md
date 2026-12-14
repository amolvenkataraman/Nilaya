# Two-step sign-in

Each person can turn it on in **Settings › Two-step sign-in**. After that, signing in on a new browser or phone asks
for a 6-digit code from an authenticator app (any TOTP app: Aegis, 2FAS, Google or Microsoft Authenticator, password
managers) after the password. Code, under `server/nilaya/users/`: `two_factor.py`, the sign-in step in `auth_api.py`
(`check_code`), the endpoints in `api_v2.py` (`/api/v3/me/2fa/...`); phones sign in through
`server/nilaya/apikeys/devices.py`.

## For people

- **Turning it on:** scan the QR code (or type the key), enter a code from the app and your password. You get 10
  recovery codes, shown once; copy or download them.
- **Signing in:** password, then the code. "Don't ask again on this browser" (on by default) skips the code there for
  30 days. A new password, turning two-step sign-in off, or an admin's reset makes every browser ask again.
- **Phones:** asked once, when the phone signs in. Phones signed in before it was turned on stay signed in.
- **Lost phone:** sign in with a recovery code (each works once), then make new codes or turn it off and on again.
  Lost the codes too: a staff member resets it in the admin (Users › select › *Reset two-step sign-in*), or the
  server's owner runs `manage.py reset_2fa <username>`. Either is logged and the person is notified.
- Turning it off and making new recovery codes need the password again, so a browser left signed in can't do either.

## What never asks for a code

The code guards the password. Credentials that are already separate keep working unchanged:

| Credential | Why it's unaffected |
|---|---|
| API keys (Settings › API keys) | Made from a signed-in browser, scoped, revocable; never accepted by `/me/2fa` |
| Phone app keys and device tokens (`/devices/app-key`) | The device token is what the code was asked for at the phone's sign-in |

## Security choices

- **The key is encrypted at rest** with Fernet (AES-128-CBC + HMAC), under `totp_key.txt` next to `secret.txt` in
  the `[paths] secrets` folder. A database dump or backup alone can't make codes. It isn't derived from `SECRET_KEY`, so rotating that keeps
  everyone's two-step sign-in. Without the file it can't be turned on (Settings says so); a wrong file stops the code
  step with a 503 and a log line. Back it up with the other secrets: losing it means resetting everyone's.
- The key is shown only while turning it on, and lives in the session (encrypted) until a code confirms it.
- **Each code works once:** the newest accepted time step is stored and older or equal steps are refused, also for
  the code that turned it on. Codes are compared in constant time; the code from the step before and after is
  accepted for clock drift.
- **Recovery codes** (10 characters, no look-alike letters, ~50 bits) are stored as SHA-256 and removed when used.
- **Wrong codes** are counted per account, apart from wrong passwords and apart for local and remote clients (as for
  passwords): from the 5th, each makes that side wait 1, 2, 4 ... 60 minutes; forgotten an hour after the last one or
  on a right code. The first wrong code each hour notifies the person: someone has their password.
- **Remembered browsers:** a signed cookie per person (`nilaya_trust_…`, HttpOnly, SameSite=Lax, Secure like the
  session cookie, path `/api/v3/auth/`) holding an HMAC of the person, when two-step sign-in was turned on and their
  password hash. Nothing is stored on the server.
- Notifications (Security, high priority): turned on, off, reset by an admin, new recovery codes, a recovery code used,
  a wrong code.

The numbers are `settings.TWO_FACTOR` (`server/nilaya/settings.py`).

## API

Browser: `POST /api/v3/auth/login` takes `code` and `remember` besides `username` and `password`. Phones:
`POST /api/v3/devices/sign-in` takes `code`. With two-step sign-in on, a right password without a (right) code gets:

```
403 {"detail": "Enter the code from your authenticator app.", "code_required": true, "trust_days": 30}
```

The client shows a code field and sends the same request again with `code` (6 digits, or a recovery code; spaces and
dashes are ignored). A wrong or used code gets the same 403 with another `detail`; too many get 429 with `Retry-After`.

What the phone apps need: on a 403 with `code_required`, show a code field (`KeyboardType.Number`, autofill hint for
one-time codes, a "Use a recovery code" switch to text) and post `devices/sign-in` again with `code`. Today's apps treat
the 403 as an error and show its `detail`, so they explain why sign-in stopped instead of failing silently.

Settings: `GET /me/2fa` (status), `POST /me/2fa/setup` (a new key: QR as a `data:image/svg+xml` URL, the key, the
`otpauth://` link), `POST /me/2fa/enable` (`code`, `password` → the recovery codes), `POST /me/2fa/recovery-codes`
(`password`), `POST /me/2fa/disable` (`password`). Signed-in browsers only.

## Setting up a server

`cryptography` and `segno` are in `server/requirements.txt`, and the `TwoFactor` table is in the users app's first
migration. What a server needs is the key file, in its `[paths] secrets` folder
([UPGRADING.md](../UPGRADING.md#server-files-and-settings)). From the checkout, with the default `secrets`:

```bash
.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))" > secrets/totp_key.txt
chmod 600 secrets/totp_key.txt   # owned by the user Daphne runs as; back it up with secret.txt
```

Then restart Daphne. A server moved from v2 copies its v2 `totp_key.txt` into the secrets folder
([v3/CUTOVER.md](../v3/CUTOVER.md)), so everyone's two-step sign-in keeps working. `localdev/setup.sh` makes the
file for a local copy.

#!/usr/bin/env bash
# Keep the same signer across local rebuilds so macOS can retain privacy grants.
# Explicit identities (including '-' for disposable ad-hoc tests) take precedence.
set -eu
app="${1:?usage: sign_app.sh APP}"
identity="${TRACE_SIGN_IDENTITY:-${LMEMM_SIGN_IDENTITY:-}}"
if [ -z "$identity" ]; then
  identity="$(security find-identity -v -p codesigning | awk '/"Trace Local Development"$/ {print $2; exit}')"
fi
if [ -z "$identity" ]; then
  echo 'No stable Trace signing identity. Set TRACE_SIGN_IDENTITY to a code-signing identity; use TRACE_SIGN_IDENTITY=- only for disposable tests. Ad-hoc updates invalidate macOS privacy grants.' >&2
  exit 1
fi
codesign --sign "$identity" --force --deep "$app"
codesign --verify --deep --strict "$app"
echo "Signed $app with $identity"

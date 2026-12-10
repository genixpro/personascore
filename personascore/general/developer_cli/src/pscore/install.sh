#!/usr/bin/env bash
# Run the complete installer only after Bash has received its final line.
set -euo pipefail

fail() { echo "Persona Score: $*" >&2; exit 1; }

verify() {
  local actual
  if command -v sha256sum >/dev/null; then
    actual=$(sha256sum < "$1")
  else
    actual=$(shasum -a 256 < "$1")
  fi
  [[ ${actual%% *} == "$2" ]] || fail "Checksum mismatch for $1"
}

install_cli() {
  local revision=b3afbf596bf474ba753f59665b73acfc37a171c3
  local root="$HOME/.local/share/personascore" bin="$HOME/.local/bin"
  local command="$bin/pscore" launcher="$root/launch" source="$root/source"
  if [[ -e "$command" || -L "$command" ]]; then
    [[ -L "$command" && $(readlink "$command") == "$launcher" ]] || fail "$command already exists"
  fi
  mkdir -p "$root" "$bin"
  mkdir "$root/install.lock" || fail "Check for an install in progress at $root/install.lock"
  # Use a private staging directory on the same filesystem for atomic publication.
  stage="$root/install.lock"
  trap 'rm -rf -- "$stage"' EXIT
  if [[ -e "$source" || -L "$source" ]]; then
    [[ -f "$source/.installed-revision" && $(cat "$source/.installed-revision") == "$revision" ]] ||
      fail "$source already exists. Preserve or move it before installing."
  else
    curl -fsSL "https://codeload.github.com/genixpro/personascore/tar.gz/$revision" -o "$stage/source.tar.gz"
    verify "$stage/source.tar.gz" 6814f7b6eb1b876fd56ec7cf45e81a39a3c3dca07690610479fa3ebc713ab26f
    mkdir "$stage/source"
    tar -xzf "$stage/source.tar.gz" --strip-components=1 -C "$stage/source"
    echo "$revision" > "$stage/source/.installed-revision"
    mv "$stage/source" "$source"
  fi

  export PATH="$root/tools:$PATH"
  if ! command -v uv >/dev/null; then
    curl -fsSL https://astral.sh/uv/0.13.9/install.sh -o "$stage/uv-install.sh"
    verify "$stage/uv-install.sh" ccc888115ac831bd9c30855c1d4abeae32fce679701d2aac8e72eb0beffb41c2
    UV_UNMANAGED_INSTALL="$root/tools" sh "$stage/uv-install.sh"
  fi
  "$source/pscore" --help >/dev/null
  cat > "$stage/launch" <<'LAUNCH'
#!/bin/sh
export PATH="$HOME/.local/share/personascore/tools:$PATH"
exec "$HOME/.local/share/personascore/source/pscore" "$@"
LAUNCH
  chmod 755 "$stage/launch"
  mv "$stage/launch" "$launcher"
  [[ -L "$command" ]] || ln -s "$launcher" "$command"
  echo "Installed $command"
  if [[ $(command -v pscore || true) != "$command" ]]; then
    echo 'Add this to your shell profile and run it now: export PATH="$HOME/.local/bin:$PATH"'
  fi
  echo "Try: pscore --help"
  echo "For local scoring and the web app, install Node 22.12+ with npm, then run: pscore install"
  echo "Configure $source/.env. With a MongoDB replica set running, start the web app with: pscore dev"
}

install_cli

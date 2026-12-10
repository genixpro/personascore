#!/usr/bin/env bash
# Run the complete installer only after Bash has received its final line.
set -euo pipefail

fail() { echo "Persona Score: $*" >&2; exit 1; }

cleanup() {
  local status=$?
  if [[ -n "$rollback_source" ]]; then
    if [[ -e "$rollback_source" ]]; then
      mv "$rollback_source" "$stage/failed-source" || fail "Could not clean up $rollback_source"
    fi
    if [[ -n "$rollback_backup" ]]; then
      mv "$rollback_backup" "$rollback_source" || fail "Restore the previous release from $rollback_backup"
    fi
  fi
  rm -rf -- "$stage"
  return "$status"
}

verify() {
  local actual
  if command -v sha256sum >/dev/null; then
    actual=$(sha256sum < "$1")
  elif command -v shasum >/dev/null; then
    actual=$(shasum -a 256 < "$1")
  else
    fail "Install sha256sum or shasum so the installer can verify downloads, then run the installer again."
  fi
  [[ ${actual%% *} == "$2" ]] || fail "Checksum mismatch for $1"
}

install_cli() {
  [[ -n "${HOME:-}" ]] || fail "Set HOME to your user directory, then run the installer again."
  local revision=3899200a32f23fd8d0e7a9e97a2a662d9efeb9c0
  local root="$HOME/.local/share/personascore" bin="$HOME/.local/bin"
  local command="$bin/pscore" launcher="$root/launch" source="$root/source"
  local previous="" backup="" dependency
  for dependency in curl tar gzip mkdir mv rm readlink cat ln chmod; do
    command -v "$dependency" >/dev/null || fail "Install $dependency, then run the installer again."
  done
  if [[ -e "$command" || -L "$command" ]]; then
    [[ -L "$command" && $(readlink "$command") == "$launcher" ]] ||
      fail "$command already exists. Move it or use a different installation before retrying."
  fi
  if [[ -L "$launcher" || ( -e "$launcher" && ! -f "$launcher" ) ]]; then
    fail "The launcher path $launcher is already in use. Move it to a backup, then run the installer again."
  fi
  mkdir -p "$root" "$bin" || fail "Check write permissions for $root and $bin."
  stage="$root/install.lock"
  (umask 077 && mkdir "$stage") ||
    fail "An install may be in progress at $stage. If no installer is running, remove that lock directory and retry."
  rollback_backup=""
  rollback_source=""
  trap cleanup EXIT
  if [[ -e "$source" || -L "$source" ]]; then
    if [[ -d "$source" && ! -L "$source" && -f "$source/.installed-revision" ]]; then
      previous=$(cat "$source/.installed-revision")
    fi
    [[ "$previous" =~ ^[a-f0-9]{40}$ ]] || fail "$source already exists. Move it to a backup before installing."
    if [[ "$previous" != "$revision" ]]; then
      if [[ -e "$source/.env" || -e "$source/personascore.toml" || -e "$source/.local" ]]; then
        fail "A local app installation exists at $source. Stop it with pscore stop if running. Move the source directory to a backup, rerun the installer, then migrate its configuration and data."
      fi
      backup="$root/source.backup-$previous"
      [[ ! -e "$backup" && ! -L "$backup" ]] || fail "$backup already exists. Move that backup before retrying."
    fi
  fi
  if [[ "$previous" != "$revision" ]]; then
    curl -fsSL "https://codeload.github.com/genixpro/personascore/tar.gz/$revision" -o "$stage/source.tar.gz" ||
      fail "Could not download Persona Score. Check your internet connection and try again."
    verify "$stage/source.tar.gz" f26cd84f21461e3d3c64a24930505e875542096258d8f1aecf6465d5a4a3bf7f
    mkdir "$stage/source"
    tar -xzf "$stage/source.tar.gz" --strip-components=1 -C "$stage/source" ||
      fail "Could not unpack Persona Score. Check available disk space and try again."
    echo "$revision" > "$stage/source/.installed-revision"
  fi

  export PATH="$root/tools:$PATH"
  if ! command -v uv >/dev/null; then
    curl -fsSL https://astral.sh/uv/0.13.9/install.sh -o "$stage/uv-install.sh" ||
      fail "Could not download uv. Check your internet connection and try again."
    verify "$stage/uv-install.sh" ccc888115ac831bd9c30855c1d4abeae32fce679701d2aac8e72eb0beffb41c2
    UV_UNMANAGED_INSTALL="$root/tools" sh "$stage/uv-install.sh" ||
      fail "Could not install uv. Correct the error above, or install uv on PATH and rerun the installer."
  fi
  if [[ "$previous" != "$revision" ]]; then
    if [[ -n "$backup" ]]; then
      mv "$source" "$backup" || fail "Could not back up the previous release to $backup."
      rollback_backup="$backup"
    fi
    rollback_source="$source"
    mv "$stage/source" "$source" || fail "Could not install Persona Score in $source."
  fi
  "$source/pscore" --help >/dev/null || fail "Could not start Persona Score. Correct the error above and run the installer again."
  cat > "$stage/launch" <<'LAUNCH'
#!/bin/sh
export PATH="$HOME/.local/share/personascore/tools:$PATH"
exec "$HOME/.local/share/personascore/source/pscore" "$@"
LAUNCH
  chmod 755 "$stage/launch"
  mv "$stage/launch" "$launcher"
  [[ -L "$command" ]] || ln -s "$launcher" "$command"
  rollback_source=""
  echo "Installed $command"
  if [[ -n "$backup" ]]; then
    echo "Previous release saved at $backup"
  fi
  if [[ $(command -v pscore || true) != "$command" ]]; then
    echo 'Add this to your shell profile and run it now: export PATH="$HOME/.local/bin:$PATH"'
  fi
  echo "Connect to your hosted account with: pscore login"
  echo "For local scoring and the web app, install Node 22.12+ with npm, then run: pscore install"
  echo "Then start the web app with: pscore dev"
}

install_cli

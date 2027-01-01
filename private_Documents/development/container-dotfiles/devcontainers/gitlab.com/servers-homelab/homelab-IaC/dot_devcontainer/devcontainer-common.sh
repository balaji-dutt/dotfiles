#!/usr/bin/env bash

# Shared helpers for the Homelab IaC devcontainer lifecycle scripts.
# Keep this file side-effect free: define functions only.

load_opencode_env_file() {
  local env_file restore_allexport
  env_file="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/opencode.env"

  case $- in
    *a*)
      set +a
      restore_allexport=1
      ;;
    *)
      restore_allexport=0
      ;;
  esac

  if [[ -r "$env_file" ]]; then
    set -a
    # shellcheck disable=SC1090
    . "$env_file"
  fi

  if [[ "$restore_allexport" -eq 0 ]]; then
    set +a
  else
    set -a
  fi
}

ensure_git_safe_directories() (
  set -Eeuo pipefail

  local workspace_root safe_dirs_file safe_dirs_dir safe_dirs_tmp
  local existing_output existing_dir candidate_dir git_config_rc
  local -a safe_dirs

  workspace_root="${1:-}"
  safe_dirs_file="${2:-/home/vscode/persistent-data/git/safe-dirs}"

  if [[ -z "$workspace_root" || -z "$safe_dirs_file" ]]; then
    echo "ERROR: Git safe-directory configuration is missing required input." >&2
    return 1
  fi
  if ! command -v git >/dev/null 2>&1; then
    echo "ERROR: Git safe-directory configuration requires git." >&2
    return 1
  fi

  while [[ "$workspace_root" != / && "$workspace_root" == */ ]]; do
    workspace_root="${workspace_root%/}"
  done

  safe_dirs=()
  if [[ -e "$safe_dirs_file" && ! -f "$safe_dirs_file" ]]; then
    echo "ERROR: Existing Git safe-directory configuration is invalid." >&2
    return 1
  fi
  if [[ -f "$safe_dirs_file" ]]; then
    git_config_rc=0
    existing_output="$(git config --file "$safe_dirs_file" --get-all safe.directory 2>/dev/null)" || git_config_rc=$?
    if [[ "$git_config_rc" -gt 1 ]]; then
      echo "ERROR: Existing Git safe-directory configuration is invalid." >&2
      return 1
    fi
    while IFS= read -r existing_dir; do
      [[ -n "$existing_dir" ]] || continue
      case "$existing_dir" in
        "*" | "/*" | */\*\*) continue ;;
      esac
      safe_dirs+=("$existing_dir")
    done <<<"$existing_output"
  fi

  safe_dirs+=( \
    "$workspace_root" \
    "$workspace_root/.git" \
    "$workspace_root/worktrees/*" \
  )

  safe_dirs_dir="$(dirname -- "$safe_dirs_file")"
  if ! mkdir -p "$safe_dirs_dir"; then
    echo "ERROR: Could not prepare Git safe-directory storage." >&2
    return 1
  fi
  if ! safe_dirs_tmp="$(mktemp "$safe_dirs_dir/safe-dirs.XXXXXX")"; then
    echo "ERROR: Could not prepare Git safe-directory configuration." >&2
    return 1
  fi
  trap 'rm -f "$safe_dirs_tmp"' EXIT

  while IFS= read -r candidate_dir; do
    [[ -n "$candidate_dir" ]] || continue
    if ! git config --file "$safe_dirs_tmp" --add safe.directory "$candidate_dir"; then
      echo "ERROR: Could not write Git safe-directory configuration." >&2
      return 1
    fi
  done < <(printf '%s\n' "${safe_dirs[@]}" | LC_ALL=C sort -u)

  if ! mv -f "$safe_dirs_tmp" "$safe_dirs_file"; then
    echo "ERROR: Could not install Git safe-directory configuration." >&2
    return 1
  fi
  trap - EXIT
)

initialize_agent_of_empires_storage() {
  python3 - "$1" "$2" <<'PY'
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import stat
import sys

legacy, root = map(Path, sys.argv[1:])
lock_name = ".dotfiles-aoe-storage.lock"
marker_name = ".dotfiles-aoe-storage-v1"
pending_name = ".dotfiles-aoe-migration-pending"
marker_value = b"aoe-storage-v1\n"

def require_directory(directory):
    if not stat.S_ISDIR(directory.lstat().st_mode):
        raise ValueError("storage root must be a real directory")

def snapshot(directory):
    result = {}
    for item in sorted(directory.iterdir()):
        info = item.lstat()
        mode = stat.S_IMODE(info.st_mode)
        if stat.S_ISLNK(info.st_mode):
            result[item.name] = ("link", os.readlink(item))
        elif stat.S_ISDIR(info.st_mode):
            result[item.name] = ("directory", mode, snapshot(item))
        elif stat.S_ISREG(info.st_mode):
            digest = hashlib.sha256()
            with item.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            result[item.name] = ("file", mode, info.st_mtime_ns, digest.digest())
        else:
            raise ValueError("unsupported special file in AoE storage")
    return result

def create_private(file_path, content):
    descriptor = os.open(file_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())

def seed_state():
    try:
        create_private(root / "state.toml", b"has_seen_welcome = true\n")
    except FileExistsError:
        pass

try:
    require_directory(root)
    if legacy.is_symlink() or (legacy.exists() and not legacy.is_dir()):
        raise ValueError("legacy AoE root must be a real directory or absent")
    common = Path(os.path.commonpath((legacy.resolve(), root.resolve())))
    if common in (legacy.resolve(), root.resolve()):
        raise ValueError("AoE storage roots must not overlap")
    descriptor = os.open(root / lock_name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode) or os.fstat(lock.fileno()).st_nlink != 1:
            raise ValueError("unsafe AoE initialization lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = root / marker_name
        if marker.exists() or marker.is_symlink():
            if marker.is_symlink() or not marker.is_file() or marker.read_bytes() != marker_value:
                raise ValueError("invalid AoE storage completion marker")
            seed_state()
        else:
            if any(item.name != lock_name for item in root.iterdir()):
                raise ValueError("nonempty or incomplete AoE destination; recover explicitly from retained data")
            before = snapshot(legacy) if legacy.exists() else {}
            if {lock_name, marker_name, pending_name} & before.keys():
                raise ValueError("legacy AoE data contains reserved storage control files")
            create_private(root / pending_name, b"migration in progress\n")
            if legacy.exists():
                for item in legacy.iterdir():
                    target = root / item.name
                    if item.is_dir() and not item.is_symlink():
                        shutil.copytree(item, target, symlinks=True)
                    else:
                        shutil.copy2(item, target, follow_symlinks=False)
                after = snapshot(legacy)
                copied = snapshot(root)
                for name in (lock_name, pending_name):
                    copied.pop(name, None)
                if before != after or before != copied:
                    raise ValueError("AoE migration verification failed; source retained")
            seed_state()
            create_private(root / (marker_name + ".tmp"), marker_value)
            os.replace(root / (marker_name + ".tmp"), marker)
            (root / pending_name).unlink()
except ValueError as error:
    print(f"ERROR: AoE storage initialization refused: {error}; source retained, explicit recovery required.", file=sys.stderr)
    sys.exit(1)
except BlockingIOError:
    print("ERROR: AoE storage initialization is already in progress; no data copied.", file=sys.stderr)
    sys.exit(1)
except (OSError, shutil.Error):
    print("ERROR: AoE storage initialization refused or failed; stop AoE and inspect the mounted destination and retained legacy source before recovery.", file=sys.stderr)
    sys.exit(1)
PY
}

ensure_agent_of_empires_storage() {
  local aoe_legacy_dir aoe_config_dir
  aoe_legacy_dir="${1:-/home/vscode/persistent-data/agent-of-empires}"
  aoe_config_dir="${2:-$HOME/.config/agent-of-empires}"

  if [[ -L "$aoe_config_dir" || ! -d "$aoe_config_dir" ]] || ! mountpoint -q -- "$aoe_config_dir"; then
    echo "ERROR: AoE requires a real dedicated volume at $aoe_config_dir; deploy the mount configuration and rebuild the container." >&2
    return 1
  fi
  if ! sudo chown vscode:vscode -- "$aoe_config_dir"; then
    echo "ERROR: Could not prepare AoE volume ownership." >&2
    return 1
  fi
  initialize_agent_of_empires_storage "$aoe_legacy_dir" "$aoe_config_dir"
}

migrate_directory_to_persistent_target() {
  local source_dir target_dir skip_name target_has_content item item_name
  source_dir="$1"
  target_dir="$2"
  skip_name="$3"
  target_has_content=0

  if [[ -n "$(find "$target_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    target_has_content=1
  fi

  while IFS= read -r -d '' item; do
    item_name="$(basename "$item")"
    if [[ "$item_name" == "$skip_name" && -L "$item" && "$(readlink "$item")" == "$target_dir" ]]; then
      echo "Skipping stale nested OpenCode symlink artifact: $item"
      continue
    fi

    if [[ "$target_has_content" -eq 1 ]]; then
      cp -an "$item" "$target_dir"/
    else
      cp -a "$item" "$target_dir"/
    fi
  done < <(find "$source_dir" -mindepth 1 -maxdepth 1 -print0)
}

ensure_opencode_persistence_link() {
  local target_dir link_path skip_name
  target_dir="$1"
  link_path="$2"
  skip_name="$(basename "$target_dir")"

  mkdir -p "$target_dir" "$(dirname "$link_path")"

  if [[ -L "$link_path" ]]; then
    ln -sfn "$target_dir" "$link_path"
    return 0
  fi

  if [[ -d "$link_path" ]]; then
    migrate_directory_to_persistent_target "$link_path" "$target_dir" "$skip_name"
    rm -rf "$link_path"
  elif [[ -e "$link_path" ]]; then
    rm -rf "$link_path"
  fi

  ln -sfn "$target_dir" "$link_path"
}

ensure_opencode_persistence_links() {
  local persistent_root config_home cache_home data_home state_home
  persistent_root="${1:-/home/vscode/persistent-data/opencode}"
  config_home="${2:-$HOME/.config}"
  cache_home="${3:-$HOME/.cache}"
  data_home="${4:-$HOME/.local/share}"
  state_home="${5:-$HOME/.local/state}"

  ensure_opencode_persistence_link "$persistent_root/config" "$config_home/opencode"
  ensure_opencode_persistence_link "$persistent_root/cache" "$cache_home/opencode"
  ensure_opencode_persistence_link "$persistent_root/share" "$data_home/opencode"
  ensure_opencode_persistence_link "$persistent_root/state" "$state_home/opencode"
}

ensure_claude_persistence_links() {
  local claude_persist_dir claude_config_persist_dir
  local claude_config_dir claude_home_config claude_home_config_persist

  claude_persist_dir="${1:-/home/vscode/persistent-data/claude}"
  claude_config_persist_dir="$claude_persist_dir/config"
  claude_config_dir="${2:-$HOME/.claude}"
  claude_home_config="${3:-$HOME/.claude.json}"
  claude_home_config_persist="$claude_persist_dir/.claude.json"

  mkdir -p "$claude_config_persist_dir"

  if [[ -L "$claude_config_dir" ]]; then
    ln -sfn "$claude_config_persist_dir" "$claude_config_dir"
  else
    if [[ -d "$claude_config_dir" ]]; then
      if [[ -n "$(find "$claude_config_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
        if [[ -n "$(find "$claude_config_persist_dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
          cp -an "$claude_config_dir"/. "$claude_config_persist_dir"/
        else
          cp -a "$claude_config_dir"/. "$claude_config_persist_dir"/
        fi
      fi
      rm -rf "$claude_config_dir"
    elif [[ -e "$claude_config_dir" ]]; then
      rm -f "$claude_config_dir"
    fi

    ln -sfn "$claude_config_persist_dir" "$claude_config_dir"
  fi

  if [[ -L "$claude_home_config" ]]; then
    ln -sfn "$claude_home_config_persist" "$claude_home_config"
  else
    if [[ -f "$claude_home_config" ]]; then
      if [[ ! -e "$claude_home_config_persist" ]] || \
        ! cmp -s "$claude_home_config" "$claude_home_config_persist"; then
        cp -a "$claude_home_config" "$claude_home_config_persist"
      fi
      rm -f "$claude_home_config"
    elif [[ -e "$claude_home_config" ]]; then
      rm -rf "$claude_home_config"
    fi

    ln -sfn "$claude_home_config_persist" "$claude_home_config"
  fi
}

opencode_managed_source_dir() {
  local candidate

  for candidate in \
    /home/vscode/.host-dotfiles/private_dot_config/opencode \
    /tmp/host-dotfiles/private_Documents/development/container-dotfiles/dotfiles/private_dot_config/opencode \
    /tmp/host-dotfiles/private_dot_config/opencode \
    /home/vscode/.host-dotfiles/.config/opencode \
    /tmp/host-dotfiles/.config/opencode; do
    if [[ -d "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done

  return 1
}

backup_opencode_unmanaged_path() {
  local dst backup_root backup_run_dir backup_path backup_parent
  dst="$1"

  if [[ ! -e "$dst" && ! -L "$dst" ]]; then
    return 0
  fi

  backup_root="${OPENCODE_MANAGED_BACKUP_ROOT:-/home/vscode/persistent-data/opencode/unmanaged-managed-path-backups}"
  backup_run_dir="$backup_root/$(date -u +%Y%m%dT%H%M%SZ)-$$"
  backup_path="$backup_run_dir/${dst#/}"
  backup_parent="${backup_path%/*}"

  mkdir -p "$backup_parent"
  mv "$dst" "$backup_path"
  echo "WARN: Moved conflicting OpenCode managed path aside: $dst" >&2
  echo "WARN: Backup location: $backup_path" >&2
}

opencode_managed_asset_names() {
  printf '%s\n' \
    AGENTS.md \
    agents \
    attestation \
    commands \
    compat \
    opencode-notifier.json \
    opencode-profile.sh \
    opencode-quota \
    opencode.jsonc \
    plugins \
    profiles \
    prompts \
    skills \
    tui.json
}

opencode_managed_path_is_allowed() {
  local relpath
  relpath="$1"

  case "$relpath" in
    AGENTS.md | \
      agents | agents/* | \
      attestation | attestation/shared | attestation/approvals.mjs | \
      attestation/shared/commands.mjs | attestation/shared/process.mjs | \
      attestation/shared/records.mjs | attestation/shared/storage.mjs | \
      commands | commands/* | \
      compat | compat/auth-choice | compat/auth-choice/auth | compat/dcp-output | \
      compat/USAGE.md | \
      compat/auth-choice/package.json | compat/auth-choice/package-lock.json | \
      compat/auth-choice/server.js | compat/auth-choice/compat.mjs | \
      compat/auth-choice/auth/server.js | \
      compat/dcp-output/package.json | compat/dcp-output/server.js | compat/dcp-output/filter.mjs | \
      compat/agent-identity | compat/agent-identity/package.json | compat/agent-identity/server.js | \
      compat/agent-attestation | compat/agent-attestation/package.json | \
      compat/agent-attestation/server.js | compat/agent-attestation/collector.mjs | compat/agent-attestation/capture.mjs | \
      compat/agent-attestation/sources.mjs | \
      compat/websearch-cited | compat/websearch-cited/package.json | compat/websearch-cited/server.js | \
      compat/websearch-cited/options.mjs | compat/websearch-cited/credentials.mjs | \
      compat/websearch-cited/transport.mjs | compat/websearch-cited/example-options.json | \
      compat/permission-capture | compat/permission-capture/package.json | compat/permission-capture/server.js | \
      compat/permission-capture/capture.mjs | compat/permission-capture/records.mjs | compat/permission-capture/storage.mjs | \
      opencode-notifier.json | \
      opencode-profile.sh | \
      opencode-quota | opencode-quota/* | \
      opencode.jsonc | \
      plugins | plugins/* | \
      profiles | profiles/* | \
      prompts | prompts/* | \
      skills | skills/* | \
      tui.json)
      return 0
      ;;
  esac

  return 1
}

opencode_managed_path_is_runtime_generated() {
  local relpath profile_relpath profile_child
  relpath="$1"

  case "/$relpath/" in
    */node_modules/*)
      return 0
      ;;
  esac

  case "$relpath" in
    .gitignore | package.json | package-lock.json | bun.lock)
      return 0
      ;;
    profiles/*)
      profile_relpath="${relpath#profiles/}"
      profile_child="${profile_relpath#*/}"
      if [[ "$profile_child" != "$profile_relpath" ]]; then
        case "$profile_child" in
          .gitignore | package.json | package-lock.json | bun.lock)
            return 0
            ;;
        esac
      fi
      ;;
  esac

  return 1
}

validate_opencode_managed_manifest() {
  local manifest error_prefix entry_type relpath extra
  manifest="$1"
  error_prefix="${2:-ERROR}"

  [[ -f "$manifest" ]] || return 0

  while IFS=$'\t' read -r entry_type relpath extra || \
    [[ -n "${entry_type:-}${relpath:-}${extra:-}" ]]; do
    if [[ "$entry_type" != "d" && "$entry_type" != "f" ]]; then
      echo "$error_prefix: Invalid OpenCode managed manifest entry type: $entry_type" >&2
      return 1
    fi
    if [[ -z "$relpath" || -n "${extra:-}" ]]; then
      echo "$error_prefix: Invalid OpenCode managed manifest path entry." >&2
      return 1
    fi
    case "$relpath" in
      /* | . | .. | ../* | */../* | */..)
        echo "$error_prefix: Unsafe OpenCode managed manifest path: $relpath" >&2
        return 1
        ;;
    esac
    if ! opencode_managed_path_is_allowed "$relpath"; then
      echo "$error_prefix: OpenCode managed manifest path is outside the allowlist: $relpath" >&2
      return 1
    fi
  done <"$manifest"
}

build_opencode_managed_manifest() {
  local source_dir manifest source_entries managed_name source_path entry relpath
  source_dir="$1"
  manifest="$2"
  source_entries="$3"

  : >"$manifest"

  while IFS= read -r managed_name; do
    source_path="$source_dir/$managed_name"

    if [[ -L "$source_path" ]]; then
      echo "ERROR: OpenCode managed source symlinks are not supported: $source_path" >&2
      return 1
    fi
    if [[ -f "$source_path" ]]; then
      printf 'f\t%s\n' "$managed_name" >>"$manifest"
      continue
    fi
    if [[ ! -d "$source_path" ]]; then
      if [[ -e "$source_path" ]]; then
        echo "ERROR: Unsupported OpenCode managed source entry: $source_path" >&2
        return 1
      fi
      continue
    fi

    if ! find "$source_path" -mindepth 1 \
      \( -name node_modules -prune \) -o -print | \
      LC_ALL=C sort >"$source_entries"; then
      echo "ERROR: Could not inventory OpenCode managed source: $source_path" >&2
      return 1
    fi

    printf 'd\t%s\n' "$managed_name" >>"$manifest"
    while IFS= read -r entry; do
      [[ -n "$entry" ]] || continue
      relpath="${entry#"$source_dir"/}"
      if opencode_managed_path_is_runtime_generated "$relpath"; then
        continue
      elif [[ "$managed_name" == attestation ]] && ! opencode_managed_path_is_allowed "$relpath"; then
        continue
      elif [[ -L "$entry" ]]; then
        echo "ERROR: OpenCode managed source symlinks are not supported: $entry" >&2
        return 1
      elif [[ -d "$entry" ]]; then
        printf 'd\t%s\n' "$relpath" >>"$manifest"
      elif [[ -f "$entry" ]]; then
        printf 'f\t%s\n' "$relpath" >>"$manifest"
      else
        echo "ERROR: Unsupported OpenCode managed source entry: $entry" >&2
        return 1
      fi
    done <"$source_entries"
  done < <(opencode_managed_asset_names)
}

remove_opencode_managed_asset_links() {
  local opencode_config_dir managed_name dst
  opencode_config_dir="$1"

  while IFS= read -r managed_name; do
    [[ "$managed_name" == attestation ]] && continue
    dst="$opencode_config_dir/$managed_name"
    if [[ -L "$dst" ]]; then
      rm -f "$dst"
    fi
  done < <(opencode_managed_asset_names)
}

remove_stale_opencode_managed_assets() {
  local old_manifest new_manifest opencode_config_dir stale_dirs
  local entry_type relpath dst
  old_manifest="$1"
  new_manifest="$2"
  opencode_config_dir="$3"
  stale_dirs="$4"

  : >"$stale_dirs"
  while IFS=$'\t' read -r entry_type relpath || \
    [[ -n "${entry_type:-}${relpath:-}" ]]; do
    dst="$opencode_config_dir/$relpath"
    if opencode_managed_path_is_runtime_generated "$relpath"; then
      continue
    elif [[ "$entry_type" == "d" ]]; then
      printf '%s\n' "$relpath" >>"$stale_dirs"
    elif [[ -L "$dst" || -f "$dst" ]]; then
      rm -f "$dst"
    elif [[ -e "$dst" ]]; then
      echo "WARN: Preserving stale OpenCode managed path with a changed type: $dst" >&2
    fi
  done < <(LC_ALL=C comm -23 "$old_manifest" "$new_manifest")

  while IFS= read -r relpath; do
    [[ -n "$relpath" ]] || continue
    dst="$opencode_config_dir/$relpath"
    if [[ -d "$dst" && ! -L "$dst" ]]; then
      rmdir "$dst" 2>/dev/null || true
    fi
  done < <(LC_ALL=C sort -ru "$stale_dirs")
}

copy_opencode_managed_assets() {
  local source_dir opencode_config_dir manifest
  local entry_type relpath src dst dst_parent tmp_file
  source_dir="$1"
  opencode_config_dir="$2"
  manifest="$3"

  while IFS=$'\t' read -r entry_type relpath; do
    [[ "$entry_type" == "d" ]] || continue
    src="$source_dir/$relpath"
    dst="$opencode_config_dir/$relpath"

    if [[ ! -d "$src" || -L "$src" ]]; then
      echo "ERROR: OpenCode managed source directory changed during materialization: $src" >&2
      return 1
    fi
    if [[ -L "$dst" || ( -e "$dst" && ! -d "$dst" ) ]]; then
      backup_opencode_unmanaged_path "$dst"
    fi
    mkdir -p "$dst"
    chmod u+rwx "$dst"
  done <"$manifest"

  while IFS=$'\t' read -r entry_type relpath; do
    [[ "$entry_type" == "f" ]] || continue
    src="$source_dir/$relpath"
    dst="$opencode_config_dir/$relpath"
    dst_parent="${dst%/*}"

    if [[ ! -f "$src" || -L "$src" ]]; then
      echo "ERROR: OpenCode managed source file changed during materialization: $src" >&2
      return 1
    fi
    if [[ -f "$dst" && ! -L "$dst" ]] && cmp -s "$src" "$dst"; then
      chmod u+rw "$dst"
      if [[ -x "$src" ]]; then
        chmod u+x "$dst"
      else
        chmod u-x "$dst"
      fi
      continue
    fi
    if [[ -L "$dst" || ( -e "$dst" && ! -f "$dst" ) ]]; then
      backup_opencode_unmanaged_path "$dst"
    fi

    mkdir -p "$dst_parent"
    tmp_file="$(mktemp "$dst_parent/.opencode-managed.XXXXXX")"
    if ! cp "$src" "$tmp_file"; then
      rm -f "$tmp_file"
      return 1
    fi
    if ! chmod u+rw "$tmp_file"; then
      rm -f "$tmp_file"
      return 1
    fi
    if [[ -x "$src" ]]; then
      if ! chmod u+x "$tmp_file"; then
        rm -f "$tmp_file"
        return 1
      fi
    else
      if ! chmod u-x "$tmp_file"; then
        rm -f "$tmp_file"
        return 1
      fi
    fi
    if ! mv -f "$tmp_file" "$dst"; then
      rm -f "$tmp_file"
      return 1
    fi
  done <"$manifest"
}

materialize_opencode_managed_assets_from() (
  set -Eeuo pipefail

  local source_dir opencode_config_dir state_dir manifest_path
  local raw_manifest new_manifest previous_manifest stale_dirs source_entries relpath dst
  source_dir="$1"
  opencode_config_dir="$2"
  state_dir="$3"

  if [[ ! -d "$source_dir" ]]; then
    echo "WARN: OpenCode managed source not found; keeping existing OpenCode config." >&2
    return 0
  fi

  mkdir -p "$opencode_config_dir" "$state_dir"
  manifest_path="$state_dir/managed-assets.tsv"
  raw_manifest="$(mktemp "$state_dir/managed-assets.raw.XXXXXX")"
  new_manifest="$(mktemp "$state_dir/managed-assets.new.XXXXXX")"
  previous_manifest="$(mktemp "$state_dir/managed-assets.previous.XXXXXX")"
  stale_dirs="$(mktemp "$state_dir/managed-assets.stale-dirs.XXXXXX")"
  source_entries="$(mktemp "$state_dir/managed-assets.source-entries.XXXXXX")"
  trap 'rm -f "$raw_manifest" "$new_manifest" "$previous_manifest" "$stale_dirs" "$source_entries"' EXIT

  build_opencode_managed_manifest "$source_dir" "$raw_manifest" "$source_entries"
  LC_ALL=C sort -u "$raw_manifest" >"$new_manifest"
  validate_opencode_managed_manifest "$new_manifest"
  if validate_opencode_managed_manifest "$manifest_path" WARN; then
    if [[ -f "$manifest_path" ]]; then
      LC_ALL=C sort -u "$manifest_path" >"$previous_manifest"
    fi
  else
    echo "WARN: Ignoring invalid OpenCode managed manifest; stale cleanup is disabled for this run." >&2
  fi

  for relpath in attestation attestation/shared; do
    dst="$opencode_config_dir/$relpath"
    if [[ -L "$dst" || ( -e "$dst" && ! -d "$dst" ) ]]; then
      echo "ERROR: OpenCode attestation directory must be a real directory: $dst" >&2
      return 1
    fi
  done

  remove_opencode_managed_asset_links "$opencode_config_dir"
  remove_stale_opencode_managed_assets \
    "$previous_manifest" "$new_manifest" "$opencode_config_dir" "$stale_dirs"
  copy_opencode_managed_assets "$source_dir" "$opencode_config_dir" "$new_manifest"

  chmod 0600 "$new_manifest"
  mv -f "$new_manifest" "$manifest_path"
)

remove_legacy_opencode_config() {
  local legacy_config
  legacy_config="$1"

  if [[ ! -e "$legacy_config" && ! -L "$legacy_config" ]]; then
    return 0
  fi

  if [[ -L "$legacy_config" ]]; then
    rm -f "$legacy_config"
  else
    backup_opencode_unmanaged_path "$legacy_config"
  fi

  echo "WARN: Removed legacy $legacy_config; using opencode.jsonc." >&2
}

materialize_opencode_managed_assets() {
  local source_dir opencode_config_dir state_dir

  if ! source_dir="$(opencode_managed_source_dir)"; then
    echo "WARN: OpenCode managed source not found; keeping existing OpenCode config." >&2
    return 0
  fi

  opencode_config_dir="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
  state_dir="${OPENCODE_MANAGED_STATE_DIR:-/home/vscode/persistent-data/opencode/lifecycle}"
  materialize_opencode_managed_assets_from "$source_dir" "$opencode_config_dir" "$state_dir"

  if [[ -e "$opencode_config_dir/opencode.json" && -e "$opencode_config_dir/opencode.jsonc" ]]; then
    remove_legacy_opencode_config "$opencode_config_dir/opencode.json"
  fi
}

claude_managed_source_dir() {
  if [[ -d /tmp/host-claude ]]; then
    printf '%s\n' /tmp/host-claude
    return 0
  fi

  if [[ -d /home/vscode/.host-dotfiles/dot_claude ]]; then
    printf '%s\n' /home/vscode/.host-dotfiles/dot_claude
    return 0
  fi

  return 1
}

link_claude_managed_path() {
  local src dst backup_root backup_run_dir backup_path backup_parent
  src="$1"
  dst="$2"

  if [[ ! -e "$src" && ! -L "$src" ]]; then
    if [[ -L "$dst" ]]; then
      rm -f "$dst"
    fi
    return 0
  fi

  if [[ -L "$dst" ]]; then
    ln -sfn "$src" "$dst"
    return 0
  fi

  if [[ -e "$dst" ]]; then
    backup_root="${CLAUDE_MANAGED_BACKUP_ROOT:-/home/vscode/persistent-data/claude/unmanaged-managed-path-backups}"
    backup_run_dir="$backup_root/$(date -u +%Y%m%dT%H%M%SZ)-$$"
    backup_path="$backup_run_dir/${dst#/}"
    backup_parent="${backup_path%/*}"

    mkdir -p "$backup_parent"
    mv "$dst" "$backup_path"
    echo "WARN: Moved existing non-symlink Claude managed path aside: $dst" >&2
    echo "WARN: Backup location: $backup_path" >&2
  fi

  ln -s "$src" "$dst"
}

# Install a chezmoi executable_ source file as a real 0755 target. The source is
# a read-only 0644 bind mount, so it must be COPIED (not symlinked) to end up
# executable; a symlinked target would fail when invoked as a plain path via
# `sh -c` with "Permission denied". Any prior symlink at the target is removed
# first so cp does not write through it back onto the read-only source. A
# missing source drops a stale target symlink.
install_claude_managed_executable() {
  local src dst
  src="$1"
  dst="$2"

  if [[ ! -e "$src" ]]; then
    [[ -L "$dst" ]] && rm -f "$dst"
    return 0
  fi

  [[ -L "$dst" ]] && rm -f "$dst"
  cp -f "$src" "$dst"
  chmod 0755 "$dst"
}

# Decode a chezmoi source entry name into its applied target name. The container
# consumes the RAW chezmoi source tree over a read-only bind mount, so entries
# still carry chezmoi attribute prefixes that `chezmoi apply` would otherwise
# strip on the host. Echoes "<exec>\t<rendered>", where <exec> is 1 when the
# entry carries the executable_ attribute (needs +x), else 0. Handles stacked
# attributes (e.g. private_executable_) and converts a leading dot_ to ".".
chezmoi_decode_name() {
  local name is_exec
  name="$1"
  is_exec=0

  while true; do
    case "$name" in
      encrypted_*) name="${name#encrypted_}" ;;
      private_*) name="${name#private_}" ;;
      readonly_*) name="${name#readonly_}" ;;
      empty_*) name="${name#empty_}" ;;
      symlink_*) name="${name#symlink_}" ;;
      executable_*)
        name="${name#executable_}"
        is_exec=1
        ;;
      *) break ;;
    esac
  done

  case "$name" in
    dot_*) name=".${name#dot_}" ;;
  esac

  printf '%s\t%s\n' "$is_exec" "$name"
}

# Materialize a chezmoi-managed asset directory into ~/.claude using rendered
# target names. executable_ entries must become real 0755 files: the source
# mount is read-only and 0644, so a bare symlink would resolve non-executable
# and a hook invoked as a plain path via `sh -c` would fail with "Permission
# denied". Non-executable regular files are symlinked by rendered name (kept
# live-editable from the host). Subdirectories are symlinked wholesale by
# rendered name to preserve namespaced nesting (e.g. commands/<ns>/...); a
# future executable_ file nested inside such a subdir would NOT gain +x.
materialize_claude_managed_dir() {
  local source_dir target_dir entry base decoded is_exec rendered
  source_dir="$1"
  target_dir="$2"

  if [[ ! -d "$source_dir" ]] || \
    [[ -z "$(find "$source_dir" -mindepth 1 -print -quit)" ]]; then
    # Nothing to materialize; drop a stale wholesale symlink if one remains.
    [[ -L "$target_dir" ]] && rm -f "$target_dir"
    return 0
  fi

  # Replace a pre-fix wholesale directory symlink with a real directory.
  [[ -L "$target_dir" ]] && rm -f "$target_dir"
  mkdir -p "$target_dir"

  for entry in "$source_dir"/*; do
    [[ -e "$entry" ]] || continue
    base="${entry##*/}"
    decoded="$(chezmoi_decode_name "$base")"
    is_exec="${decoded%%$'\t'*}"
    rendered="${decoded#*$'\t'}"

    # executable_ regular files must be real 0755 copies (read-only 0644
    # source mount); everything else is symlinked by rendered name.
    if [[ -f "$entry" ]] && [[ "$is_exec" == 1 ]]; then
      install_claude_managed_executable "$entry" "$target_dir/$rendered"
    else
      link_claude_managed_path "$entry" "$target_dir/$rendered"
    fi
  done
}

install_claude_managed_asset_links() {
  local source_dir claude_config_dir managed_name

  if ! source_dir="$(claude_managed_source_dir)"; then
    echo "WARN: Claude managed source not found; keeping existing Claude config." >&2
    return 0
  fi

  claude_config_dir="$HOME/.claude"
  mkdir -p "$claude_config_dir"

  materialize_claude_settings "$source_dir/settings-base.json" "$claude_config_dir/settings.json" || return 1
  sync_container_claude_plannotator || true
  link_claude_managed_path "$source_dir/AGENTS.md" "$claude_config_dir/AGENTS.md"
  link_claude_managed_path "$source_dir/AGENTS.md" "$claude_config_dir/CLAUDE.md"
  # AGENTS.md imports @~/.claude/no-ai-isms.md; the link must exist.
  link_claude_managed_path "$source_dir/no-ai-isms.md" "$claude_config_dir/no-ai-isms.md"
  install_claude_managed_executable "$source_dir/executable_statusline.sh" "$claude_config_dir/statusline.sh"

  for managed_name in agents hooks commands skills; do
    materialize_claude_managed_dir \
      "$source_dir/$managed_name" "$claude_config_dir/$managed_name"
  done

  if [[ -d "$claude_config_dir/commands" && ! -L "$claude_config_dir/commands" ]]; then
    rm -f "$claude_config_dir/commands/todo.md"
  fi
  rm -f "$claude_config_dir/commit-docs.sh"
}

materialize_claude_settings() {
  local base_file="$1" target_file="$2" version_file="$HOME/.config/dotfiles/versions/plannotator"
  python3 - "$base_file" "$target_file" "$version_file" <<'PY'
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

base_file, target_file, version_file = map(Path, sys.argv[1:])
base = json.loads(base_file.read_text(encoding="utf-8"))
existing = json.loads(target_file.read_text(encoding="utf-8")) if target_file.exists() else {}
if not isinstance(base, dict) or not isinstance(existing, dict):
    raise SystemExit("ERROR: Claude settings must be JSON objects")
marketplace = base["extraKnownMarketplaces"]["plannotator"]
marketplace["autoUpdate"] = False
cli_path = Path.home() / ".local/bin/plannotator"
if version_file.is_file() and os.access(cli_path, os.X_OK):
    version = version_file.read_text(encoding="utf-8").strip()
    cli = subprocess.run([str(cli_path), "--version"], capture_output=True, text=True)
    match = re.search(r"(?<![0-9])([0-9]+\.[0-9]+\.[0-9]+)(?![0-9])", cli.stdout)
    if cli.returncode == 0 and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) and match and match.group(1) == version:
        marketplace["source"]["ref"] = "v" + version
    else:
        print("WARN: container CLI and Plannotator version file disagree; retaining base Claude tag.", file=sys.stderr)
else:
    print("WARN: container Plannotator pin or CLI is missing; retaining base Claude tag.", file=sys.stderr)
models = existing.get("modelSettings", {})
if not isinstance(models, dict):
    raise SystemExit("ERROR: Claude modelSettings must be an object")
models.update(base.get("modelSettings", {}))
hooks = base.get("hooks", {})
for event, groups in existing.get("hooks", {}).items():
    if not isinstance(groups, list):
        raise SystemExit("ERROR: Claude hooks must be arrays")
    current = hooks.setdefault(event, [])
    for group in groups:
        if group not in current:
            current.append(group)
existing.update(base)
existing["modelSettings"] = models
existing["hooks"] = hooks
target_file.parent.mkdir(parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target_file.parent, prefix=".settings-", delete=False) as staged:
    staged_path = Path(staged.name)
    try:
        json.dump(existing, staged, indent=2)
        staged.write("\n")
    except BaseException:
        staged_path.unlink(missing_ok=True)
        raise
try:
    os.replace(staged_path, target_file)
except BaseException:
    staged_path.unlink(missing_ok=True)
    raise
PY
}

sync_container_claude_plannotator() {
  local version cli_version
  if [[ ! -f "$HOME/.config/dotfiles/versions/plannotator" || ! -x "$HOME/.local/bin/plannotator" ]]; then
    echo "WARN: Container Plannotator pin or CLI is missing; Claude plugin not verified." >&2
    return 1
  fi
  version=$(<"$HOME/.config/dotfiles/versions/plannotator") || return 1
  cli_version=$("$HOME/.local/bin/plannotator" --version | command grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | command head -1) || return 1
  if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ || "$cli_version" != "$version" ]]; then
    echo "WARN: Container Plannotator pin and CLI disagree; Claude plugin not verified." >&2
    return 1
  fi
  if ! command -v claude >/dev/null 2>&1; then
    echo "WARN: Claude Code unavailable; Plannotator plugin not verified." >&2
    return 0
  fi
  if claude plugin marketplace list --json | python3 -c '
import json, sys
records = json.load(sys.stdin)
matches = [item for item in records if item.get("name") == "plannotator"]
sys.exit(0 if len(matches) == 0 else 1)
'; then
    if ! claude plugin marketplace add "backnotprop/plannotator#v${version}" --scope user; then
      echo "WARN: Claude Plannotator marketplace registration failed." >&2
      return 1
    fi
  fi
  if ! claude plugin marketplace list --json | python3 -c '
import json, sys
records = json.load(sys.stdin)
matches = [item for item in records if item.get("name") == "plannotator"]
sys.exit(0 if len(matches) == 1 and matches[0].get("ref") == "v" + sys.argv[1] else 1)
' "$version"; then
    echo "WARN: Claude Plannotator marketplace targets a different tag; register backnotprop/plannotator#v${version} before installing." >&2
    return 1
  fi
  if claude plugin list --json | python3 -c '
import json, sys
records = json.load(sys.stdin)
matches = [item for item in records if item.get("id") == "plannotator@plannotator"]
sys.exit(0 if len(matches) == 0 else 1)
'; then
    if ! claude plugin install plannotator@plannotator --scope user; then
      echo "WARN: Claude Plannotator plugin installation failed." >&2
      return 1
    fi
  elif claude plugin list --json | python3 -c '
import json, sys
records = json.load(sys.stdin)
matches = [item for item in records if item.get("id") == "plannotator@plannotator"]
sys.exit(0 if len(matches) == 1 and matches[0].get("version") != sys.argv[1] else 1)
' "$version"; then
    if ! claude plugin marketplace update plannotator; then
      echo "WARN: Claude Plannotator marketplace refresh failed." >&2
      return 1
    fi
    if ! claude plugin update plannotator@plannotator --scope user; then
      echo "WARN: Claude Plannotator plugin update failed." >&2
      return 1
    fi
  fi
  if ! claude plugin list --json | python3 -c '
import json, sys
records = json.load(sys.stdin)
matches = [item for item in records if item.get("id") == "plannotator@plannotator"]
sys.exit(0 if len(matches) == 1 and matches[0].get("version") == sys.argv[1] and matches[0].get("enabled") is True else 1)
' "$version"; then
    echo "WARN: Claude Plannotator plugin is missing or differs from v${version}." >&2
    return 1
  fi
}

# Register the user-scope Claude MCP servers declared by the host dotfiles.
# The container never runs chezmoi, so it replays the SAME repo-only inputs the
# host apply hook uses, over the read-only /tmp/host-dotfiles bind mount. The
# applier honours the config's platforms/skipDevcontainer keys and DEVCONTAINER=1
# is already set in containerEnv, so container-excluded entries drop out here.
#
# Callers must run ensure_claude_persistence_links first: `claude mcp add` writes
# to ~/.claude.json, which has to be the persistent-volume symlink for the
# registration to survive a rebuild.
#
# Never fails the lifecycle hook. Claude Code is optional plumbing, and a stale
# or absent host mount must not block the rest of postCreate/postStart.
register_claude_mcp_servers() {
  local host_dotfiles applier config
  host_dotfiles="${CLAUDE_MCP_HOST_DOTFILES:-/tmp/host-dotfiles}"
  applier="$host_dotfiles/assets/claude-mcp-apply.py"
  config="$host_dotfiles/configs/claude-mcp.json"

  if ! command -v claude >/dev/null 2>&1; then
    echo "WARN: claude command not found; skipping Claude MCP registration." >&2
    return 0
  fi

  if ! command -v python3 >/dev/null 2>&1; then
    echo "WARN: python3 not found; skipping Claude MCP registration." >&2
    return 0
  fi

  if [[ ! -f "$applier" ]]; then
    echo "WARN: Claude MCP applier not found at $applier; skipping registration." >&2
    return 0
  fi

  if [[ ! -f "$config" ]]; then
    echo "WARN: Claude MCP config not found at $config; skipping registration." >&2
    return 0
  fi

  if ! python3 "$applier" "$config"; then
    echo "WARN: Claude MCP registration failed; continuing." >&2
  fi

  return 0
}

find_vscode_cli() {
  local candidate root nullglob_state

  nullglob_state="$(shopt -p nullglob || true)"
  shopt -s nullglob

  for root in \
    "${VSCODE_AGENT_FOLDER:-}" \
    "$HOME/.vscode-server" \
    "$HOME/.vscode-server-insiders"; do
    [[ -n "$root" ]] || continue

    for candidate in \
      "$root"/cli/servers/Stable-*/server/bin/code-server \
      "$root"/cli/servers/Insiders-*/server/bin/code-insiders-server \
      "$root"/bin/*/bin/code-server \
      "$root"/bin/*/bin/code-insiders-server; do
      if [[ -x "$candidate" ]]; then
        eval "$nullglob_state"
        printf '%s\n' "$candidate"
        return 0
      fi
    done
  done
  eval "$nullglob_state"

  return 1
}

install_better_beads_kanban_vscode_extension() {
  # fork_version is the Renovate-tracked pin; tag and asset derive from it.
  # expected_sha is maintained by assets/sync-beads-kanban-pin.sh in dotfiles.
  local repo tag asset expected_sha fork_extension_id fork_version
  local legacy_fork_extension_id upstream_extension_id
  local code_cmd cache_base cache_root vsix_path marker_path download_url
  local current_sha tmp_file list_output install_output

  repo="balajidutt/better-beads-kanban"
  fork_version="2.3.0"
  tag="v${fork_version}"
  asset="better-beads-kanban-${fork_version}.vsix"
  expected_sha="6b689a438cff3727ffcc23d1dd00ba885093936c25ef3a4cea0eed09fe8498e4"
  fork_extension_id="balaji-dutt.better-beads-kanban"
  legacy_fork_extension_id="balaji-dutt.beads-kanban-bd-fixes"
  upstream_extension_id="davidcforbes.beads-kanban"

  if ! code_cmd="$(find_vscode_cli)"; then
    echo "INFO: VS Code Server CLI not found; skipping Better Beads Kanban VSIX install."
    return 0
  fi
  if ! list_output="$("$code_cmd" --list-extensions --show-versions 2>&1)"; then
    echo "INFO: VS Code Server CLI is not ready; skipping Better Beads Kanban VSIX install."
    return 0
  fi
  echo "Using VS Code CLI for Better Beads Kanban install: $code_cmd"

  if ! command -v curl >/dev/null 2>&1; then
    echo "INFO: curl command not found; skipping Better Beads Kanban VSIX install."
    return 0
  fi

  if ! command -v sha256sum >/dev/null 2>&1; then
    echo "WARN: sha256sum command not found; skipping Better Beads Kanban VSIX install." >&2
    return 0
  fi

  if [[ -d /home/vscode/persistent-data ]]; then
    cache_base="/home/vscode/persistent-data"
  else
    cache_base="${XDG_CACHE_HOME:-$HOME/.cache}"
  fi

  cache_root="$cache_base/dotfiles/better-beads-kanban-vsix"
  vsix_path="$cache_root/$asset"
  marker_path="$cache_root/$tag.installed"
  download_url="https://github.com/${repo}/releases/download/${tag}/${asset}"
  mkdir -p "$cache_root"

  if [[ -f "$marker_path" ]] && [[ "$(<"$marker_path")" == "$expected_sha" ]]; then
    if grep -Fxq "${fork_extension_id}@${fork_version}" <<<"$list_output"; then
      "$code_cmd" --uninstall-extension "$upstream_extension_id" >/dev/null 2>&1 || true
      "$code_cmd" --uninstall-extension "$legacy_fork_extension_id" >/dev/null 2>&1 || true
      echo "Better Beads Kanban VSIX already installed: ${fork_extension_id}@${fork_version}"
      return 0
    fi
  fi

  if [[ -f "$vsix_path" ]]; then
    current_sha="$(sha256sum "$vsix_path" | awk '{print $1}')"
  else
    current_sha=""
  fi

  if [[ "$current_sha" != "$expected_sha" ]]; then
    tmp_file="$(mktemp "$cache_root/${asset}.XXXXXX")"
    if ! curl -fL --retry 3 --retry-delay 2 -o "$tmp_file" "$download_url"; then
      rm -f "$tmp_file"
      echo "WARN: Failed downloading Better Beads Kanban VSIX: $download_url" >&2
      return 1
    fi

    current_sha="$(sha256sum "$tmp_file" | awk '{print $1}')"
    if [[ "$current_sha" != "$expected_sha" ]]; then
      rm -f "$tmp_file"
      echo "ERROR: Better Beads Kanban VSIX checksum mismatch." >&2
      echo "ERROR: expected $expected_sha" >&2
      echo "ERROR: actual   $current_sha" >&2
      return 1
    fi

    mv -f "$tmp_file" "$vsix_path"
  fi

  "$code_cmd" --uninstall-extension "$upstream_extension_id" >/dev/null 2>&1 || true
  "$code_cmd" --uninstall-extension "$legacy_fork_extension_id" >/dev/null 2>&1 || true
  echo "Installing Better Beads Kanban VSIX: ${fork_extension_id}@${fork_version}"
  if ! install_output="$("$code_cmd" --install-extension "$vsix_path" --force 2>&1)"; then
    printf '%s\n' "$install_output" >&2
    echo "ERROR: Failed installing Better Beads Kanban with: $code_cmd" >&2
    return 1
  fi

  if [[ -n "$install_output" ]]; then
    printf '%s\n' "$install_output"
  fi

  if ! list_output="$("$code_cmd" --list-extensions --show-versions 2>&1)"; then
    printf '%s\n' "$list_output" >&2
    echo "ERROR: Failed listing VS Code extensions with: $code_cmd" >&2
    return 1
  fi

  if ! grep -Fxq "${fork_extension_id}@${fork_version}" <<<"$list_output"; then
    echo "ERROR: Better Beads Kanban extension was not listed after install." >&2
    echo "ERROR: VS Code CLI used: $code_cmd" >&2
    if grep -i 'beads-kanban' <<<"$list_output" >&2; then
      :
    else
      echo "INFO: No Beads Kanban extensions were listed by VS Code CLI." >&2
    fi
    return 1
  fi

  printf '%s\n' "$expected_sha" > "$marker_path"
  echo "Installed Better Beads Kanban VSIX from $tag"
}

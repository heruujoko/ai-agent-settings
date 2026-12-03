#!/usr/bin/env bash
set -euo pipefail

DEFAULT_REPO="https://github.com/heruujoko/ai-agent-settings.git"
DEFAULT_REF="main"
ALL_HARNESSES="agy claude codex omp"

TMP_DIR=""

usage() {
  cat <<'EOF'
Usage: install.sh [OPTIONS]

Bootstrap installer for agent-stack (agy, claude, codex, omp).

Examples:
  curl -fsSL https://raw.githubusercontent.com/heruujoko/ai-agent-settings/main/install.sh | bash
  curl -fsSL https://raw.githubusercontent.com/heruujoko/ai-agent-settings/main/install.sh | bash -s -- --harness agy,claude --yes --with-config

Options:
  --harness <list|all>   Comma-separated subset of agy,claude,codex,omp or 'all'
  -y, --yes              Non-interactive mode (accept detected harnesses or --harness)
  --with-config          Initialize starter delegation.json & config.json when missing
  --no-config            Do not initialize starter config files
  --ref <branch-or-tag>  Git branch or tag to install (default: main)
  --repo <url-or-path>   Git repository URL or local path (default: upstream GitHub repo)
  --home <dir>           Target home directory (default: $HOME)
  --skip-plugin-cli      Skip invoking external `claude plugin` CLI commands
  -h, --help             Show this help message and exit
EOF
}

cleanup() {
  if [ -n "${TMP_DIR:-}" ] && [ -d "$TMP_DIR" ]; then
    rm -rf "$TMP_DIR"
  fi
}

die() {
  echo "error: $*" >&2
  exit 1
}

harness_dir() {
  case "$1" in
    agy)    echo ".gemini" ;;
    claude) echo ".claude" ;;
    codex)  echo ".codex" ;;
    omp)    echo ".omp" ;;
    *)      return 1 ;;
  esac
}

is_valid_harness() {
  case "$1" in
    agy|claude|codex|omp) return 0 ;;
    *) return 1 ;;
  esac
}

check_prerequisites() {
  local missing=0
  if ! command -v git >/dev/null 2>&1; then
    echo "error: required command 'git' not found." >&2
    echo "  hint: macOS: xcode-select --install | Debian/Ubuntu: sudo apt install git" >&2
    missing=1
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    echo "error: required command 'python3' not found." >&2
    echo "  hint: macOS: brew install python3 | Debian/Ubuntu: sudo apt install python3" >&2
    missing=1
  fi
  if ! command -v go >/dev/null 2>&1; then
    echo "error: required command 'go' not found (required to compile agent-stack-delegate)." >&2
    echo "  hint: macOS: brew install go | Linux: https://go.dev/dl/" >&2
    missing=1
  fi
  if [ "$missing" -ne 0 ]; then
    exit 1
  fi
}

# Parse comma-separated harness names or numbers (1=agy 2=claude 3=codex 4=omp 5=all)
# Outputs space-separated deduplicated harness list on stdout.
parse_harness_list() {
  local raw="$1"
  local allow_numbers="${2:-0}"
  local normalized
  normalized="$(printf '%s' "$raw" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"

  if [ -z "$normalized" ]; then
    die "empty harness specification"
  fi

  local result=""
  local token=""
  local mapped=""
  local old_ifs="$IFS"
  IFS=','
  for token in $normalized; do
    IFS="$old_ifs"
    if [ -z "$token" ]; then
      continue
    fi
    mapped=""
    case "$token" in
      all)
        echo "$ALL_HARNESSES"
        return 0
        ;;
      agy|claude|codex|omp)
        mapped="$token"
        ;;
      1)
        if [ "$allow_numbers" = "1" ]; then mapped="agy"; fi
        ;;
      2)
        if [ "$allow_numbers" = "1" ]; then mapped="claude"; fi
        ;;
      3)
        if [ "$allow_numbers" = "1" ]; then mapped="codex"; fi
        ;;
      4)
        if [ "$allow_numbers" = "1" ]; then mapped="omp"; fi
        ;;
      5)
        if [ "$allow_numbers" = "1" ]; then
          echo "$ALL_HARNESSES"
          return 0
        fi
        ;;
    esac

    if [ -z "$mapped" ]; then
      die "invalid harness '$token' (expected a comma-separated list of agy,claude,codex,omp or 'all')"
    fi

    case " $result " in
      *" $mapped "*) ;;
      *)
        if [ -z "$result" ]; then
          result="$mapped"
        else
          result="$result $mapped"
        fi
        ;;
    esac
  done
  IFS="$old_ifs"

  if [ -z "$result" ]; then
    die "no valid harnesses specified"
  fi
  echo "$result"
}

detect_harnesses() {
  local detected=""
  local h
  for h in $ALL_HARNESSES; do
    if command -v "$h" >/dev/null 2>&1; then
      if [ -z "$detected" ]; then
        detected="$h"
      else
        detected="$detected $h"
      fi
    fi
  done
  echo "$detected"
}

read_prompt_line() {
  local input_mode="$1"
  local out_var="$2"
  local line=""
  if [ "$input_mode" = "stdin" ]; then
    if ! IFS= read -r line; then
      line=""
    fi
  elif [ "$input_mode" = "tty" ]; then
    if ! IFS= read -r line </dev/tty; then
      line=""
    fi
  fi
  eval "$out_var=\$line"
}

copy_if_missing() {
  local src="$1"
  local dst="$2"
  if [ -e "$dst" ] || [ -L "$dst" ]; then
    echo "  kept existing $dst"
    return 0
  fi
  cp "$src" "$dst"
  echo "  initialized $dst"
}

main() {
  local harness_arg=""
  local harness_flag_set=0
  local assume_yes=0
  local init_config=0
  local config_flag_set=0
  local ref="$DEFAULT_REF"
  local repo="$DEFAULT_REPO"
  local target_home="${HOME:-}"
  local skip_plugin_cli=0

  while [ "$#" -gt 0 ]; do
    case "$1" in
      --harness)
        [ "$#" -ge 2 ] || die "--harness requires a value"
        harness_arg="$2"
        harness_flag_set=1
        shift 2
        ;;
      --harness=*)
        harness_arg="${1#--harness=}"
        harness_flag_set=1
        shift
        ;;
      -y|--yes)
        assume_yes=1
        shift
        ;;
      --with-config)
        init_config=1
        config_flag_set=1
        shift
        ;;
      --no-config)
        init_config=0
        config_flag_set=1
        shift
        ;;
      --ref)
        [ "$#" -ge 2 ] || die "--ref requires a value"
        ref="$2"
        shift 2
        ;;
      --ref=*)
        ref="${1#--ref=}"
        shift
        ;;
      --repo)
        [ "$#" -ge 2 ] || die "--repo requires a value"
        repo="$2"
        shift 2
        ;;
      --repo=*)
        repo="${1#--repo=}"
        shift
        ;;
      --home)
        [ "$#" -ge 2 ] || die "--home requires a value"
        target_home="$2"
        shift 2
        ;;
      --home=*)
        target_home="${1#--home=}"
        shift
        ;;
      --skip-plugin-cli)
        skip_plugin_cli=1
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        die "unknown option: $1 (run with --help for usage)"
        ;;
    esac
  done

  if [ -z "$target_home" ]; then
    die "target home directory is empty; pass --home <dir> or set HOME"
  fi

  # Validate explicit --harness early before cloning or checking prerequisites
  local selected_harnesses=""
  if [ "$harness_flag_set" -eq 1 ]; then
    selected_harnesses="$(parse_harness_list "$harness_arg" 0)"
  fi

  check_prerequisites

  # Determine interactive input mode
  local input_mode="none"
  if [ "${INSTALL_SH_USE_STDIN:-0}" = "1" ] || [ -t 0 ]; then
    input_mode="stdin"
  elif ( : </dev/tty ) 2>/dev/null; then
    input_mode="tty"
  fi

  # Auto-detect installed harness CLIs when --harness was not explicitly provided
  local detected_harnesses=""
  if [ "$harness_flag_set" -eq 0 ]; then
    detected_harnesses="$(detect_harnesses)"
    if [ -n "$detected_harnesses" ]; then
      echo "Detected harness CLIs: $detected_harnesses"
    else
      echo "No harness CLIs detected on PATH (checked: $ALL_HARNESSES)."
    fi

    local default_selection="$detected_harnesses"
    if [ -z "$default_selection" ]; then
      default_selection="$ALL_HARNESSES"
    fi
    local default_display
    default_display="$(printf '%s' "$default_selection" | tr ' ' ',')"

    if [ "$assume_yes" -eq 0 ] && [ "$input_mode" != "none" ]; then
      echo ""
      echo "Select harnesses to install:"
      echo "  1) agy"
      echo "  2) claude"
      echo "  3) codex"
      echo "  4) omp"
      echo "  5) all"
      printf "Harnesses (comma-separated names or numbers) [%s]: " "$default_display"
      local harness_input=""
      read_prompt_line "$input_mode" harness_input
      if [ -z "$(printf '%s' "$harness_input" | tr -d '[:space:]')" ]; then
        selected_harnesses="$default_selection"
      else
        selected_harnesses="$(parse_harness_list "$harness_input" 1)"
      fi
    else
      selected_harnesses="$default_selection"
    fi
  fi

  # Prompt for starter config initialization when interactive and not --yes / --no-config
  if [ "$assume_yes" -eq 0 ] && [ "$input_mode" != "none" ]; then
    if [ "$config_flag_set" -eq 1 ] && [ "$init_config" -eq 0 ]; then
      : # --no-config explicitly disables config init without prompting
    elif [ "$config_flag_set" -eq 1 ] && [ "$init_config" -eq 1 ]; then
      printf "Initialize starter delegation.json & config.json when missing? [Y/n]: "
      local cfg_input=""
      read_prompt_line "$input_mode" cfg_input
      local cfg_lower
      cfg_lower="$(printf '%s' "$cfg_input" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
      case "$cfg_lower" in
        n|no) init_config=0 ;;
        *)    init_config=1 ;;
      esac
    else
      printf "Initialize starter delegation.json & config.json when missing? [y/N]: "
      local cfg_input=""
      read_prompt_line "$input_mode" cfg_input
      local cfg_lower
      cfg_lower="$(printf '%s' "$cfg_input" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')"
      case "$cfg_lower" in
        y|yes) init_config=1 ;;
        *)     init_config=0 ;;
      esac
    fi
  fi

  echo ""
  echo "Installing agent-stack"
  echo "  repo:      $repo"
  echo "  ref:       $ref"
  echo "  home:      $target_home"
  echo "  harnesses: $selected_harnesses"
  echo "  config:    $([ "$init_config" -eq 1 ] && echo "init if missing" || echo "skip")"

  # Clone into a temporary directory cleaned up on exit
  trap cleanup EXIT
  TMP_DIR="$(mktemp -d)"

  local clone_source="$repo"
  if [ -d "$repo" ]; then
    local abs_repo
    abs_repo="$(cd "$repo" && pwd)"
    clone_source="file://$abs_repo"
  fi

  echo ""
  echo "Cloning $repo (ref: $ref)..."
  git clone --depth 1 --branch "$ref" "$clone_source" "$TMP_DIR/repo"

  local repo_dir="$TMP_DIR/repo"
  local install_flags=()
  install_flags+=(--home "$target_home")
  if [ "$skip_plugin_cli" -eq 1 ]; then
    install_flags+=(--skip-plugin-cli)
  fi

  # Determine whether all 4 harnesses are selected
  local count=0
  local h
  for h in $selected_harnesses; do
    count=$((count + 1))
  done

  echo ""
  echo "Running ./tools/stack install..."
  if [ "$count" -eq 4 ]; then
    (cd "$repo_dir" && ./tools/stack install --harness all "${install_flags[@]}")
  else
    for h in $selected_harnesses; do
      (cd "$repo_dir" && ./tools/stack install --harness "$h" "${install_flags[@]}")
    done
  fi

  # Optionally initialize starter delegation.json and config.json (never overwrite)
  if [ "$init_config" -eq 1 ]; then
    echo ""
    echo "Initializing starter config files (preserving any existing files)..."
    for h in $selected_harnesses; do
      local hdir
      hdir="$(harness_dir "$h")"
      local cfg_dir="$target_home/$hdir/agent-stack"
      mkdir -p "$cfg_dir"
      copy_if_missing "$repo_dir/tools/delegate/delegation.example.json" "$cfg_dir/delegation.json"
      copy_if_missing "$repo_dir/hooks/adjudicator/config.example.json" "$cfg_dir/config.json"
    done
  fi

  # Verify status for each installed harness
  echo ""
  echo "Verifying installation status..."
  for h in $selected_harnesses; do
    local hdir
    hdir="$(harness_dir "$h")"
    (cd "$repo_dir" && ./tools/stack status --harness "$h" --home "$target_home")
    "$target_home/$hdir/agent-stack/bin/agent-stack-delegate" status --orchestrator "$h" --home "$target_home"
  done

  echo ""
  echo "Summary:"
  echo "  Installed harnesses: $selected_harnesses"
  echo "  Target home:         $target_home"
  if [ "$init_config" -eq 1 ]; then
    echo "  Starter configs:     initialized (existing files preserved)"
  fi
  echo ""
  echo "Next steps:"
  echo "  - Review ~/.<harness-dir>/agent-stack/delegation.json to customize roles/models."
  echo "  - Review ~/.<harness-dir>/agent-stack/config.json to tune adjudicator safe tools/commands."
  echo "  - Re-run with --harness <name> or ./tools/stack status to verify anytime."
}

main "$@"

#!/usr/bin/env bash
# Package committed history only. A release tag must point at the checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(git rev-parse --show-toplevel)
commit=$(git rev-parse HEAD)
if [[ $(git rev-parse --is-shallow-repository) != false ]]; then
  echo "Fetch the complete Git history before building a bundle." >&2
  exit 1
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git init --quiet --bare --initial-branch=main "$tmp/source"
refs=(HEAD refs/heads/main)
fetch=(HEAD:refs/heads/main)
if [[ $# -gt 0 ]]; then
  tag=$1
  if [[ $# != 1 || ! $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Expected a tag in the form vX.Y.Z." >&2
    exit 1
  fi
  ref="refs/tags/$tag"
  [[ $(git rev-parse --verify "$ref^{commit}") == "$commit" ]] || {
    echo "Release tag does not match the checkout." >&2
    exit 1
  }
  refs+=("$ref")
  fetch+=("$ref:$ref")
fi

# Give detached CI checkouts a cloneable main branch without changing local refs.
git -C "$tmp/source" fetch --quiet --no-tags "$root" "${fetch[@]}"
bundle="$tmp/orca-relay.bundle"
git -C "$tmp/source" bundle create "$bundle" "${refs[@]}"
git -C "$tmp/source" bundle verify "$bundle"
git clone --quiet "$bundle" "$tmp/clone"
(
  cd "$tmp/clone"
  [[ $(git symbolic-ref --short HEAD) == main && $(git rev-parse HEAD) == "$commit" ]]
  git fsck --strict --no-progress
  if [[ -n ${tag:-} ]]; then
    [[ $(git rev-parse "$ref^{commit}") == "$commit" ]]
    [[ "v$(python3 -B relay.py --version)" == "$tag" ]] || {
      echo "Set VERSION in relay.py to match the release tag." >&2
      exit 1
    }
  fi
  python3 -B -m unittest discover -s tests
)
mkdir -p dist
mv "$bundle" dist/orca-relay.bundle
cd dist
shasum -a 256 orca-relay.bundle > SHA256SUMS
shasum -a 256 -c SHA256SUMS

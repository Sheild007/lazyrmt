#!/bin/sh
# Builds dist/lazyrmt.noarch.rpm, dist/lazyrmt_all.deb and dist/SHA256SUMS from
# the files tracked by git. The names carry no version so that the "latest
# release" download links stay the same.
set -eu
cd "$(dirname "$0")/.."

NFPM_VERSION=2.49.0
case "$(uname -m)" in
  x86_64) arch=x86_64 sum=2afaa5ffb5e3493402e31e7c67a5a1fb42133e3f66fc315ca0051934125561c7 ;;
  aarch64) arch=arm64 sum=d4eee71839e92c68cbd3b101640bad32d2856fc551acae0635be9118e48c9d9c ;;
  *) echo "no packaging tool for $(uname -m)" >&2; exit 1 ;;
esac

nfpm=dist/tools/nfpm-$NFPM_VERSION/nfpm
if [ ! -x "$nfpm" ]; then
  mkdir -p "$(dirname "$nfpm")"
  archive=$(dirname "$nfpm")/nfpm.tar.gz
  curl -fsSL -o "$archive" \
    "https://github.com/goreleaser/nfpm/releases/download/v$NFPM_VERSION/nfpm_${NFPM_VERSION}_Linux_$arch.tar.gz"
  # Pinned above: the tool decides what ends up in packages installed as root.
  echo "$sum  $archive" | sha256sum --check --quiet
  tar -xzf "$archive" -C "$(dirname "$nfpm")" nfpm
fi

VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' lazyrmt/__init__.py)
export VERSION

# Only tracked files are packaged, so caches and local files never slip in.
rm -rf dist/stage
git ls-files -z lazyrmt | xargs -0 -I{} install -D -m 0644 {} dist/stage/{}

"$nfpm" package --config packaging/nfpm.yaml --packager rpm --target dist/lazyrmt.noarch.rpm
"$nfpm" package --config packaging/nfpm.yaml --packager deb --target dist/lazyrmt_all.deb
(cd dist && sha256sum lazyrmt.noarch.rpm lazyrmt_all.deb > SHA256SUMS)
echo "built version $VERSION in dist/"

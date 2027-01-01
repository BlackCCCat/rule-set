#!/usr/bin/env bash
set -euo pipefail

version=v1.19.36
cache_dir=${RULE_SOURCE_CACHE:-.rule-sources}
mkdir -p "$cache_dir"

verified() {
    [[ -s $1 ]] && [[ $(sha256sum "$1" | cut -d ' ' -f 1) == "$2" ]]
}

install_package() {
    local arch=$1 checksum=$2
    local package="mihomo-linux-amd64-$arch-$version.gz"
    local archive="$cache_dir/$package"
    local url="https://github.com/MetaCubeX/mihomo/releases/download/$version/$package"

    if ! verified "$archive" "$checksum"; then
        if ! curl -fsSL --retry 2 --max-time 90 "$url" -o "$archive.part"; then
            python3 scripts/rule_warnings.py "Could not download $url"
            return 1
        fi
        if ! verified "$archive.part" "$checksum"; then
            python3 scripts/rule_warnings.py "Checksum mismatch for $url"
            return 1
        fi
        mv "$archive.part" "$archive" || return 1
    fi
    gzip -dc "$archive" > ./mihomo || return 1
    chmod +x ./mihomo || return 1
    ./mihomo -v
}

trap 'rm -f "$cache_dir"/mihomo-linux-amd64-*-"$version".gz.part' EXIT
install_package v1 5777e4707c64d3b49767509e052783345353d676df04652c50ac4795526f2f0d ||
    install_package v3 f45ca4a506d2453049321472a72e25b02dd4ce7dfbb0b418c6573f6f4b8a129c ||
    exit 75

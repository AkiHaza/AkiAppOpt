#!/usr/bin/env bash
set -euo pipefail

project_dir="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
module_dir="$project_dir/module"
ndk_dir="${ANDROID_NDK_HOME:-${ANDROID_NDK_ROOT:-}}"
if [ -z "$ndk_dir" ]; then
  echo 'Set ANDROID_NDK_HOME to Android NDK r27c or newer.' >&2
  exit 1
fi
toolchain="$ndk_dir/toolchains/llvm/prebuilt/linux-x86_64/bin"
build() {
  mkdir -p "$module_dir/bin/$1"
  "$toolchain/$2" -std=gnu11 -O2 -Wall -Wextra \
    -ffunction-sections -fdata-sections -s -Wl,--gc-sections \
    -o "$module_dir/bin/$1/AppOpt" "$module_dir/AppOpt.c"
  chmod 0755 "$module_dir/bin/$1/AppOpt"
}
build arm64-v8a aarch64-linux-android21-clang
build armabi-v7a armv7a-linux-androideabi21-clang
build x86_64 x86_64-linux-android21-clang

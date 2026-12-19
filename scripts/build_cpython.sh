#!/bin/sh
# Build-time only. CPython and its extensions live inside the app, never in the host prefix.
set -eu
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
export LC_ALL=C MACOSX_DEPLOYMENT_TARGET=13.0
export CC=/usr/bin/clang CFLAGS="-Os -g0"
export SDKROOT="$(/usr/bin/xcrun --sdk macosx --show-sdk-path)"
tar -xf "$1" --strip-components 1
./configure --prefix=/opt/codex-context-panel --without-ensurepip --disable-test-modules --with-pkg-config=no
make -j6

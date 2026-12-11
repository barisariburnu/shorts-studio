#!/bin/sh
# Compile renderers and the streaming compositor for the deployment architecture.
set -eu
dest=${1:?"build.sh /output/directory"}
mkdir -p "$dest"
src=$(dirname "$0")
cxx=${CXX:-g++}
for name in macro vista nature overlay; do
    case "$name" in
        overlay) "$cxx" -O3 -std=c++17 "$src/$name.cpp" -o "$dest/$name"; continue ;;
        vista) set -- ;;
        *) set -- -Wl,-l:libembree4.so.4 ;;
    esac
    "$cxx" -O3 -ffast-math -fopenmp -std=c++17 "$src/$name.cpp" "$@" -o "$dest/$name"
done

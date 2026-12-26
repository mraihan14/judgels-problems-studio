#!/usr/bin/env bash
# OPSIONAL: memasang tcframe asli (header-only C++), sesuai https://tcframe.toki.id/docs/installation
# Studio TIDAK membutuhkan ini untuk berjalan; ini hanya untuk memakai spec.cpp hasil "Ekspor spec tcframe".
set -e
cd "$(dirname "$0")"
command -v git >/dev/null || { echo "git dibutuhkan"; exit 1; }
command -v g++ >/dev/null || { echo "g++ dibutuhkan"; exit 1; }
mkdir -p tools
[ -d tools/tcframe ] && git -C tools/tcframe pull || git clone https://github.com/ia-toki/tcframe tools/tcframe
H="$(pwd)/tools/tcframe"
[ -d "$H/include" ] || { echo "Folder include tidak ditemukan di $H"; exit 1; }
echo
echo "tcframe terpasang di: $H"
echo "Tambahkan ke ~/.bashrc:"
echo "  export TCFRAME_HOME=$H"
echo "  alias tcframe=\$TCFRAME_HOME/scripts/tcframe"

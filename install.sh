#!/usr/bin/env bash
# Memasang dependensi Python (venv) dan memeriksa compiler yang dibutuhkan untuk solusi.
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "python3 belum terpasang"; exit 1; }
python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
echo "Python deps OK."
for t in g++ gcc java javac; do
  if command -v $t >/dev/null; then echo "  [ada]    $t"; else echo "  [tidak]  $t   (hanya perlu bila solusimu memakainya)"; fi
done
echo; echo "Selesai. Jalankan:  ./run.sh"

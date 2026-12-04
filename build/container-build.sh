#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
source_commit=3a5019d57bcb02fa48c64d8ac4a1ec859fd80cf6
snapshot=20260621T000000Z
out=/out
test "$(uname -m)" = aarch64
test "$(dpkg --print-architecture)" = arm64
mkdir -p "$out"
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
cd "$temp"

rm -f /etc/apt/sources.list /etc/apt/sources.list.d/debian.sources
cat > /etc/apt/sources.list.d/rg52-snapshot.list <<APT
deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/$snapshot/ trixie main
deb [check-valid-until=no] https://snapshot.debian.org/archive/debian-security/$snapshot/ trixie-security main
APT
# Keep development packages and their base libraries on the same snapshot.
cat > /etc/apt/preferences.d/rg52-snapshot <<'APT_PREFERENCES'
Package: *
Pin: origin snapshot.debian.org
Pin-Priority: 1001
APT_PREFERENCES
apt_opts=(-o Acquire::https::CaInfo=/host-ca.crt -o Acquire::Retries=2 -o Acquire::https::Timeout=30)
apt-get "${apt_opts[@]}" update
apt-get "${apt_opts[@]}" install -y --allow-downgrades --no-install-recommends \
  gcc-12 g++-12 libc6-dev cmake make git pkg-config ca-certificates curl binutils python3 \
  libfreeimage-dev libfreetype-dev libsdl2-dev libsdl2-mixer-dev \
  libcurl4-openssl-dev libvlc-dev rapidjson-dev libasound2-dev libgles-dev

git init source
git -C source remote add origin https://github.com/christianhaitian/EmulationStation-fcamod.git
git -C source fetch --depth=1 origin "$source_commit"
git -C source checkout --detach FETCH_HEAD
test "$(git -C source rev-parse HEAD)" = "$source_commit"
git -C source submodule update --init --recursive --depth=1
cat <<'PATCH64' | base64 -d > "$out/steam-library-navigation.patch"
ZGlmZiAtLWdpdCBhL2VzLWFwcC9zcmMvdmlld3MvVmlld0NvbnRyb2xsZXIuY3BwIGIvZXMtYXBw
L3NyYy92aWV3cy9WaWV3Q29udHJvbGxlci5jcHAKLS0tIGEvZXMtYXBwL3NyYy92aWV3cy9WaWV3
Q29udHJvbGxlci5jcHAKKysrIGIvZXMtYXBwL3NyYy92aWV3cy9WaWV3Q29udHJvbGxlci5jcHAK
QEAgLTEsMyArMSw1IEBACisjaW5jbHVkZSA8YWxnb3JpdGhtPgorI2luY2x1ZGUgPGFycmF5Pgog
I2luY2x1ZGUgPHN0cmluZz4KICNpbmNsdWRlICJ2aWV3cy9WaWV3Q29udHJvbGxlci5oIgogCkBA
IC0yMSw2ICsyMywzNiBAQAogI2luY2x1ZGUgInV0aWxzL1RocmVhZFBvb2wuaCIKICNpbmNsdWRl
IDxtdXRleD4KIAorbmFtZXNwYWNlCit7CitTeXN0ZW1EYXRhKiBnZXRTdGVhbUxpYnJhcnlOZWln
aGJvcihTeXN0ZW1EYXRhKiBjdXJyZW50LCBpbnQgZGlyZWN0aW9uKQoreworCWlmIChTZXR0aW5n
czo6Z2V0SW5zdGFuY2UoKS0+Z2V0U3RyaW5nKCJUaGVtZVNldCIpICE9ICJlcy10aGVtZS1zdGVh
bS1pbnNwaXJlZCIgfHwKKwkgICAgIWN1cnJlbnQtPmlzQ29sbGVjdGlvbigpKQorCQlyZXR1cm4g
bnVsbHB0cjsKKworCXN0YXRpYyBjb25zdCBzdGQ6OmFycmF5PHN0ZDo6c3RyaW5nLCAzPiBsaWJy
YXJ5ID0geyJyZWNlbnQiLCAiYWxsIiwgImZhdm9yaXRlcyJ9OworCWNvbnN0IGF1dG8gZW50cnkg
PSBzdGQ6OmZpbmQobGlicmFyeS5iZWdpbigpLCBsaWJyYXJ5LmVuZCgpLCBjdXJyZW50LT5nZXRO
YW1lKCkpOworCWlmIChlbnRyeSA9PSBsaWJyYXJ5LmVuZCgpKQorCQlyZXR1cm4gbnVsbHB0cjsK
KworCWNvbnN0IGludCBjb3VudCA9IHN0YXRpY19jYXN0PGludD4obGlicmFyeS5zaXplKCkpOwor
CWNvbnN0IGludCBpbmRleCA9IHN0YXRpY19jYXN0PGludD4oZW50cnkgLSBsaWJyYXJ5LmJlZ2lu
KCkpOworCWNvbnN0IGF1dG8mIHN5c3RlbXMgPSBTeXN0ZW1EYXRhOjpzU3lzdGVtVmVjdG9yOwor
CWZvciAoaW50IHN0ZXAgPSAxOyBzdGVwIDwgY291bnQ7ICsrc3RlcCkKKwl7CisJCWNvbnN0IGF1
dG8mIG5hbWUgPSBsaWJyYXJ5WyhpbmRleCArIGRpcmVjdGlvbiAqIHN0ZXAgKyBjb3VudCkgJSBj
b3VudF07CisJCWNvbnN0IGF1dG8gdGFyZ2V0ID0gc3RkOjpmaW5kX2lmKHN5c3RlbXMuYmVnaW4o
KSwgc3lzdGVtcy5lbmQoKSwgWyZuYW1lXShTeXN0ZW1EYXRhKiBzeXN0ZW0pIHsKKwkJCXJldHVy
biBzeXN0ZW0tPmlzQ29sbGVjdGlvbigpICYmIHN5c3RlbS0+Z2V0TmFtZSgpID09IG5hbWUgJiYg
c3lzdGVtLT5pc1Zpc2libGUoKTsKKwkJfSk7CisJCWlmICh0YXJnZXQgIT0gc3lzdGVtcy5lbmQo
KSkKKwkJCXJldHVybiAqdGFyZ2V0OworCX0KKworCXJldHVybiBjdXJyZW50OworfQorfQorCiBW
aWV3Q29udHJvbGxlciogVmlld0NvbnRyb2xsZXI6OnNJbnN0YW5jZSA9IE5VTEw7CiAKIFZpZXdD
b250cm9sbGVyKiBWaWV3Q29udHJvbGxlcjo6Z2V0KCkKQEAgLTExOCw3ICsxNTAsOCBAQAogCVN5
c3RlbURhdGEqIHN5c3RlbSA9IGdldFN0YXRlKCkuZ2V0U3lzdGVtKCk7CiAJYXNzZXJ0KHN5c3Rl
bSk7CiAKLQlzeXN0ZW0gPSBzeXN0ZW0tPmdldE5leHQoKTsKKwlhdXRvIHRhcmdldCA9IGdldFN0
ZWFtTGlicmFyeU5laWdoYm9yKHN5c3RlbSwgMSk7CisJc3lzdGVtID0gdGFyZ2V0ID8gdGFyZ2V0
IDogc3lzdGVtLT5nZXROZXh0KCk7CiAJZ29Ub0dhbWVMaXN0KHN5c3RlbSk7CQogCiAJQXVkaW9N
YW5hZ2VyOjpnZXRJbnN0YW5jZSgpLT50aGVtZUNoYW5nZWQoc3lzdGVtLT5nZXRUaGVtZSgpKTsK
QEAgLTEzMCw3ICsxNjMsOCBAQAogCVN5c3RlbURhdGEqIHN5c3RlbSA9IGdldFN0YXRlKCkuZ2V0
U3lzdGVtKCk7CiAJYXNzZXJ0KHN5c3RlbSk7CiAKLQlzeXN0ZW0gPSBzeXN0ZW0tPmdldFByZXYo
KTsKKwlhdXRvIHRhcmdldCA9IGdldFN0ZWFtTGlicmFyeU5laWdoYm9yKHN5c3RlbSwgLTEpOwor
CXN5c3RlbSA9IHRhcmdldCA/IHRhcmdldCA6IHN5c3RlbS0+Z2V0UHJldigpOwogCWdvVG9HYW1l
TGlzdChzeXN0ZW0pOwogCiAJQXVkaW9NYW5hZ2VyOjpnZXRJbnN0YW5jZSgpLT50aGVtZUNoYW5n
ZWQoc3lzdGVtLT5nZXRUaGVtZSgpKTsK
PATCH64
echo 'd2ed453ab97b70fc66f377fef80294d9f9aa501aa22212058546f935bd6448ed  steam-library-navigation.patch' |
  (cd "$out" && sha256sum -c -)
git -C source apply --check "$out/steam-library-navigation.patch"
git -C source apply "$out/steam-library-navigation.patch"
git -C source diff --check
test "$(git -C source diff --name-only)" = es-app/src/views/ViewController.cpp
cp /work/r6a-quick-menu-rev2.patch "$out/r6a-quick-menu-rev2.patch"
echo '756ccdf72aaad1e5ba56f6e201b87bc5b4532e28f35fb345aab26b1ff3925f2e  r6a-quick-menu-rev2.patch' |
  (cd "$out" && sha256sum -c -)
git -C source apply --check "$out/r6a-quick-menu-rev2.patch"
git -C source apply --index "$out/r6a-quick-menu-rev2.patch"
git -C source diff HEAD --check
test "$(git -C source diff HEAD --name-only)" = "$(printf '%s\n' es-app/CMakeLists.txt es-app/src/guis/GuiQuickMenu.cpp es-app/src/guis/GuiQuickMenu.h es-app/src/main.cpp es-app/src/views/ViewController.cpp es-core/src/Window.cpp es-core/src/Window.h)"
cp /work/r6b2-session-registry.patch "$out/r6b2-session-registry.patch"
echo '7bb5838c6a67cdda19f53f53d469d552140e019a40dd2e9f9a4739b9b6c72ae8  r6b2-session-registry.patch' |
  (cd "$out" && sha256sum -c -)
git -C source apply --check --index "$out/r6b2-session-registry.patch"
git -C source apply --index "$out/r6b2-session-registry.patch"
git -C source diff HEAD --check
test "$(git -C source diff HEAD --name-only)" = "$(printf '%s\n' es-app/CMakeLists.txt es-app/src/FileData.cpp es-app/src/RG52SessionRegistry.cpp es-app/src/RG52SessionRegistry.h es-app/src/guis/GuiQuickMenu.cpp es-app/src/guis/GuiQuickMenu.h es-app/src/main.cpp es-app/src/views/ViewController.cpp es-core/src/Window.cpp es-core/src/Window.h)"
g++-12 -std=c++11 -Wall -Wextra -Werror -I/work/profiles/native /work/profiles/native/pilot_test.cpp -o perf-pilot-test
./perf-pilot-test
install -D -m 0644 /work/profiles/profile_store.py /usr/lib/rg52-quick-menu/profile_store.py
install -m 0644 /work/profiles/performance_adapters.py /work/profiles/native/ppsspp_saved_trial.py /usr/lib/rg52-quick-menu/
PYTHONPATH=/work/profiles python3 -m unittest discover -s /work/profiles -p 'test_*.py' -v
g++-12 -std=c++11 -Wall -Wextra -Werror -I/work/profiles/native /work/profiles/native/saved_profile_test.cpp -o saved-profile-test
XDG_CONFIG_HOME="$(mktemp -d)" ./saved-profile-test
if [ -d /work/sidebar-performance ]; then
  python3 - <<'PY_SYNTAX'
from pathlib import Path
for source in Path('/work/sidebar-performance').glob('*.py'):
    compile(source.read_bytes(), str(source), 'exec')
PY_SYNTAX
  PYTHONPATH=/work/profiles python3 -m unittest discover -s /work/sidebar-performance/tests -v
fi
python3 /work/profiles/native/apply_native_pilot.py source
# The pinned bootstrap patch still has the historical placeholder.
# Make sure candidate generation leaves only the current menu.
if grep -Fq 'SYSTEM SETTINGS' source/es-app/src/guis/GuiQuickMenu.cpp; then
  echo "Deferred System Settings entry leaked into the candidate" >&2
  exit 1
fi
git -C source add -- es-app/src/FileData.cpp es-app/src/RG52PerformancePilot.h es-app/src/RG52SavedProfiles.h es-app/src/guis/GuiMenu.cpp es-app/src/guis/GuiMenu.h es-app/src/guis/GuiQuickMenu.cpp es-app/src/guis/GuiQuickMenu.h es-core/src/components/MenuComponent.h es-app/src/views/gamelist/GridGameListView.cpp es-core/src/resources/Font.cpp es-core/src/resources/Font.h es-app/src/views/gamelist/GridGameListView.h es-core/src/components/GridTileComponent.cpp es-core/src/components/GridTileComponent.h es-core/src/components/ImageGridComponent.h
git -C source diff HEAD --check
test "$(git -C source diff HEAD --name-only)" = "$(printf '%s\n' es-app/CMakeLists.txt es-app/src/FileData.cpp es-app/src/RG52PerformancePilot.h es-app/src/RG52SavedProfiles.h es-app/src/RG52SessionRegistry.cpp es-app/src/RG52SessionRegistry.h es-app/src/guis/GuiMenu.cpp es-app/src/guis/GuiMenu.h es-app/src/guis/GuiQuickMenu.cpp es-app/src/guis/GuiQuickMenu.h es-app/src/main.cpp es-app/src/views/ViewController.cpp es-app/src/views/gamelist/GridGameListView.cpp es-app/src/views/gamelist/GridGameListView.h es-core/src/Window.cpp es-core/src/Window.h es-core/src/components/GridTileComponent.cpp es-core/src/components/GridTileComponent.h es-core/src/components/ImageGridComponent.h es-core/src/components/MenuComponent.h es-core/src/resources/Font.cpp es-core/src/resources/Font.h)"
(cd /work && sha256sum profiles/native/*.h profiles/native/*.inc profiles/native/*.py profiles/native/*.cpp) > "$out/performance-pilot-inputs.txt"



# The dArkOS GLES build expects the libgo2 audio declarations.
go2_header_commit=bc992566bb86f2fe0c8d981d4db46e2e2beb5b0e
curl --fail --silent --show-error --location --retry 2 \
  "https://raw.githubusercontent.com/OtherCrashOverride/libgo2/$go2_header_commit/src/audio.h" -o go2-audio.h
test "$(git -C source hash-object "$PWD/go2-audio.h")" = bf6dd3da513e5ffba3d52cd27f80a2cb9a4c7f32
install -D -m 0644 go2-audio.h /usr/local/include/go2/audio.h

mali_dir="$PWD/mali-link"
mali_name=libmali-bifrost-g52-g29p1.so
mkdir "$mali_dir"
cp /rg52-bsp/mali.tar.gz mali.tar.gz
test "$(git -C source hash-object "$PWD/mali.tar.gz")" = 38af06f267b238b46694f6e06090d29375b6afe0
tar -xOzf mali.tar.gz "mali/$mali_name" > "$mali_dir/$mali_name"
readelf -W -d "$mali_dir/$mali_name" | grep -F 'Library soname: [libmali.so.1]'
ln -s "$mali_name" "$mali_dir/libEGL.so"
ln -s "$mali_name" "$mali_dir/libGLESv1_CM.so"
{
  printf 'FCAMOD commit: %s\n' "$(git -C source rev-parse HEAD)"
  git -C source submodule status --recursive
  printf 'libgo2 audio header commit: %s\n' "$go2_header_commit"
  sha256sum go2-audio.h
  printf 'Debian snapshot: %s\n' "$snapshot"
  printf 'RG52 BSP archive Git blob: %s\n' "$(git -C source hash-object "$PWD/mali.tar.gz")"
  sha256sum "$mali_dir/$mali_name" | sed "s|$mali_dir/||"
} > "$out/source-and-inputs.txt"
{ gcc-12 --version; g++-12 --version; cmake --version; } > "$out/compiler.txt"
dpkg-query -W -f='${binary:Package}\t${Version}\n' | sort > "$out/build-packages.tsv"

CC=gcc-12 CXX=g++-12 cmake -S source -B build \
  -DGLES=ON -DCEC=OFF -DRPI=OFF -DCMAKE_SKIP_RPATH=ON \
  "-DCMAKE_EXE_LINKER_FLAGS=-L$mali_dir" \
  "-DOPENGLES_gl_LIBRARY=$mali_dir/libGLESv1_CM.so" \
  -DGAMESDB_APIKEY=configure-at-runtime
cmake --build build --parallel 2
install -m 0755 source/emulationstation "$out/emulationstation"
cp build/CMakeCache.txt "$out/CMakeCache.txt"
install -m 0644 /work/profiles/profile_store.py /work/profiles/performance_adapters.py /work/profiles/native/ppsspp_saved_trial.py "$out/"

if [ -d /work/sidebar-performance ]; then
  install -m 0644 /work/sidebar-performance/*.py /work/sidebar-performance/*.service "$out/"
  gcc-12 -Wall -Wextra -Werror -shared -fPIC -o "$out/quit_event.so" /work/sidebar-performance/quit_event.c -ldl -lSDL2
fi

cd "$out"
install -m 0644 /work/THIRD_PARTY_NOTICES.md /work/LICENSES/EmulationStation-MIT.txt .
readelf -W -h -l -n emulationstation > elf-headers.txt
readelf -W -d emulationstation > dynamic-dependencies.txt
readelf -W --version-info emulationstation > symbol-versions.txt
readelf -W --dyn-syms emulationstation > dynamic-symbols.txt
grep -Eq 'Class:[[:space:]]+ELF64' elf-headers.txt
grep -Eq 'Machine:[[:space:]]+AArch64' elf-headers.txt
grep -F '/lib/ld-linux-aarch64.so.1' elf-headers.txt
for name in libSDL2-2.0.so.0 libSDL2_mixer-2.0.so.0 libmali.so.1; do
  grep -F "Shared library: [$name]" dynamic-dependencies.txt
done
if grep -Eq '\((RPATH|RUNPATH)\)|Shared library: \[/|\[lib(EGL|GLESv1_CM)\.so' dynamic-dependencies.txt; then
  echo "Unexpected dynamic link metadata" >&2
  cat dynamic-dependencies.txt >&2
  exit 1
fi
if grep -aFq "$mali_dir" emulationstation; then
  echo 'Mali staging path leaked into the executable' >&2
  exit 1
fi
sha256sum emulationstation steam-library-navigation.patch r6a-quick-menu-rev2.patch r6b2-session-registry.patch *.txt *.tsv CMakeCache.txt *.py THIRD_PARTY_NOTICES.md $(find . -maxdepth 1 \( -name "*.service" -o -name "quit_event.so" \) -printf "%f\n" | sort) > SHA256SUMS
sha256sum -c SHA256SUMS
tar -czf /out/rg52-emulationstation-arm64.tar.gz -- *
cd /out
sha256sum rg52-emulationstation-arm64.tar.gz > rg52-emulationstation-arm64.tar.gz.sha256

#!/bin/bash
# Compila e monta tudo que sai para Linux: tar.gz, .deb, .rpm e AppImage. Roda num Ubuntu 22.04 limpo, como root, para o
# programa abrir também em sistemas mais antigos:
#
#   docker run --rm -v "$PWD:/src:ro" -v "$PWD/target/pacotes:/out" ubuntu:22.04 bash /src/pacotes/linux.sh
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq curl ca-certificates build-essential dpkg-dev rpm file patchelf desktop-file-utils librsvg2-bin \
  libwebkit2gtk-4.1-dev librsvg2-dev dconf-gsettings-backend libglib2.0-bin >/dev/null
if ! command -v cargo >/dev/null; then
  curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal >/dev/null 2>&1
  . "$HOME/.cargo/env"
fi

cd /src
export CARGO_TARGET_DIR=/out/target
cargo build --release --locked 2>&1 | tail -1
version=$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)
lib=/usr/lib/x86_64-linux-gnu
work=$(mktemp -d)
rm -f /out/slate* /out/*.AppImage

# a mesma árvore serve ao .deb, ao .rpm e ao AppImage
tree=$work/tree
install -D "$CARGO_TARGET_DIR/release/slate" "$tree/usr/bin/slate"
install -Dm644 pacotes/slate.desktop "$tree/usr/share/applications/slate.desktop"
install -Dm644 icones/slate.svg "$tree/usr/share/icons/hicolor/scalable/apps/slate.svg"
install -Dm644 LICENSE "$tree/usr/share/doc/slate/copyright"
install -Dm644 fontes/OFL.txt "$tree/usr/share/doc/slate/LICENSE-DM-Sans.txt"
desktop-file-validate "$tree/usr/share/applications/slate.desktop"

# tar.gz
plain=$work/slate-linux-x86_64
install -D "$tree/usr/bin/slate" "$plain/slate"
install -m644 LICENSE "$plain/LICENSE"
install -m644 fontes/OFL.txt "$plain/LICENSE-DM-Sans.txt"
tar -C "$work" --owner=0 --group=0 -czf /out/slate-linux-x86_64.tar.gz slate-linux-x86_64

# .deb
deb=$work/deb
cp -a "$tree" "$deb"
mkdir -p "$deb/DEBIAN" "$work/debian"
touch "$work/debian/control"
needs=$(cd "$work" && dpkg-shlibdeps -O "$deb/usr/bin/slate" 2>/dev/null | sed 's/^shlibs:Depends=//')
cat >"$deb/DEBIAN/control" <<END
Package: slate
Version: $version
Architecture: amd64
Maintainer: Duck <69220866+duck1201@users.noreply.github.com>
Installed-Size: $(du -sk "$tree" | cut -f1)
Depends: $needs
Recommends: xdg-utils, xdg-user-dirs
Section: devel
Priority: optional
Homepage: https://github.com/duck1201/slate
Description: Local HTML pages made by Claude Code, in their own window
 Shows the pages with version history, and sends what you point at back to
 the session. Run "slate install" once to teach Claude Code to use it.
END
dpkg-deb --root-owner-group -Zxz --build "$deb" "/out/slate_${version}_amd64.deb" >/dev/null

# .rpm: o que ele pede sai das bibliotecas que o programa usa
cat >"$work/slate.spec" <<END
Name: slate
Version: $version
Release: 1
Summary: Local HTML pages made by Claude Code, in their own window
License: MIT AND OFL-1.1
URL: https://github.com/duck1201/slate
Recommends: xdg-utils
Recommends: xdg-user-dirs
%description
Shows the pages with version history, and sends what you point at back to the
session. Run "slate install" once to teach Claude Code to use it.
%install
cp -a %{tree}/. %{buildroot}/
%files
/usr/bin/slate
/usr/share/applications/slate.desktop
/usr/share/icons/hicolor/scalable/apps/slate.svg
/usr/share/doc/slate
END
rpmbuild -bb --quiet --define "_topdir $work/rpm" --define "_rpmdir /out" --define "tree $tree" \
  --define "_binary_payload w9.xzdio" --define "_build_id_links none" --define "__strip /bin/true" \
  --define "_rpmfilename slate-$version-1.x86_64.rpm" --target x86_64 "$work/slate.spec"

# AppImage: leva o WebKit junto
fetch() {
  curl -sSfL -o "$work/$3" "https://github.com/$1/releases/download/continuous/$2"
  echo "$4  $work/$3" | sha256sum -c --quiet
  chmod +x "$work/$3"
}
fetch linuxdeploy/linuxdeploy linuxdeploy-x86_64.AppImage linuxdeploy 36afdc02a991409fc418c110ecc23b1d0e89b792b437551d64a165c585efb0a1
fetch AppImage/appimagetool appimagetool-x86_64.AppImage appimagetool e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03
fetch AppImage/type2-runtime runtime-x86_64 runtime 617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46
export APPIMAGE_EXTRACT_AND_RUN=1 NO_STRIP=1
app=$work/Slate.AppDir
cp -a "$tree" "$app"
kit=lib/x86_64-linux-gnu/webkit2gtk-4.1
mkdir -p "$app/usr/$kit" "$app/usr/lib/gio"
cp -a "/usr/$kit"/WebKit*Process "/usr/$kit/injected-bundle" "$app/usr/$kit/"
cp "$lib/gio/modules/libdconfsettings.so" "$app/usr/lib/gio/"
printers=usr/lib/gtk-3.0/3.0.0/printbackends # o PDF sai pela impressora "arquivo" do GTK
mkdir -p "$app/$printers"
cp "$lib/gtk-3.0/3.0.0/printbackends/libprintbackend-file.so" "$app/$printers/"
"$work/linuxdeploy" --appdir "$app" --executable "$app/usr/bin/slate" --deploy-deps-only "$app/usr/$kit" \
  --deploy-deps-only "$app/usr/$kit/injected-bundle" --deploy-deps-only "$app/usr/lib/gio" \
  --deploy-deps-only "$app/$printers" \
  --custom-apprun pacotes/AppRun >"$work/linuxdeploy.log" 2>&1 || { tail -30 "$work/linuxdeploy.log"; exit 1; }
# o WebKit procura os processos dele num caminho fixo. Com o mesmo número de letras, passa a ser relativo (ver AppRun)
found=0
for file in "$app"/usr/lib/libwebkit2gtk-4.1.so* "$app"/usr/lib/libjavascriptcoregtk-4.1.so*; do
  if grep -q "/usr/$kit" "$file"; then found=1; fi
  sed -i "s|/usr/$kit|././/$kit|g" "$file"
done
[ $found = 1 ] || { echo "o WebKit mudou de jeito: não achei o caminho dele"; exit 1; }
mkdir -p "$app/usr/share/glib-2.0/schemas"
cp /usr/share/glib-2.0/schemas/org.gtk.Settings.*.xml /usr/share/glib-2.0/schemas/org.gnome.desktop.*.xml \
  /usr/share/glib-2.0/schemas/gschema.dtd "$app/usr/share/glib-2.0/schemas/" 2>/dev/null || true
glib-compile-schemas "$app/usr/share/glib-2.0/schemas"
ARCH=x86_64 "$work/appimagetool" --no-appstream --runtime-file "$work/runtime" "$app" /out/Slate-x86_64.AppImage \
  >"$work/appimage.log" 2>&1 || { tail -30 "$work/appimage.log"; exit 1; }

chown "$(stat -c %u:%g /out)" /out/slate* /out/*.AppImage
ls -l /out

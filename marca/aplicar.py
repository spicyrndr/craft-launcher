#!/usr/bin/env python3
"""Aplica la marca Spicy Suite a una copia del código de ArtCraft Launcher.

    python marca/aplicar.py <carpeta-del-original>            textos, identidad y activos
    python marca/aplicar.py <carpeta-del-original> --iconos   después de packaging/icons.sh

Solo cambia nombres, identificadores, enlaces, colores y archivos de marca; la lógica del
launcher (descargas, verificación, instalación, detección de apps) queda como en el original.
Cada regla debe encontrar el texto que busca: si el original cambió esa línea, el script se
detiene con el archivo y la regla en vez de dejar una compilación a medias.
"""

import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tomllib

MARCA = pathlib.Path(__file__).resolve().parent
ACTIVOS = MARCA / "activos"

NOMBRE = "Spicy Suite"
ID = "spicy-suite"
ID_APP = "studio.spicyrender.spicy-suite"
EDITOR = "Spicy Render"
REPO = "spicyrndr/craft-launcher"
SITIO = "https://spicyrender.studio"
# Fijos para siempre: si cambian, Windows deja de reconocer las instalaciones anteriores.
UPGRADE_CODE = "82E12527-2CAB-4A21-9D17-4FDB7C3D432F"
GUID_APP = "840C7566-644D-4ECB-8A94-3930EBFE30B3"
GUID_MENU = "BCF4A9A2-360D-42FC-8A3C-D37C3CBD8EDB"
GUID_ESCRITORIO = "CA9FEAE1-1671-46D7-8195-000054E23549"
# Otro puerto que el original, para que Spicy Suite y ArtCraft Launcher no se confundan si los dos
# están abiertos en la misma computadora.
PUERTO = "47_431"

# Desde la 0.5, la instalación y la autoactualización viven en la biblioteca craft-update de
# storytold/craft-libs, con su propia definición del launcher. Se descarga en la versión exacta que
# pide el original, dentro del código, y Cargo la usa en lugar de la de GitHub (ver biblioteca()).
LIBS_URL = "https://github.com/storytold/craft-libs"
LIBS = ".spicy-libs"

# Archivos de texto donde aparecen el nombre y la identidad del launcher.
TEXTO = (".rs", ".tsv", ".toml", ".ps1", ".wxs", ".wxl", ".sh", ".in", ".py", ".txt")
ALCANCE = ("crates", "apps", "packaging/windows", "packaging/macos", "packaging/icons.sh")


class ReglaRota(Exception):
    pass


class Arbol:
    def __init__(self, raiz):
        self.raiz = pathlib.Path(raiz).resolve()
        if not (self.raiz / "crates/core/src/catalog.rs").is_file():
            raise ReglaRota(f"{self.raiz} no parece el código de ArtCraft Launcher")
        self.hechos = 0

    def ruta(self, rel):
        return self.raiz / rel

    def leer(self, rel):
        # Sin traducir saltos de línea: el archivo queda igual salvo lo que cambian las reglas.
        with open(self.ruta(rel), encoding="utf-8", newline="") as f:
            return f.read()

    def escribir(self, rel, texto):
        self.ruta(rel).write_text(texto, encoding="utf-8", newline="")

    def archivos(self):
        for base in ALCANCE:
            p = self.ruta(base)
            candidatos = [p] if p.is_file() else sorted(p.rglob("*"))
            for f in candidatos:
                if f.is_file() and f.suffix in TEXTO:
                    yield f.relative_to(self.raiz).as_posix()

    def cambiar(self, rel, viejo, nuevo, veces=1):
        """Cambia `viejo` por `nuevo` en un archivo; exige exactamente `veces` apariciones (None: al menos una)."""
        texto = self.leer(rel)
        n = texto.count(viejo)
        if n == 0 or (veces is not None and n != veces):
            raise ReglaRota(f"{rel}: se esperaban {veces} apariciones de {viejo!r} y hay {n}")
        self.escribir(rel, texto.replace(viejo, nuevo))
        self.hechos += n

    def cambiar_en_pruebas(self, rel, viejo, nuevo):
        """Como cambiar(), pero solo dentro del módulo de pruebas del archivo (`#[cfg(test)] mod …`):
        el código que se compila en la app no se toca. Exige al menos una aparición."""
        texto = self.leer(rel)
        m = re.search(r"\n#\[cfg\(test\)\]\s*\n\s*(?:pub(?:\(crate\))? )?mod \w+", texto)
        if not m:
            raise ReglaRota(f"{rel}: no tiene módulo de pruebas")
        codigo, pruebas = texto[: m.start()], texto[m.start() :]
        n = pruebas.count(viejo)
        if n == 0:
            raise ReglaRota(f"{rel}: las pruebas ya no tienen {viejo!r}")
        self.escribir(rel, codigo + pruebas.replace(viejo, nuevo))
        self.hechos += n

    def cambiar_en_todos(self, viejo, nuevo, minimo=1, excepto=()):
        """Cambia `viejo` por `nuevo` en todo el alcance; exige al menos `minimo` apariciones."""
        total = 0
        for rel in self.archivos():
            if rel in excepto:
                continue
            texto = self.leer(rel)
            n = texto.count(viejo)
            if n:
                self.escribir(rel, texto.replace(viejo, nuevo))
                total += n
        if total < minimo:
            raise ReglaRota(f"se esperaban al menos {minimo} apariciones de {viejo!r} y hay {total}")
        self.hechos += total
        return total

    def cambiar_filas(self, fuente, viejo, nuevo):
        """En los catálogos de idiomas, cambia `viejo` por `nuevo` en las filas cuyo texto en inglés es `fuente`."""
        total = 0
        for f in sorted(self.ruta("crates/ui-egui/src/i18n").glob("*.tsv")):
            rel = f.relative_to(self.raiz).as_posix()
            lineas = self.leer(rel).split("\n")
            for i, linea in enumerate(lineas):
                columnas = linea.split("\t")
                if len(columnas) >= 3 and columnas[1] == fuente:
                    lineas[i] = linea.replace(viejo, nuevo)
                    total += 1
            self.escribir(rel, "\n".join(lineas))
        if total == 0:
            raise ReglaRota(f"ningún catálogo tiene la fila {fuente!r}")
        self.hechos += total

    def copiar(self, origen, destino, debe_existir=True):
        d = self.ruta(destino)
        if debe_existir and not d.is_file():
            raise ReglaRota(f"{destino} ya no existe en el original")
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ACTIVOS / origen, d)
        self.hechos += 1

    def renombrar(self, viejo, nuevo):
        if not self.ruta(viejo).is_file():
            raise ReglaRota(f"{viejo} ya no existe en el original")
        self.ruta(viejo).rename(self.ruta(nuevo))
        self.hechos += 1

    def borrar(self, patron):
        for f in sorted(self.raiz.glob(patron)):
            if f.is_file():
                f.unlink()


def nombres(a):
    # Antes que nada, porque las reglas siguientes buscan el texto ya cambiado.
    a.cambiar_en_todos("ArtCraft Launcher", NOMBRE, minimo=100)
    a.cambiar_en_todos("ArtCraftLauncher", "SpicySuite", minimo=5)
    # Húngaro: «az» va antes de vocal (az ArtCraft) y «a» antes de consonante (a Spicy Suite).
    a.cambiar_en_todos("az Spicy Suite", "a Spicy Suite", minimo=0)
    a.cambiar_en_todos("Az Spicy Suite", "A Spicy Suite", minimo=0)


def catalogo(a):
    c = "crates/core/src/catalog.rs"
    a.cambiar(c, 'pub const WEBSITE_URL: &str = "https://getartcraft.com";', f'pub const WEBSITE_URL: &str = "{SITIO}";')
    a.cambiar(
        c,
        'pub const SOCIAL: [(&str, &str); 5] = [\n'
        '    ("X", "https://x.com/get_artcraft"),\n'
        '    ("Instagram", "https://www.instagram.com/officialartcraftstudios"),\n'
        '    ("LinkedIn", "https://www.linkedin.com/company/artcraft-ai"),\n'
        '    ("YouTube", "https://www.youtube.com/@OfficialArtcraftStudios"),\n'
        '    ("TikTok", "https://www.tiktok.com/@artcraft.studios"),\n'
        '];',
        'pub const SOCIAL: [(&str, &str); 3] = [\n'
        '    ("Instagram", "https://www.instagram.com/spicyrender.mx"),\n'
        '    ("Facebook", "https://www.facebook.com/spicyrender"),\n'
        '    ("Behance", "https://www.behance.net/SPICYRENDER"),\n'
        '];',
    )
    a.cambiar(
        c,
        'pub const LAUNCHER: CraftApp = app(\n    "artcraft-launcher",\n',
        f'pub const LAUNCHER: CraftApp = app(\n    "{ID}",\n',
    )
    a.cambiar(c, '    "storytold/craft-launcher",\n);', f'    "{REPO}",\n);')
    a.cambiar(c, 'pub const LAUNCHER_REPO: &str = "storytold/craft-launcher";', f'pub const LAUNCHER_REPO: &str = "{REPO}";')
    a.cambiar(c, 'pub const LAUNCHER_ID: &str = "artcraft-launcher";', f'pub const LAUNCHER_ID: &str = "{ID}";')
    # El launcher lleva su propio identificador de macOS; las apps conservan el suyo.
    a.cambiar(
        c,
        '    pub fn bundle_id(&self) -> String {\n'
        '        self.bundle.map_or_else(|| format!("ai.storyteller.{}", self.id), str::to_string)\n'
        '    }',
        '    pub fn bundle_id(&self) -> String {\n'
        '        if self.id == LAUNCHER_ID {\n'
        f'            return "{ID_APP}".to_string();\n'
        '        }\n'
        '        self.bundle.map_or_else(|| format!("ai.storyteller.{}", self.id), str::to_string)\n'
        '    }',
    )


def identidad(a):
    a.cambiar("apps/artcraft-launcher/src/main.rs", 'const APP_ID: &str = "ai.storyteller.artcraft-launcher";', f'const APP_ID: &str = "{ID_APP}";')
    a.cambiar("crates/native/src/login.rs", 'const ID: &str = "ai.storyteller.artcraft-launcher";', f'const ID: &str = "{ID_APP}";')
    # La clave del registro y el identificador de macOS de la autoactualización están ahora en
    # craft-update: ver biblioteca().
    u = "crates/native/src/single_instance.rs"
    a.cambiar(u, "const PORT: u16 = 47_413;", f"const PORT: u16 = {PUERTO};")
    a.cambiar(u, "artcraft-launcher:", f"{ID}:", veces=None)
    b = "apps/artcraft-launcher/build.rs"
    a.cambiar(b, '.set("CompanyName", "Learning Machines LLC")', f'.set("CompanyName", "{EDITOR}")')
    a.cambiar(
        b,
        '.set("LegalCopyright", "Copyright (c) the Spicy Suite authors. MIT OR Apache-2.0.")',
        '.set("LegalCopyright", "Spicy Suite, based on ArtCraft Launcher. Copyright (c) the ArtCraft Launcher authors. MIT OR Apache-2.0.")',
    )
    a.cambiar(b, '.set("OriginalFilename", "artcraft-launcher.exe")', f'.set("OriginalFilename", "{ID}.exe")')
    a.cambiar(b, '.set("InternalName", "artcraft-launcher")', f'.set("InternalName", "{ID}")')
    # El ejecutable se llama spicy-suite; el paquete de cargo conserva su nombre (Cargo.lock no cambia).
    t = "apps/artcraft-launcher/Cargo.toml"
    a.cambiar(t, 'default-run = "artcraft-launcher"', f'default-run = "{ID}"')
    a.cambiar(t, "publish = false\n", f'publish = false\nautobins = false\n\n[[bin]]\nname = "{ID}"\npath = "src/main.rs"\n')


def interfaz(a):
    a.cambiar("crates/ui-egui/src/icons.rs", "pub const ARTCRAFT_LOGO_ASPECT: f32 = 1038.05 / 108.0;", "pub const ARTCRAFT_LOGO_ASPECT: f32 = 1815.55 / 220.75;")
    a.cambiar(
        "crates/ui-egui/src/icons.rs",
        '        "LinkedIn" => egui::include_image!("../../../assets/social/linkedin.svg"),\n',
        '        "LinkedIn" => egui::include_image!("../../../assets/social/linkedin.svg"),\n'
        '        "Facebook" => egui::include_image!("../../../assets/social/facebook.svg"),\n'
        '        "Behance" => egui::include_image!("../../../assets/social/behance.svg"),\n',
    )
    th = "crates/ui-egui/src/theme.rs"
    # El rojo de Spicy va en las superficies de acento (aviso de actualización, etiqueta, barra de
    # progreso, selección). `accent_ink` se queda azul: colorea estados informativos como
    # «Disponible para instalar», que en rojo parecerían errores.
    a.cambiar(th, "accent: hex(0x2d81ff),", "accent: hex(0xe43330),", veces=2)
    # Textos de la marca: los enlaces de Discord y GitHub siguen siendo los de ArtCraft (soporte
    # de las apps), así que sus textos no cambian.
    a.cambiar_en_todos('tl!("ArtCraft")', f'tl!("{EDITOR}")')
    a.cambiar_filas("ArtCraft", "ArtCraft", EDITOR)
    a.cambiar_en_todos('"ArtCraft on {name}"', f'"{EDITOR} on {{name}}"')
    a.cambiar_filas("ArtCraft on {name}", "ArtCraft", EDITOR)
    a.cambiar_en_todos('"Visit getartcraft.com"', '"Visit spicyrender.studio"', minimo=2)
    a.cambiar_filas("Visit getartcraft.com", "getartcraft.com", "spicyrender.studio")


def windows(a):
    p = "packaging/windows/package.ps1"
    a.cambiar(p, "$Pkg = 'artcraft-launcher'", f"$Pkg = '{ID}'")
    a.cambiar(p, "cargo build --release --locked -p $Pkg -p $GatewayPkg --target $Target", "cargo build --release --locked -p artcraft-launcher -p $GatewayPkg --target $Target")
    a.cambiar(p, "FromHtml('#2d81ff')", "FromHtml('#e43330')")
    w = "packaging/windows/artcraft-launcher.wxs"
    a.cambiar(w, "Learning Machines LLC", EDITOR, veces=None)
    a.cambiar(w, 'UpgradeCode="1AC08DBF-D4CF-4BA4-A81E-CAA5C1004974"', f'UpgradeCode="{UPGRADE_CODE}"')
    a.cambiar(w, 'Guid="55DCC431-EBEF-4C11-BABB-6D78CE0ECF4E"', f'Guid="{GUID_APP}"')
    a.cambiar(w, 'Guid="870F3DFA-BC0F-497F-85D5-A361B04826AF"', f'Guid="{GUID_MENU}"')
    a.cambiar(w, 'Guid="CF06DCF3-BE5A-4A2B-B3BF-F553CC6E5D60"', f'Guid="{GUID_ESCRITORIO}"')
    a.cambiar(w, 'Value="https://getartcraft.com/apps"', f'Value="{SITIO}"')
    a.cambiar(w, 'Value="https://github.com/storytold/craft-launcher/releases"', f'Value="https://github.com/{REPO}/releases"')
    a.cambiar(w, 'Value="ai.storyteller.artcraft-launcher"', f'Value="{ID_APP}"', veces=2)
    a.cambiar(w, "artcraft-launcher.exe", f"{ID}.exe", veces=2)
    a.renombrar(w, f"packaging/windows/{ID}.wxs")
    a.renombrar("packaging/windows/artcraft-launcher.en-us.wxl", f"packaging/windows/{ID}.en-us.wxl")
    k = "packaging/windows/check-icons.ps1"
    a.cambiar(k, "'artcraft-launcher.wxs'", f"'{ID}.wxs'")
    a.cambiar(k, "$AppId = 'ai.storyteller.artcraft-launcher'", f"$AppId = '{ID_APP}'")
    a.cambiar("packaging/windows/sign.ps1", "'https://github.com/storytold/craft-launcher'", f"'https://github.com/{REPO}'")
    a.cambiar("packaging/windows/portable.txt", "artcraft-launcher.exe", f"{ID}.exe")
    # Lo que check-install-policy.ps1 compara con el MSI ya compilado: debe describir el de Spicy Suite.
    j = "packaging/windows/install-policy.json"
    a.cambiar(j, '"id": "artcraft-launcher",', f'"id": "{ID}",')
    a.cambiar(j, '"name": "ArtCraft Launcher",', f'"name": "{NOMBRE}",')
    a.cambiar(j, '"upgradeCode": "1AC08DBF-D4CF-4BA4-A81E-CAA5C1004974",', f'"upgradeCode": "{UPGRADE_CODE}",')
    a.cambiar(j, '"artcraft-launcher.wxs"', f'"{ID}.wxs"')
    a.cambiar(j, '"assets/app-icon/artcraft-launcher.ico"', f'"assets/app-icon/{ID}.ico"')
    a.cambiar(j, '"artcraft-launcher.en-us.wxl"', f'"{ID}.en-us.wxl"')
    a.cambiar(j, '"artcraft-launcher.exe"', f'"{ID}.exe"')
    a.cambiar(j, '"Software\\\\Learning Machines LLC\\\\ArtCraft Launcher"', f'"Software\\\\{EDITOR}\\\\{NOMBRE}"', veces=4)
    a.cambiar(j, "App Paths\\\\artcraft-launcher.exe", f"App Paths\\\\{ID}.exe")
    a.cambiar(j, '"[#ArtCraftLauncherExe]"', '"[#SpicySuiteExe]"')


def macos(a):
    m = "packaging/macos/package.sh"
    a.cambiar(m, "PKG=artcraft-launcher ", f"PKG={ID} ")
    a.cambiar(m, 'cargo build --release --locked -p "$PKG"', "cargo build --release --locked -p artcraft-launcher")
    i = "packaging/macos/Info.plist.in"
    a.cambiar(i, "<string>ai.storyteller.artcraft-launcher</string>", f"<string>{ID_APP}</string>")
    a.cambiar(
        i,
        "<string>Copyright © 2026 ArtCraft Team and the Spicy Suite contributors. MIT OR Apache-2.0.</string>",
        "<string>Spicy Suite, based on ArtCraft Launcher. Copyright © 2026 ArtCraft Team and the ArtCraft Launcher contributors. MIT OR Apache-2.0.</string>",
    )


def borrar_carpeta(carpeta):
    # Git deja sus objetos de solo lectura: en Windows hay que quitárselo para poder borrarlos.
    def escribible(funcion, ruta, _):
        os.chmod(ruta, stat.S_IWRITE)
        funcion(ruta)

    shutil.rmtree(carpeta, onerror=escribible)


def descargar_libs(rev, destino):
    """Copia de storytold/craft-libs en la versión `rev`, sin historial."""
    if destino.exists():
        borrar_carpeta(destino)
    destino.mkdir(parents=True)
    git = ["git", "-C", str(destino), "-c", "core.autocrlf=false"]
    for orden in (["init", "-q"], ["remote", "add", "origin", LIBS_URL], ["fetch", "-q", "--depth", "1", "origin", rev], ["checkout", "-q", "FETCH_HEAD"]):
        r = subprocess.run(git + orden, capture_output=True, text=True)
        if r.returncode != 0:
            raise ReglaRota(f"no se pudo descargar craft-libs {rev[:9]}: {r.stderr.strip()}")
    borrar_carpeta(destino / ".git")


def biblioteca(a):
    """craft-update instala y actualiza el launcher y trae su propia definición de él (nombre,
    repositorio, identificador). Sin la marca, Spicy Suite buscaría sus actualizaciones en
    storytold/craft-launcher y se reemplazaría por ArtCraft Launcher. Se cambia solo esa
    identidad; la lógica de instalación y la de las apps quedan como en el original."""
    m = re.search(r'^craft-update = \{[^}\n]*git = "' + re.escape(LIBS_URL) + r'", rev = "([0-9a-f]{40})"', a.leer("Cargo.toml"), re.M)
    if not m:
        raise ReglaRota("Cargo.toml: no se encontró craft-update de craft-libs con una versión fija (rev)")
    rev = m.group(1)
    if not (a.ruta(LIBS) / "Cargo.toml").is_file():
        descargar_libs(rev, a.ruta(LIBS))

    u = f"{LIBS}/crates/update/src"
    a.cambiar(
        f"{u}/suite.rs",
        'pub const LAUNCHER: App = App::new("artcraft-launcher", "ArtCraft Launcher", "Installs and updates the Craft App Suite", "storytold/craft-launcher");',
        f'pub const LAUNCHER: App = App {{\n'
        f'    developer: "{EDITOR}",\n'
        f'    bundle_id_override: Some("{ID_APP}"),\n'
        f'    ..App::new("{ID}", "{NOMBRE}", "Installs and updates the Craft App Suite", "{REPO}")\n'
        f'}};',
    )
    a.cambiar(f"{u}/status.rs", 'Self::Launcher => "ArtCraft Launcher",', f'Self::Launcher => "{NOMBRE}",')
    a.cambiar(f"{u}/install/macos.rs", "wasn't installed by ArtCraft Launcher", f"wasn't installed by {NOMBRE}")
    a.cambiar(f"{u}/install/linux.rs", "wasn't installed by ArtCraft Launcher", f"wasn't installed by {NOMBRE}")
    # Cómo se reconoce la instalación de Windows del propio launcher: el MSI de Spicy Suite registra
    # «Spicy Render» como editor y su carpeta en HKCU\Software\Spicy Render. Las apps siguen con
    # «Learning Machines LLC».
    a.cambiar(
        f"{u}/msi_copy.rs",
        r'open_subkey(format!(r"Software\Learning Machines LLC\{}", app.name))',
        r'open_subkey(format!(r"Software\{}\{}", if app.id == crate::suite::LAUNCHER.id { "'
        + EDITOR
        + r'" } else { "Learning Machines LLC" }, app.name))',
    )
    a.cambiar(
        f"{u}/detect.rs",
        "    publisher == PUBLISHER && app.names().any(|n| n == display_name)",
        f'    (publisher == PUBLISHER || (app.id == crate::suite::LAUNCHER.id && publisher == "{EDITOR}")) && app.names().any(|n| n == display_name)',
    )

    # Cargo compila con esta copia en vez de la de GitHub: todas las bibliotecas de craft-libs de
    # esta versión, para que haya una sola copia de cada una. Cargo.lock se pone al día después
    # (cargo metadata, en el flujo).
    carpetas = {}
    for manifiesto in a.ruta(LIBS).glob("crates/*/Cargo.toml"):
        n = re.search(r'^name\s*=\s*"([^"]+)"', manifiesto.read_text(encoding="utf-8"), re.M)
        if n:
            carpetas[n.group(1)] = manifiesto.parent.relative_to(a.raiz).as_posix()
    lock = tomllib.loads(a.leer("Cargo.lock"))
    usadas = sorted({p["name"] for p in lock["package"] if p.get("source", "").startswith(f"git+{LIBS_URL}") and p["source"].endswith(f"#{rev}")})
    if "craft-update" not in usadas:
        raise ReglaRota(f"Cargo.lock no usa craft-update de craft-libs {rev[:9]}")
    faltan = [n for n in usadas if n not in carpetas]
    if faltan:
        raise ReglaRota(f"craft-libs {rev[:9]} no tiene las bibliotecas {', '.join(faltan)}")
    a.cambiar("Cargo.toml", 'members = ["crates/*", "apps/*", "xtask"]\n', f'members = ["crates/*", "apps/*", "xtask"]\nexclude = ["{LIBS}"]\n')
    parche = f'\n# Spicy Suite: craft-libs {rev[:9]} con la marca (marca/aplicar.py).\n[patch."{LIBS_URL}"]\n'
    parche += "".join(f'{n} = {{ path = "{carpetas[n]}" }}\n' for n in usadas)
    a.escribir("Cargo.toml", a.leer("Cargo.toml").rstrip("\n") + "\n" + parche)
    a.hechos += len(usadas)


def pruebas(a):
    """Las pruebas del original que comprueban valores de la marca esperan ahora los de Spicy Suite,
    así siguen probando lo mismo: que cada enlace abre su página y que el launcher elige sus
    propios archivos al actualizarse."""
    # Las pruebas que lanzan el ejecutable lo buscan por su nombre, que en Spicy Suite es spicy-suite.
    a.cambiar_en_todos('env!("CARGO_BIN_EXE_artcraft-launcher")', f'env!("CARGO_BIN_EXE_{ID}")', minimo=1)
    # Versiones de ejemplo del launcher: sus archivos se llaman como los de Spicy Suite, para que
    # las pruebas sigan comprobando que el launcher elige los suyos al actualizarse.
    for rel in ("crates/native/src/self_update.rs", "crates/native/src/backend.rs"):
        a.cambiar_en_pruebas(rel, '"artcraft-launcher-', f'"{ID}-')
    a.cambiar_en_pruebas("crates/native/src/backend.rs", '"artcraft-launcher.exe"', f'"{ID}.exe"')
    # El catálogo firmado de ejemplo describe el launcher que lo lee: su identificador y su
    # repositorio (el catálogo solo vale si el repositorio coincide con el del launcher).
    a.cambiar_en_pruebas("crates/core/src/feed.rs", '[launcher]\nid = "artcraft-launcher"', f'[launcher]\nid = "{ID}"')
    a.cambiar_en_pruebas("crates/core/src/feed.rs", "storytold/craft-launcher", REPO)
    # Inicio automático en Linux: la entrada lleva el identificador de la app.
    a.cambiar_en_pruebas("crates/native/src/login.rs", "ai.storyteller.artcraft-launcher", ID_APP)
    u = "crates/ui-egui/tests/ui.rs"
    a.cambiar(u, '"artcraft-launcher"', f'"{ID}"', veces=None)
    a.cambiar(u, 'sites.contains(&"https://getartcraft.com".to_string())', f'sites.contains(&"{SITIO}".to_string())')
    a.cambiar(u, 'assert_eq!(sites, vec!["https://getartcraft.com".to_string()], "{sites:?}");', f'assert_eq!(sites, vec!["{SITIO}".to_string()], "{{sites:?}}");')
    a.cambiar(
        u,
        '    assert_eq!(click_opens(&mut h, "X").as_deref(), Some("https://x.com/get_artcraft"));\n'
        '    assert_eq!(click_opens(&mut h, "YouTube").as_deref(), Some("https://www.youtube.com/@OfficialArtcraftStudios"));\n'
        '    assert_eq!(click_opens(&mut h, "TikTok").as_deref(), Some("https://www.tiktok.com/@artcraft.studios"));\n'
        '    assert_eq!(click_opens(&mut h, "Instagram").as_deref(), Some("https://www.instagram.com/officialartcraftstudios"));\n'
        '    assert_eq!(click_opens(&mut h, "LinkedIn").as_deref(), Some("https://www.linkedin.com/company/artcraft-ai"));\n',
        '    assert_eq!(click_opens(&mut h, "Instagram").as_deref(), Some("https://www.instagram.com/spicyrender.mx"));\n'
        '    assert_eq!(click_opens(&mut h, "Facebook").as_deref(), Some("https://www.facebook.com/spicyrender"));\n'
        '    assert_eq!(click_opens(&mut h, "Behance").as_deref(), Some("https://www.behance.net/SPICYRENDER"));\n',
    )
    a.cambiar(
        u,
        'for label in ["Website", "GitHub", "Discord", "X", "YouTube", "TikTok", "Instagram", "LinkedIn"] {',
        'for label in ["Website", "GitHub", "Discord", "Instagram", "Facebook", "Behance"] {',
    )
    a.cambiar(u, 'assert_eq!(right.len(), 8, "{width}: {right:?}");', 'assert_eq!(right.len(), 6, "{width}: {right:?}");')
    a.cambiar(
        "crates/ui-egui/tests/hungarian.rs",
        'for label in ["Webhely", "GitHub", "X", "Instagram", "LinkedIn", "YouTube", "TikTok"] {',
        'for label in ["Webhely", "GitHub", "Instagram", "Facebook", "Behance"] {',
    )


def activos(a):
    # Los archivos de marca de ArtCraft se reemplazan en su lugar: el código los sigue buscando
    # en la misma ruta y no hay que tocarlo.
    a.copiar("spicy-logo.svg", "docs/brand/artcraft-logo.svg")
    a.copiar("spicy-logo-white.svg", "docs/brand/artcraft-logo-white.svg")
    a.copiar("spicy-mark.svg", "docs/brand/artcraft-mark.svg")
    a.copiar("spicy-mark-black.svg", "docs/brand/artcraft-mark-black.svg")
    a.copiar("dmg-background.svg", "packaging/macos/dmg/background.svg")
    a.copiar("social/facebook.svg", "assets/social/facebook.svg", debe_existir=False)
    a.copiar("social/behance.svg", "assets/social/behance.svg", debe_existir=False)
    # Lo que se genera a partir de esos archivos se borra, para que la compilación falle si no se
    # vuelve a generar en vez de salir con el logo de ArtCraft.
    a.borrar("docs/brand/*.png")
    a.borrar("assets/app-icon/*.png")
    a.borrar("assets/app-icon/*.ico")
    a.borrar("assets/app-icon/*.icns")
    a.borrar("assets/app-icon/*.svg")
    a.borrar("assets/app-icon/hicolor/**/*")
    a.borrar("packaging/macos/dmg/background.tiff")
    a.borrar("packaging/macos/dmg/dmg-layout.DS_Store")


def revisar(a):
    """Lo que no debe quedar en el código que se compila."""
    prohibido = {
        # Solo queda en el crédito «based on ArtCraft Launcher» de los avisos de copyright.
        "ArtCraft Launcher": ("apps/artcraft-launcher/build.rs", "packaging/macos/Info.plist.in"),
        # icons.sh lo usa solo como nombre de archivo de los íconos, que se conserva.
        '"ai.storyteller.artcraft-launcher"': ("packaging/icons.sh",),
        '"storytold/craft-launcher"': (),
        "github.com/storytold/craft-launcher/": (),
        "getartcraft.com/apps\"": (),
        # El editor de las apps sí se queda: es como el launcher las reconoce instaladas.
        "Learning Machines LLC": ("crates/native/src/detect.rs",),
    }
    quedan = []
    for rel in a.archivos():
        if rel.endswith("/tests.rs") or "/tests/" in rel:
            continue
        texto = a.leer(rel)
        if rel.endswith(".rs"):
            # Sin el módulo de pruebas ni los comentarios: ahí el original puede citar su propio
            # repositorio o identificador como ejemplo.
            texto = re.split(r"\n#\[cfg\(test\)\]\s*\n\s*(?:pub(?:\(crate\))? )?mod \w+", texto)[0]
            texto = "\n".join(l for l in texto.split("\n") if not l.strip().startswith("//"))
        for viejo, permitido in prohibido.items():
            if viejo in texto and rel not in permitido:
                quedan.append(f"{rel}: {viejo!r} ×{texto.count(viejo)}")
    # Lo que decide de dónde se actualiza el launcher tiene que apuntar a este repositorio.
    actualiza = {
        "crates/core/src/catalog.rs": f'pub const LAUNCHER_REPO: &str = "{REPO}";',
        f"{LIBS}/crates/update/src/suite.rs": f'..App::new("{ID}", "{NOMBRE}", "Installs and updates the Craft App Suite", "{REPO}")',
        "Cargo.toml": 'craft-update = { path = "',
    }
    for rel, debe in actualiza.items():
        if debe not in a.leer(rel):
            quedan.append(f"{rel}: falta {debe!r}: Spicy Suite se actualizaría desde otro lugar")
    if '"storytold/craft-launcher"' in a.leer(f"{LIBS}/crates/update/src/suite.rs"):
        quedan.append(f"{LIBS}/crates/update/src/suite.rs: el launcher sigue apuntando a storytold/craft-launcher")
    return quedan


def iconos(a):
    """Después de packaging/icons.sh: los empaquetadores buscan los íconos con el nombre nuevo."""
    for ext in ("ico", "icns"):
        origen = a.ruta(f"assets/app-icon/artcraft-launcher.{ext}")
        if not origen.is_file():
            raise ReglaRota(f"falta {origen.name}: ¿corrió packaging/icons.sh?")
        shutil.copyfile(origen, a.ruta(f"assets/app-icon/{ID}.{ext}"))
    for rel in ("docs/brand/artcraft-mark-64.png", "docs/brand/artcraft-mark-black-44.png", "assets/app-icon/hicolor/256x256/apps/ai.storyteller.artcraft-launcher.png"):
        if not a.ruta(rel).is_file():
            raise ReglaRota(f"falta {rel}: ¿corrió packaging/icons.sh?")


def main(args):
    if not args or args[0].startswith("-"):
        print(__doc__)
        return 2
    try:
        a = Arbol(args[0])
        if "--iconos" in args[1:]:
            iconos(a)
            print("íconos listos")
            return 0
        for paso in (nombres, catalogo, identidad, biblioteca, interfaz, windows, macos, pruebas, activos):
            paso(a)
        quedan = revisar(a)
    except ReglaRota as e:
        print(f"error: {e}", file=sys.stderr)
        print("El original cambió una parte que la marca modifica: actualice la regla en marca/aplicar.py.", file=sys.stderr)
        return 1
    if quedan:
        print("error: quedan textos del original que la marca debía cambiar:", file=sys.stderr)
        for q in quedan:
            print(f"  {q}", file=sys.stderr)
        return 1
    print(f"marca aplicada: {a.hechos} cambios")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Compila la plantilla de la app Android (app/android/plantilla.apk).

Solo hace falta al cambiar el código de la app (MainActivity.java, el manifiesto o los recursos): el servidor de
cada asociación genera después su propia APK a partir de esta plantilla, con su nombre, icono, color y dirección,
y la firma con su clave (app/android.py). La plantilla se guarda SIN firmar.

Requisitos: Android SDK (build-tools y una plataforma) y un JDK 17+.
Uso:  python android/construir_plantilla.py
      (variables opcionales: ANDROID_HOME, JAVA_HOME)
"""

import glob
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "app", "android", "plantilla.apk")
TARGET_SDK, MIN_SDK = "35", "24"


def find_sdk():
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or \
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk")
    build_tools = sorted(glob.glob(os.path.join(sdk, "build-tools", "*")))
    platforms = sorted(glob.glob(os.path.join(sdk, "platforms", "android-*")),
                       key=lambda p: int(p.rsplit("-", 1)[1]) if p.rsplit("-", 1)[1].isdigit() else 0)
    if not build_tools or not platforms:
        sys.exit(f"No encuentro el Android SDK en {sdk}. Define ANDROID_HOME.")
    return build_tools[-1], os.path.join(platforms[-1], "android.jar")


def find_jdk():
    home = os.environ.get("JAVA_HOME")
    candidates = [home] if home else []
    candidates += sorted(glob.glob(r"C:\Program Files\Java\jdk-*"), reverse=True)
    candidates += sorted(glob.glob("/usr/lib/jvm/*"), reverse=True)
    for c in candidates:
        if c and os.path.exists(os.path.join(c, "bin", "javac" + (".exe" if os.name == "nt" else ""))):
            return c
    sys.exit("No encuentro un JDK (javac). Define JAVA_HOME.")


def run(cmd, env):
    print("  $", " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd)))
    subprocess.run(cmd, check=True, env=env)


def placeholder_icons(res_dir):
    """Iconos de relleno (el servidor los sustituye por los de la asociación)."""
    folder = os.path.join(res_dir, "mipmap-xxxhdpi")
    os.makedirs(folder, exist_ok=True)
    Image.new("RGBA", (192, 192), (15, 61, 62, 255)).save(os.path.join(folder, "ic_launcher.png"))
    Image.new("RGBA", (432, 432), (15, 61, 62, 255)).save(os.path.join(folder, "ic_launcher_bg.png"))
    Image.new("RGBA", (432, 432), (0, 0, 0, 0)).save(os.path.join(folder, "ic_launcher_fg.png"))


def main():
    build_tools, android_jar = find_sdk()
    jdk = find_jdk()
    exe = ".exe" if os.name == "nt" else ""
    bat = ".bat" if os.name == "nt" else ""
    aapt2 = os.path.join(build_tools, "aapt2" + exe)
    d8 = os.path.join(build_tools, "d8" + bat)
    env = dict(os.environ, JAVA_HOME=jdk, PATH=os.path.join(jdk, "bin") + os.pathsep + os.environ["PATH"])
    print(f"SDK: {build_tools}\nPlataforma: {android_jar}\nJDK: {jdk}")

    with tempfile.TemporaryDirectory() as tmp:
        res = os.path.join(tmp, "res")
        shutil.copytree(os.path.join(HERE, "res"), res)
        placeholder_icons(res)
        flat = os.path.join(tmp, "res.zip")
        run([aapt2, "compile", "--dir", res, "-o", flat], env)
        base = os.path.join(tmp, "base.apk")
        run([aapt2, "link", "-I", android_jar, "--manifest", os.path.join(HERE, "AndroidManifest.xml"),
             "-A", os.path.join(HERE, "assets"), "--min-sdk-version", MIN_SDK, "--target-sdk-version", TARGET_SDK,
             "--no-auto-version", "-o", base, flat], env)

        classes = os.path.join(tmp, "classes")
        sources = glob.glob(os.path.join(HERE, "src", "**", "*.java"), recursive=True)
        run([os.path.join(jdk, "bin", "javac" + exe), "--release", "17",
             "-classpath", android_jar, "-Xlint:-options", "-encoding", "UTF-8", "-d", classes] + sources, env)
        dex_dir = os.path.join(tmp, "dex")
        os.makedirs(dex_dir)
        class_files = glob.glob(os.path.join(classes, "**", "*.class"), recursive=True)
        run([d8, "--release", "--min-api", MIN_SDK, "--lib", android_jar, "--output", dex_dir] + class_files, env)

        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with zipfile.ZipFile(base) as src, zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                dst.writestr(item, src.read(item.filename))
            dst.write(os.path.join(dex_dir, "classes.dex"), "classes.dex")
    print(f"Plantilla creada: {os.path.abspath(OUT)} ({os.path.getsize(OUT) // 1024} KB)")


if __name__ == "__main__":
    main()

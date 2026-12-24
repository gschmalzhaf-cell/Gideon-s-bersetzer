"""Strukturprüfung für erzeugte EPUB-Dateien.

Zweistufig ohne harte Java-Abhängigkeit:
1. eigene, leichtgewichtige Prüfung (ZIP, container.xml, OPF, Manifest/Spine,
   nav/NCX, dc:language, XML-Wohlgeformtheit aller XHTML/XML-Dateien)
2. optional echtes `epubcheck`, falls Java + das epubcheck-Paket verfügbar sind
   (im Installer zu groß, daher extern/optional)
"""

from __future__ import annotations

import posixpath
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class EpubCheckResult:
    path: Path
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)

    def summary_line(self) -> str:
        if self.ok and not self.warnings:
            return f"EPUB-Prüfung OK: {self.path.name}"
        sev = "FEHLER" if self.errors else "WARNUNG"
        return f"EPUB-Prüfung {sev}: {self.path.name} ({len(self.errors)} Fehler, {len(self.warnings)} Warnungen)"


def _opf_path(zf: zipfile.ZipFile) -> str | None:
    try:
        container = zf.read("META-INF/container.xml").decode("utf-8")
    except KeyError:
        return None
    try:
        root = ET.fromstring(container)
    except ET.ParseError:
        return None
    for el in root.iter():
        if el.tag.endswith("}rootfile") or el.tag == "rootfile":
            fp = el.get("full-path")
            if fp:
                return fp
    return None


def check_epub(path: str | Path, run_epubcheck: bool = True) -> EpubCheckResult:
    """Prüft eine EPUB-Datei strukturell. ok=True bei keinen Fehlern."""
    path = Path(path)
    res = EpubCheckResult(path=path, ok=True)

    def err(msg: str) -> None:
        res.errors.append(msg)
        res.ok = False

    def warn(msg: str) -> None:
        res.warnings.append(msg)

    if not path.is_file():
        err(f"Datei nicht gefunden: {path}")
        return res
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        err("Keine gültige ZIP-Datei (EPUB ist ein ZIP).")
        return res
    with zf:
        names = set(zf.namelist())
        if "META-INF/container.xml" not in names:
            err("META-INF/container.xml fehlt.")
            return res
        opf = _opf_path(zf)
        if not opf or opf not in names:
            err(f"container.xml zeigt auf fehlende OPF-Datei: {opf!r}")
            return res
        res.details.append(f"OPF: {opf}")
        try:
            opf_root = ET.fromstring(zf.read(opf))
        except ET.ParseError as exc:
            err(f"OPF ist kein wohlgeformtes XML: {exc}")
            return res

        # dc:language
        lang = None
        for el in opf_root.iter():
            if el.tag.endswith("}language"):
                lang = (el.text or "").strip()
        if not lang:
            warn("dc:language fehlt in den Metadaten.")
        else:
            res.details.append(f"dc:language: {lang}")

        # Manifest-IDs und vorhandene Dateien
        manifest_ids: set[str] = set()
        manifest_hrefs: dict[str, str] = {}
        for el in opf_root.iter():
            tag = el.tag.split("}")[-1]
            if tag == "item":
                iid = el.get("id")
                href = el.get("href")
                if iid:
                    manifest_ids.add(iid)
                if iid and href:
                    manifest_hrefs[iid] = href
        base = posixpath.dirname(opf)
        missing = []
        for iid, href in manifest_hrefs.items():
            full = posixpath.normpath(f"{base}/{href}") if base else posixpath.normpath(href)
            if full not in names and href not in names:
                missing.append(f"{iid} -> {href}")
        for m in missing:
            err(f"Manifest-Datei fehlt im ZIP: {m}")

        # Spine-Verweise
        spine_ids = []
        for el in opf_root.iter():
            if el.tag.split("}")[-1] == "itemref":
                spine_ids.append(el.get("idref"))
        for sid in spine_ids:
            if sid and sid not in manifest_ids:
                err(f"Spine verweist auf unbekannte Manifest-ID: {sid!r}")

        # nav + NCX (EPUB3 + Fallback)
        if not any(n.endswith("nav.xhtml") for n in names):
            warn("Kein nav.xhtml (EPUB3-Navigation) gefunden.")
        if not any(n.endswith(".ncx") for n in names):
            warn("Kein toc.ncx (NCX-Fallback für ältere Reader) gefunden.")

        # XML-Wohlgeformtheit aller XHTML/XML/OPF/NCX
        for n in sorted(names):
            if n.endswith((".xhtml", ".xml", ".opf", ".ncx")):
                try:
                    ET.fromstring(zf.read(n))
                except ET.ParseError as exc:
                    err(f"{n} ist kein wohlgeformtes XML: {exc}")

    # optional: echtes epubcheck, falls Java + Paket vorhanden
    if run_epubcheck and shutil.which("java"):
        try:
            import epubcheck  # optional, braucht Java

            proc = subprocess.run(
                ["java", "-jar", _epubcheck_jar(epubcheck), str(path)],
                capture_output=True, text=True, timeout=120,
            )
            if proc.returncode != 0:
                for line in (proc.stdout + proc.stderr).splitlines():
                    if "ERROR" in line.upper():
                        err(f"epubcheck: {line.strip()}")
                    elif "WARN" in line.upper():
                        warn(f"epubcheck: {line.strip()}")
            else:
                res.details.append("epubcheck (Java) ohne Befund.")
        except Exception:
            pass  # optional – eigene Prüfung oben ist maßgeblich
    return res


def _epubcheck_jar(pkg) -> str:
    """Ermittelt das epubcheck-JAR aus dem Python-Paket (best effort)."""
    base = Path(pkg.__file__).parent
    for cand in base.rglob("*.jar"):
        return str(cand)
    return "epubcheck.jar"


def latest_epub_in(dir_path: str | Path) -> Path | None:
    """Neueste .epub-Datei in einem Verzeichnis (für den Report)."""
    d = Path(dir_path)
    if not d.is_dir():
        return None
    epubs = sorted(d.glob("*.epub"), key=lambda p: p.stat().st_mtime, reverse=True)
    return epubs[0] if epubs else None

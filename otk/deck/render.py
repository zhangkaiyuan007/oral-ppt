"""deck.pptx -> deck.pdf + pages/p-NN.png, via OnlyOffice x2t (preferred) or LibreOffice soffice."""
import os
from pathlib import Path
import shutil
import subprocess

from . import paths

FONTS = Path(os.environ.get("OTK_X2T_FONTS", Path.home() / ".local/share/onlyoffice/desktopeditors/data/fonts"))
PAGE_W = 1280            # px; otk.measure rescales to 640 px anyway

X2T_CANDIDATES = (
    "/opt/onlyoffice/desktopeditors/converter/x2t",
    "/snap/onlyoffice-desktopeditors/current/opt/onlyoffice/desktopeditors/converter/x2t",
    "/var/lib/flatpak/app/org.onlyoffice.desktopeditors/current/active/files/bin/desktopeditors/converter/x2t",
    "/Applications/ONLYOFFICE.app/Contents/MacOS/x2t",
    "/Applications/ONLYOFFICE.app/Contents/Resources/converter/x2t",
)

SOFFICE_CANDIDATES = (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)

PARAMS = """<?xml version="1.0" encoding="utf-8"?>
<TaskQueueDataConvert xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <m_sFileFrom>{src}</m_sFileFrom>
  <m_sFileTo>{dst}</m_sFileTo>
  <m_nFormatTo>513</m_nFormatTo>
  <m_sTempDir>{tmp}</m_sTempDir>{font_block}
  <m_bIsNoBase64>true</m_bIsNoBase64>
</TaskQueueDataConvert>
"""


def _find_x2t() -> Path | None:
    if os.environ.get("OTK_RENDERER", "").lower() in ("soffice", "libreoffice"):
        return None
    env = os.environ.get("OTK_X2T")
    if env:
        p = Path(env)
        return p if p.exists() else None
    found = shutil.which("x2t")
    if found:
        return Path(found)
    for c in X2T_CANDIDATES:
        p = Path(c)
        if p.exists():
            return p
    return None


def _find_soffice() -> Path | None:
    env = os.environ.get("OTK_SOFFICE")
    if env:
        p = Path(env)
        return p if p.exists() else None
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return Path(found)
    for c in SOFFICE_CANDIDATES:
        p = Path(c)
        if p.exists():
            return p
    return None


def _x2t(x2t: Path, src: Path, dst: Path, tmp: Path) -> None:
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    font_block = ""
    if (FONTS / "AllFonts.js").exists():
        font_block = f"\n  <m_sFontDir>{FONTS}</m_sFontDir>\n  <m_sAllFontsPath>{FONTS}/AllFonts.js</m_sAllFontsPath>"
    params = tmp / "params.xml"
    params.write_text(PARAMS.format(src=src, dst=dst, tmp=tmp, font_block=font_block))
    dst.unlink(missing_ok=True)
    r = subprocess.run([str(x2t), str(params)], cwd=x2t.parent, env={**os.environ, "TMPDIR": str(tmp)},
                       capture_output=True, text=True, timeout=600)
    if not dst.exists():
        raise SystemExit(f"x2t produced no pdf from {src.name} (exit {r.returncode}): {(r.stdout + r.stderr)[-800:]}")


def _soffice(soffice: Path, src: Path, dst: Path, tmp: Path) -> None:
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    profile = (tmp / "lo_profile").resolve().as_uri()
    dst.unlink(missing_ok=True)
    r = subprocess.run(
        [str(soffice), "--headless", f"-env:UserInstallation={profile}",
         "--convert-to", "pdf", "--outdir", str(tmp), str(src)],
        capture_output=True, text=True, timeout=600,
    )
    out = tmp / f"{src.stem}.pdf"
    if not out.exists():
        raise SystemExit(f"soffice produced no pdf from {src.name} (exit {r.returncode}): {(r.stdout + r.stderr)[-800:]}")
    shutil.move(str(out), str(dst))


def _convert_pptx(src: Path, dst: Path, tmp: Path) -> None:
    x2t = _find_x2t()
    if x2t is not None:
        _x2t(x2t, src, dst, tmp)
        return
    soffice = _find_soffice()
    if soffice is not None:
        _soffice(soffice, src, dst, tmp)
        return
    raise SystemExit(
        "No PPTX-to-PDF renderer found. Install OnlyOffice Desktop Editors (x2t, set OTK_X2T if non-standard) "
        "or LibreOffice (soffice, set OTK_SOFFICE if non-standard)."
    )


def render(talk_dir) -> list[Path]:
    """deck.pptx -> deck.pdf + pages/; .build/measure.pptx (the deck with the words of pasted paper
    figures behind them) -> .build/measure.pdf, the text layer the gate measures."""
    if not shutil.which("pdftoppm"):
        raise SystemExit("pdftoppm not found. Install poppler-utils (Linux) or poppler (macOS Homebrew).")
    p = paths(talk_dir)
    _convert_pptx(p["pptx"], p["pdf"], p["work"] / "x2t")
    mp = p["work"] / "measure.pptx"
    if mp.exists() and mp.stat().st_mtime >= p["pptx"].stat().st_mtime - 60:
        _convert_pptx(mp, p["work"] / "measure.pdf", p["work"] / "x2t-m")
    shutil.rmtree(p["pages"], ignore_errors=True)
    p["pages"].mkdir()
    subprocess.run(["pdftoppm", "-png", "-scale-to-x", str(PAGE_W), "-scale-to-y", "-1", str(p["pdf"]), str(p["pages"] / "p")], check=True)
    out = []
    for f in list(p["pages"].glob("p-*.png")):          # pdftoppm pads to the page count's width: make it NN
        g = f.with_name(f"p-{int(f.stem.split('-')[1]):02d}.png")
        f.rename(g)
        out.append(g)
    return sorted(out)

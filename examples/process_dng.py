"""Sviluppa una cartella di DNG in JPEG uniformi, pronti per COLMAP e gsplat.

COLMAP e gsplat non lavorano sui file raw: vanno prima "sviluppati".
Tutte le foto vengono sviluppate con le STESSE impostazioni (bilanciamento del
bianco e luminosita' fissi, niente regolazioni automatiche per singola foto),
cosi' i colori restano coerenti tra uno scatto e l'altro.
Nei JPEG vengono copiati marca, modello e focale dell'EXIF, da cui COLMAP
ricava la focale iniziale della camera.

Orientamento: tutte le foto escono VERTICALI, anche quelle scattate in
orizzontale. A tutte viene applicata la stessa rotazione rispetto al sensore,
quella delle foto gia' verticali: cosi' le immagini hanno tutte la stessa
risoluzione e condividono davvero gli stessi parametri della camera
(single_camera 1 in COLMAP). Le foto orizzontali risultano quindi girate di
90 gradi, e quelle scattate col telefono capovolto risultano sottosopra:
a COLMAP e gsplat non importa.

Installazione (una volta, nell'ambiente gsplat):
    pip install rawpy exifread pillow

Uso:
    python sviluppa_dng.py "C:\\...\\progetto\\raw"
        -> scrive i JPEG in "C:\\...\\progetto\\images"
    python sviluppa_dng.py "C:\\...\\raw" "C:\\...\\images" --luminosita 1.5
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

import exifread
import rawpy
from PIL import Image, TiffImagePlugin


def leggi_exif(path: Path) -> dict:
    """Legge dal DNG i campi che servono a COLMAP."""
    with open(path, "rb") as f:
        tags = exifread.process_file(f, details=False)

    def valore(nome):
        # Alcuni DNG (es. quelli scritti da Android) tengono la focale nell'IFD
        # principale invece che nel blocco EXIF: cerco in entrambi.
        tag = tags.get(f"EXIF {nome}") or tags.get(f"Image {nome}")
        if tag is None or not tag.values:
            return None
        v = tag.values[0] if isinstance(tag.values, list) else tag.values
        return float(v.num) / float(v.den) if hasattr(v, "num") else v

    return {
        "make": str(tags["Image Make"]).strip() if "Image Make" in tags else None,
        "model": str(tags["Image Model"]).strip() if "Image Model" in tags else None,
        "focal_mm": valore("FocalLength"),
        "focal_35mm": valore("FocalLengthIn35mmFilm"),
    }


def crea_exif(info: dict) -> Image.Exif:
    """EXIF minimo per il JPEG: marca, modello, focale. Niente Orientation:
    i pixel escono gia' ruotati da rawpy."""
    exif = Image.Exif()
    if info["make"]:
        exif[0x010F] = info["make"]
    if info["model"]:
        exif[0x0110] = info["model"]
    exif_ifd = exif.get_ifd(0x8769)
    if info["focal_mm"]:
        exif_ifd[0x920A] = TiffImagePlugin.IFDRational(round(info["focal_mm"] * 1000), 1000)
    if info["focal_35mm"]:
        exif_ifd[0xA405] = int(round(info["focal_35mm"]))
    return exif


def scegli_rotazione(files: list) -> tuple:
    """Sceglie UNA rotazione sensore -> immagine, uguale per tutte le foto, che
    dia immagini verticali. Codici LibRaw: 0 nessuna, 3 = 180 gradi,
    5 = 90 gradi antiorario, 6 = 90 gradi orario.

    Restituisce (rotazione scelta, rotazione registrata in ciascun file)."""
    flips = []
    sensore_verticale = False
    for path in files:
        with rawpy.imread(str(path)) as raw:
            flips.append(raw.sizes.flip)
            sensore_verticale = raw.sizes.height > raw.sizes.width
    # Rotazioni che danno un'immagine verticale, a seconda del sensore.
    verticali = (0, 3) if sensore_verticale else (6, 5)
    # Uso quella delle foto gia' verticali (la piu' frequente), cosi' quelle restano dritte.
    conteggio = Counter(f for f in flips if f in verticali)
    scelta = conteggio.most_common(1)[0][0] if conteggio else verticali[0]
    return scelta, verticali, flips


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cartella_dng", type=Path, help="cartella con i file .dng")
    parser.add_argument("cartella_jpg", type=Path, nargs="?", help="destinazione (default: 'images' accanto alla cartella dei DNG)")
    parser.add_argument("--luminosita", type=float, default=1.0, help="moltiplicatore fisso di luminosita', uguale per tutte le foto (default 1.0)")
    parser.add_argument("--focale35", type=float, help="focale equivalente 35 mm, se il DNG non la contiene (la trovi nelle specifiche del telefono)")
    parser.add_argument("--qualita", type=int, default=95, help="qualita' JPEG (default 95)")
    args = parser.parse_args()

    src = args.cartella_dng.resolve()
    dst = (args.cartella_jpg or src.parent / "images").resolve()
    files = sorted(p for p in src.iterdir() if p.suffix.lower() == ".dng")
    if not files:
        sys.exit(f"Nessun file .dng in {src}")
    if dst == src:
        sys.exit("La cartella di destinazione deve essere diversa da quella dei DNG.")
    dst.mkdir(parents=True, exist_ok=True)

    # Bilanciamento del bianco: quello registrato nel primo scatto, applicato a tutti.
    with rawpy.imread(str(files[0])) as raw:
        wb = list(raw.camera_whitebalance)
    if wb[3] == 0:  # secondo verde non indicato: uguale al primo
        wb[3] = wb[1]
    if not any(wb):
        wb = None
        print("Attenzione: il DNG non contiene il bilanciamento del bianco, uso quello di default.")
    else:
        print(f"Bilanciamento del bianco fisso (dal primo scatto): {[round(x, 3) for x in wb]}")

    def exif_con_override(path: Path) -> dict:
        info = leggi_exif(path)
        if args.focale35:
            info["focal_35mm"] = args.focale35
        return info

    rotazione, verticali, flips = scegli_rotazione(files)
    n_orizzontali = sum(1 for f in flips if f not in verticali)
    n_capovolte = sum(1 for f in flips if f in verticali and f != rotazione)

    info0 = exif_con_override(files[0])
    sizes = set()
    for i, path in enumerate(files, 1):
        with rawpy.imread(str(path)) as raw:
            rgb = raw.postprocess(
                user_wb=wb,
                use_camera_wb=False,
                use_auto_wb=False,
                no_auto_bright=True,  # niente esposizione automatica per singola foto
                bright=args.luminosita,
                output_color=rawpy.ColorSpace.sRGB,
                output_bps=8,
                user_flip=rotazione,  # stessa rotazione per tutte: immagini verticali
            )
        img = Image.fromarray(rgb)
        sizes.add(img.size)
        out = dst / (path.stem + ".jpg")
        img.save(out, quality=args.qualita, exif=crea_exif(exif_con_override(path)))
        nota = " (era orizzontale)" if flips[i - 1] not in verticali else ""
        print(f"[{i}/{len(files)}] {path.name} -> {out.name} ({img.width}x{img.height}){nota}")

    print(f"\nFatto: {len(files)} JPEG verticali in {dst}")
    if n_orizzontali:
        print(f"Foto orizzontali ruotate in verticale: {n_orizzontali}")
    if n_capovolte:
        print(f"Foto scattate col telefono capovolto, ora sottosopra (per COLMAP e gsplat va bene): {n_capovolte}")
    if len(sizes) > 1:
        print(
            f"Attenzione: risoluzioni diverse {sorted(sizes)}. Con single_camera 1 servono foto "
            "tutte uguali (stesso orientamento): separale o rifai gli scatti."
        )

    # Focale in pixel, calcolata come fa COLMAP dall'EXIF.
    w, h = next(iter(sizes))
    if info0["focal_35mm"]:
        f_px = info0["focal_35mm"] / 43.27 * (w * w + h * h) ** 0.5
        print(
            f"\nFocale dall'EXIF: {info0['focal_mm'] or '?'} mm, equivalente 35 mm {info0['focal_35mm']:.0f} mm"
            f" -> circa {f_px:.0f} px. COLMAP la leggera' dai JPEG da solo."
        )
        print("Se preferisci fissarla a mano nello script COLMAP:")
        print(f'set "CAMERA_PARAMS=--ImageReader.camera_params "{f_px:.0f},{f_px:.0f},{w / 2:.0f},{h / 2:.0f},0,0,0,0""')
    else:
        print(
            "\nNel DNG non c'e' la focale equivalente 35 mm, quindi COLMAP non avra' una focale iniziale."
            " Cerca la focale equivalente della fotocamera usata nelle specifiche del telefono"
            " e rilancia con --focale35 (es. --focale35 25)."
        )


if __name__ == "__main__":
    main()

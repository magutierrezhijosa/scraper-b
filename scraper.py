#!/usr/bin/env python3
"""
Berlin GAA Scraper
==================
Extrae metadatos de informes del mercado inmobiliario de Berlín desde
el sitio del Gutachterausschuss für Grundstückswerte in Berlin.

Salida: berlin_immobilienmarktberichte.csv
"""

import csv
import re
import sys
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.berlin.de"

# ── Páginas principales con descargas directas ──────────────────────────
MAIN_PAGES = [
    ("/gutachterausschuss/marktinformationen/marktanalyse/artikel.175633.php",
     "Immobilienmarktbericht"),
    ("/gutachterausschuss/marktinformationen/marktanalyse/artikel.168624.php",
     "Ad hoc Marktreport"),
    ("/gutachterausschuss/marktinformationen/marktanalyse/artikel.174968.php",
     "Umsatzzahlen"),
    ("/gutachterausschuss/marktinformationen/marktanalyse/artikel.174813.php",
     "Spezielle Teilmärkte"),
]

ARCHIVE_PATH = "/gutachterausschuss/archiv/"

# Secciones del archivo de las que extraer enlaces históricos
#   id_del_heading -> categoría a asignar
ARCHIVE_SECTIONS = {
    "adhoc":                 "Ad hoc Marktreport",
    "Immobilienmarktbericht": "Immobilienmarktbericht",
}


# ── Funciones auxiliares ───────────────────────────────────────────────

def fetch_soup(url: str) -> BeautifulSoup | None:
    """Fetch una URL y devuelve un objeto BeautifulSoup."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; BerlinGAA-Scraper/1.0)"}
    try:
        resp = requests.get(url, headers=headers, timeout=30)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "html.parser")
    except requests.RequestException as e:
        print(f"  [ERROR] {e}", file=sys.stderr)
        return None


def parse_downloads(soup: BeautifulSoup, category: str) -> list[dict]:
    """
    Extrae todos los ítems de descarga de una página.

    Estructura HTML esperada:
      <li class="modul-download">
        <strong class="title">Título</strong>
        <p class="caption">PDF-Dokument (X.X MB) - Stand: DD.MM.YYYY</p>
        <a class="link--download" href="/ruta/al.pdf">Download</a>
      </li>
    """
    items = []
    for li in soup.select("li.modul-download"):
        title_el = li.select_one("strong.title")
        caption_el = li.select_one("p.caption")
        link_el = li.select_one("a.link--download")

        if not title_el or not link_el:
            continue

        title = title_el.get_text(strip=True)
        pdf_url = urljoin(BASE_URL, link_el.get("href", ""))
        caption = caption_el.get_text(strip=True) if caption_el else ""

        # Fecha: "Stand: DD.MM.YYYY"
        date_match = re.search(r"Stand:\s*(\d{2}\.\d{2}\.\d{4})", caption)
        date = date_match.group(1) if date_match else ""

        # Tamaño
        size_match = re.search(r"([\d,.]+\s*(?:MB|kB))", caption)
        size = size_match.group(1) if size_match else ""

        # Año: priorizar el de la fecha, fallback al título
        year = ""
        if date:
            year = date.split(".")[-1]  # "11.08.2025" -> "2025"
        else:
            ym = re.search(r"(19\d{2}|20\d{2})", title)
            if ym:
                year = ym.group(1)

        items.append({
            "título":            title,
            "categoría":         category,
            "año":               year,
            "fecha_publicación": date,
            "tamaño":            size,
            "url_pdf":           pdf_url,
        })

    return items


def get_archive_links(soup: BeautifulSoup) -> dict[str, list[tuple[str, str]]]:
    """
    Recorre las secciones del archivo y extrae los enlaces a páginas
    históricas, agrupados por categoría.

    Devuelve: { categoria: [(url, etiqueta), ...], ... }
    """
    archive_links: dict[str, list[tuple[str, str]]] = {}

    for section_id, category in ARCHIVE_SECTIONS.items():
        heading = soup.find("h2", id=section_id)
        if not heading:
            print(f"  [WARN] No se encontró sección '{section_id}' en el archivo")
            continue

        section = heading.find_parent("section", class_="modul-text_bild")
        if not section:
            print(f"  [WARN] No se encontró section padre para '{section_id}'")
            continue

        links = []
        for a in section.select("a[href*='artikel.']"):
            href = a.get("href")
            text = a.get_text(strip=True)
            if href and text:
                links.append((urljoin(BASE_URL, href), text))

        if links:
            archive_links[category] = links
            print(f"  -> {len(links)} paginas historicas en '{category}'")

    return archive_links


# ── MAIN ────────────────────────────────────────────────────────────────

def main():
    all_items: list[dict] = []
    seen_urls: set[str] = set()

    # ── Paso 1: Páginas principales ─────────────────────────────────────
    print("=== 1. Scrapeando paginas principales ===\n")
    for path, category in MAIN_PAGES:
        url = urljoin(BASE_URL, path)
        print(f"  [{category}]")
        print(f"    {url}")
        soup = fetch_soup(url)
        if soup:
            items = parse_downloads(soup, category)
            for item in items:
                if item["url_pdf"] not in seen_urls:
                    seen_urls.add(item["url_pdf"])
                    all_items.append(item)
            print(f"    [OK] {len(items)} documentos encontrados\n")
        time.sleep(0.5)

    # ── Paso 2: Archivo (enlaces históricos) ────────────────────────────
    print("=== 2. Procesando archivo ===\n")
    archive_url = urljoin(BASE_URL, ARCHIVE_PATH)
    soup = fetch_soup(archive_url)
    if soup:
        archive_links = get_archive_links(soup)

        for category, links in archive_links.items():
            print(f"\n  [{category} - histórico]")
            for hist_url, label in links:
                print(f"    {label}")
                print(f"      {hist_url}")
                hist_soup = fetch_soup(hist_url)
                if hist_soup:
                    items = parse_downloads(hist_soup, category)
                    for item in items:
                        if item["url_pdf"] not in seen_urls:
                            seen_urls.add(item["url_pdf"])
                            all_items.append(item)
                    print(f"      [OK] {len(items)} documentos encontrados")
                time.sleep(0.5)
    else:
        print("  [ERROR] No se pudo obtener la página de archivo")

    # ── Paso 3: Escribir CSV ────────────────────────────────────────────
    output_file = "berlin_immobilienmarktberichte.csv"
    fieldnames = [
        "título", "categoría", "año",
        "fecha_publicación", "tamaño", "url_pdf",
    ]

    # Ordenar: año descendente, luego categoría
    all_items.sort(key=lambda x: (x["año"] or "0"), reverse=True)

    with open(output_file, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_items)

    print(f"\n{'=' * 50}")
    print(f"  COMPLETADO: {len(all_items)} documentos en {output_file}")
    print(f"{'=' * 50}")


if __name__ == "__main__":
    main()

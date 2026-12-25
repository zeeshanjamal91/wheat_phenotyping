#!/usr/bin/env python3
"""Step 1.1: Inspect remote dataset trees, metadata, sizes, and licenses.

Performs metadata-only API/HTTP requests (no bulk dataset downloads) and saves
raw listings under manifests/remote_listings/.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "manifests" / "remote_listings"
OUT_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "wheat-phenotyping-audit/1.0 (metadata-only research audit)",
    "Accept": "application/json, text/plain, */*",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_json(name: str, data: Any) -> Path:
    path = OUT_DIR / f"{name}.json"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def save_text(name: str, text: str) -> Path:
    path = OUT_DIR / name
    path.write_text(text, encoding="utf-8")
    return path


def fetch_json(client: httpx.Client, url: str) -> tuple[Any, dict[str, Any]]:
    resp = client.get(url, follow_redirects=True)
    meta = {
        "url": url,
        "final_url": str(resp.url),
        "status_code": resp.status_code,
        "fetched_at_utc": utc_now(),
    }
    resp.raise_for_status()
    return resp.json(), meta


def fetch_text(client: httpx.Client, url: str) -> tuple[str, dict[str, Any]]:
    resp = client.get(url, follow_redirects=True)
    meta = {
        "url": url,
        "final_url": str(resp.url),
        "status_code": resp.status_code,
        "fetched_at_utc": utc_now(),
    }
    resp.raise_for_status()
    return resp.text, meta


def inspect_hf_fip1(client: httpx.Client, summary: dict[str, Any]) -> None:
    print("[HF] Inspecting mikeboss/FIP1 ...")
    try:
        ds_info, meta = fetch_json(client, "https://huggingface.co/api/datasets/mikeboss/FIP1")
        save_json("hf_fip1_dataset_info", {"meta": meta, "data": ds_info})
        summary["hf_fip1"] = {
            "status": "ok",
            "cardData": ds_info.get("cardData"),
            "lastModified": ds_info.get("lastModified"),
            "sha": ds_info.get("sha"),
            "tags": ds_info.get("tags"),
            "sibling_count": len(ds_info.get("siblings", [])),
        }
    except Exception as exc:
        summary["hf_fip1"] = {"status": "error", "error": repr(exc)}
        print(f"  ERROR info: {exc}")

    # Paginate tree listing with sizes
    try:
        tree_items: list[dict[str, Any]] = []
        url: str | None = "https://huggingface.co/api/datasets/mikeboss/FIP1/tree/main?recursive=true"
        pages = 0
        while url and pages < 200:
            resp = client.get(url, follow_redirects=True)
            resp.raise_for_status()
            batch = resp.json()
            if isinstance(batch, list):
                tree_items.extend(batch)
            pages += 1
            link = resp.headers.get("link", "")
            next_url = None
            if 'rel="next"' in link:
                for part in link.split(","):
                    if 'rel="next"' in part:
                        next_url = part.split(";")[0].strip().strip("<>")
                        break
            url = next_url
        save_json(
            "hf_fip1_tree",
            {
                "fetched_at_utc": utc_now(),
                "pages": pages,
                "item_count": len(tree_items),
                "items": tree_items,
            },
        )
        total_bytes = sum(int(x.get("size") or 0) for x in tree_items if x.get("type") == "file")
        summary.setdefault("hf_fip1", {})["tree_files"] = sum(
            1 for x in tree_items if x.get("type") == "file"
        )
        summary["hf_fip1"]["tree_total_bytes"] = total_bytes
        summary["hf_fip1"]["tree_pages"] = pages
        print(f"  HF tree: {len(tree_items)} entries ({total_bytes / 1e9:.2f} GB) across {pages} page(s)")
    except Exception as exc:
        summary.setdefault("hf_fip1", {})["tree_error"] = repr(exc)
        print(f"  ERROR tree: {exc}")

    try:
        readme, meta = fetch_text(client, "https://huggingface.co/datasets/mikeboss/FIP1/raw/main/README.md")
        save_text("hf_fip1_README.md", readme)
        summary.setdefault("hf_fip1", {})["readme_bytes"] = len(readme.encode("utf-8"))
        print(f"  HF README: {len(readme)} chars")
    except Exception as exc:
        summary.setdefault("hf_fip1", {})["readme_error"] = repr(exc)
        print(f"  ERROR README: {exc}")


def inspect_eth_and_datacite(client: httpx.Client, summary: dict[str, Any]) -> None:
    print("[ETH] Inspecting DataCite DOI 10.3929/ethz-b-000697773 ...")
    try:
        dc, meta = fetch_json(client, "https://api.datacite.org/dois/10.3929/ethz-b-000697773")
        save_json("datacite_fip1", {"meta": meta, "data": dc})
        attrs = dc.get("data", {}).get("attributes", {})
        summary["eth_datacite"] = {
            "status": "ok",
            "title": attrs.get("titles"),
            "publicationYear": attrs.get("publicationYear"),
            "version": attrs.get("version"),
            "rightsList": attrs.get("rightsList"),
            "url": attrs.get("url"),
            "sizes": attrs.get("sizes"),
            "formats": attrs.get("formats"),
        }
        print(f"  DataCite rights: {attrs.get('rightsList')}")
    except Exception as exc:
        summary["eth_datacite"] = {"status": "error", "error": repr(exc)}
        print(f"  ERROR DataCite: {exc}")

    print("[ETH] Inspecting DSpace item 2c0eef10-3eed-41e2-ab6e-63bfec8af01c ...")
    item_uuid = "2c0eef10-3eed-41e2-ab6e-63bfec8af01c"
    try:
        item, meta = fetch_json(
            client, f"https://www.research-collection.ethz.ch/server/api/core/items/{item_uuid}"
        )
        save_json("eth_dspace_item", {"meta": meta, "data": item})
        md = item.get("metadata", {})
        summary["eth_dspace"] = {
            "status": "ok",
            "name": item.get("name"),
            "dc_rights": md.get("dc.rights"),
            "dc_rights_uri": md.get("dc.rights.uri"),
            "dc_date_issued": md.get("dc.date.issued"),
            "dc_identifier_doi": md.get("dc.identifier.doi"),
            "dc_relation": md.get("dc.relation"),
        }
        # Fetch bundles and bitstreams
        bundles_url = f"https://www.research-collection.ethz.ch/server/api/core/items/{item_uuid}/bundles?size=100"
        bundles, bmeta = fetch_json(client, bundles_url)
        bitstreams_all: list[dict[str, Any]] = []
        for b in bundles.get("_embedded", {}).get("bundles", []):
            bname = b.get("name")
            bs_href = b.get("_links", {}).get("bitstreams", {}).get("href")
            if not bs_href:
                continue
            sep = "&" if "?" in bs_href else "?"
            bs_json, _ = fetch_json(client, f"{bs_href}{sep}size=200")
            for bs in bs_json.get("_embedded", {}).get("bitstreams", []):
                bitstreams_all.append(
                    {
                        "bundle": bname,
                        "name": bs.get("name"),
                        "sizeBytes": bs.get("sizeBytes"),
                        "checkSum": bs.get("checkSum"),
                        "mimeType": (bs.get("metadata") or {}).get("dc.format"),
                        "content_href": bs.get("_links", {}).get("content", {}).get("href"),
                        "description": (bs.get("metadata") or {}).get("dc.description"),
                    }
                )
        save_json(
            "eth_dspace_bitstreams",
            {"meta": bmeta, "bundles": bundles, "bitstreams": bitstreams_all},
        )
        orig_bytes = sum(int(x.get("sizeBytes") or 0) for x in bitstreams_all if x.get("bundle") == "ORIGINAL")
        summary["eth_dspace"]["bitstream_count"] = len(bitstreams_all)
        summary["eth_dspace"]["original_total_bytes"] = orig_bytes
        print(f"  ETH DSpace: {len(bitstreams_all)} bitstreams (ORIGINAL {orig_bytes / 1e9:.2f} GB)")
    except Exception as exc:
        summary["eth_dspace"] = {"status": "error", "error": repr(exc)}
        print(f"  ERROR ETH DSpace: {exc}")


def inspect_papers_and_gitlab(client: httpx.Client, summary: dict[str, Any]) -> None:
    print("[Papers] Inspecting Crossref for FIP 1.0 & GWHD 2021 ...")
    for key, doi in [
        ("fip_paper", "10.1093/gigascience/giaf051"),
        ("gwhd_paper", "10.34133/2021/9846158"),
    ]:
        try:
            data, meta = fetch_json(client, f"https://api.crossref.org/works/{doi}")
            save_json(f"crossref_{key}", {"meta": meta, "data": data})
            msg = data.get("message", {})
            summary[key] = {
                "status": "ok",
                "title": msg.get("title"),
                "published": msg.get("published"),
                "license": msg.get("license"),
                "URL": msg.get("URL"),
            }
            print(f"  {key} licenses: {msg.get('license')}")
        except Exception as exc:
            summary[key] = {"status": "error", "error": repr(exc)}
            print(f"  ERROR {key}: {exc}")

    # Europe PMC search for FIP paper full text XML / PMCID
    try:
        epmc, meta = fetch_json(
            client,
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=DOI:10.1093/gigascience/giaf051&format=json&resultType=core",
        )
        save_json("epmc_fip_paper", {"meta": meta, "data": epmc})
        results = epmc.get("resultList", {}).get("result", [])
        if results:
            r0 = results[0]
            summary["fip_paper"]["pmcid"] = r0.get("pmcid")
            summary["fip_paper"]["license_epmc"] = r0.get("license")
            print(f"  FIP paper PMCID: {r0.get('pmcid')}, EPMC license: {r0.get('license')}")
            if r0.get("pmcid"):
                try:
                    xml, xmeta = fetch_text(
                        client,
                        f"https://www.ebi.ac.uk/europepmc/webservices/rest/{r0['pmcid']}/fullTextXML",
                    )
                    save_text("fip_paper_fulltext.xml", xml)
                    summary["fip_paper"]["fulltext_xml_bytes"] = len(xml.encode("utf-8"))
                    print(f"  FIP paper fullTextXML: {len(xml)} chars")
                except Exception as exc:
                    summary["fip_paper"]["fulltext_xml_error"] = repr(exc)
    except Exception as exc:
        summary.setdefault("fip_paper", {})["epmc_error"] = repr(exc)

    print("[GitLab] Inspecting fip-1.0-dataset ...")
    proj = "crop_phenotyping%2Ffip-1.0-dataset"
    try:
        info, meta = fetch_json(client, f"https://gitlab.ethz.ch/api/v4/projects/{proj}")
        save_json("gitlab_fip1_project", {"meta": meta, "data": info})
        default_branch = info.get("default_branch", "main")
        tree, tmeta = fetch_json(
            client,
            f"https://gitlab.ethz.ch/api/v4/projects/{proj}/repository/tree?recursive=true&per_page=100&ref={default_branch}",
        )
        save_json("gitlab_fip1_tree", {"meta": tmeta, "data": tree})
        summary["gitlab_fip1"] = {
            "status": "ok",
            "default_branch": default_branch,
            "tree_count": len(tree),
            "last_activity_at": info.get("last_activity_at"),
            "visibility": info.get("visibility"),
        }
        for fname in ["README.md", "LICENSE", "LICENSE.md", "LICENSE.txt"]:
            try:
                txt, _ = fetch_text(
                    client,
                    f"https://gitlab.ethz.ch/api/v4/projects/{proj}/repository/files/{fname}/raw?ref={default_branch}",
                )
                save_text(f"gitlab_fip1_{fname}", txt)
                summary["gitlab_fip1"][f"has_{fname}"] = len(txt)
            except httpx.HTTPStatusError as he:
                if he.response.status_code != 404:
                    summary["gitlab_fip1"][f"err_{fname}"] = he.response.status_code
        print(f"  GitLab tree: {len(tree)} entries (branch: {default_branch})")
    except Exception as exc:
        summary["gitlab_fip1"] = {"status": "error", "error": repr(exc)}
        print(f"  ERROR GitLab: {exc}")


def inspect_gwhd_zenodo(client: httpx.Client, summary: dict[str, Any]) -> None:
    print("[Zenodo] Inspecting GWHD 2021 record 5092309 ...")
    try:
        rec, meta = fetch_json(client, "https://zenodo.org/api/records/5092309")
        save_json("zenodo_gwhd_5092309", {"meta": meta, "data": rec})
        files = [
            {
                "key": f.get("key"),
                "size": f.get("size"),
                "checksum": f.get("checksum"),
                "self": (f.get("links") or {}).get("self"),
            }
            for f in rec.get("files", [])
        ]
        summary["gwhd_zenodo"] = {
            "status": "ok",
            "title": rec.get("metadata", {}).get("title"),
            "version": rec.get("metadata", {}).get("version"),
            "doi": rec.get("doi"),
            "license": rec.get("metadata", {}).get("license"),
            "access_right": rec.get("metadata", {}).get("access_right"),
            "files": files,
        }
        print(f"  Zenodo license: {rec.get('metadata', {}).get('license')}, files: {len(files)}")
        for f in files:
            print(f"    - {f['key']}: {f['size']} bytes ({f['size']/1e9:.3f} GB)")
    except Exception as exc:
        summary["gwhd_zenodo"] = {"status": "error", "error": repr(exc)}
        print(f"  ERROR Zenodo: {exc}")


def inspect_soilgrids_docs(client: httpx.Client, summary: dict[str, Any]) -> None:
    print("[SoilGrids] Fetching documentation pages ...")
    sg_urls = {
        "soilgrids_index.html": "https://docs.isric.org/globaldata/soilgrids/",
        "soilgrids_faq_04.html": "https://docs.isric.org/globaldata/soilgrids/SoilGrids_faqs_04.html",
        "soilgrids_wcs.html": "https://docs.isric.org/globaldata/soilgrids/wcs.html",
        "soilgrids_webdav.html": "https://docs.isric.org/globaldata/soilgrids/WebDav.html",
    }
    sg_summary: dict[str, Any] = {}
    for fname, url in sg_urls.items():
        try:
            txt, meta = fetch_text(client, url)
            save_text(fname, txt)
            sg_summary[fname] = {"status": "ok", "bytes": len(txt.encode("utf-8")), "final_url": meta["final_url"]}
        except Exception as exc:
            sg_summary[fname] = {"status": "error", "error": repr(exc)}
    summary["soilgrids_docs"] = sg_summary


def inspect_yolo_licenses(client: httpx.Client, summary: dict[str, Any]) -> None:
    print("[Licenses] Checking YOLO / detector library LICENSE files ...")
    repos = {
        "ultralytics": "https://raw.githubusercontent.com/ultralytics/ultralytics/main/LICENSE",
        "yolox": "https://raw.githubusercontent.com/Megvii-BaseDetection/YOLOX/main/LICENSE",
        "rtdetr": "https://raw.githubusercontent.com/lyuwenyu/RT-DETR/main/LICENSE",
        "yolov9": "https://raw.githubusercontent.com/WongKinYiu/yolov9/main/LICENSE.md",
        "transformers": "https://raw.githubusercontent.com/huggingface/transformers/main/LICENSE",
        "torchvision": "https://raw.githubusercontent.com/pytorch/vision/main/LICENSE",
    }
    lic_summary: dict[str, Any] = {}
    for name, url in repos.items():
        try:
            txt, meta = fetch_text(client, url)
            save_text(f"license_{name}.txt", txt)
            first_lines = " | ".join(line.strip() for line in txt.splitlines()[:5] if line.strip())
            lic_summary[name] = {
                "status": "ok",
                "url": meta["final_url"],
                "bytes": len(txt.encode("utf-8")),
                "header_preview": first_lines[:240],
            }
            print(f"  {name}: {first_lines[:100]}")
        except Exception as exc:
            lic_summary[name] = {"status": "error", "error": repr(exc)}
            print(f"  ERROR {name}: {exc}")
    summary["yolo_licenses"] = lic_summary


def main() -> int:
    summary: dict[str, Any] = {"run_at_utc": utc_now()}
    with httpx.Client(headers=HEADERS, timeout=60.0) as client:
        inspect_hf_fip1(client, summary)
        inspect_eth_and_datacite(client, summary)
        inspect_papers_and_gitlab(client, summary)
        inspect_gwhd_zenodo(client, summary)
        inspect_soilgrids_docs(client, summary)
        inspect_yolo_licenses(client, summary)
    out = save_json("_summary", summary)
    print(f"\nSaved remote inspection summary to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

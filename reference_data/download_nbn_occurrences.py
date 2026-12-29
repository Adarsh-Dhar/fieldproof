#!/usr/bin/env python3
"""Retrieve NBN Atlas occurrence-search results around a project location.

NBN's documented occurrence search accepts latitude/longitude plus a radius
(0.1, 0.5, 1, 2, 5 or 10 km) and pageSize <= 1000. Search responses retain
record metadata; each record's licence and verification must be reviewed.
This script does not call the authenticated bulk CSV/TSV download service.
"""
from __future__ import annotations
import argparse,csv,json,os,sys,time
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen,build_opener,HTTPSHandler

try:
 import certifi,ssl as _ssl
 _SSL_CTX=_ssl.create_default_context(cafile=certifi.where())
except Exception:
 _SSL_CTX=None

def _open(req,timeout):
 if _SSL_CTX is not None:
  return build_opener(HTTPSHandler(context=_SSL_CTX)).open(req,timeout=timeout)
 return urlopen(req,timeout=timeout)

HERE=Path(__file__).resolve().parent

def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()
BASE="https://records-ws.nbnatlas.org/occurrences/search"
COLS=["record_id","source_id","source_record_id","source_provider","dataset_title","record_kind","taxon_group","scientific_name","common_name","event_date","occurrence_status","basis_of_record","verification_status","latitude","longitude","coordinate_uncertainty_m","licence","licence_url","attribution","dataset_url","record_url","retrieved_at","raw_properties_json","not_project_survey_evidence"]

def _first(*vals):
    """First non-None value; keeps legitimate zeros (unlike `or` chains)."""
    for v in vals:
        if v is not None and v != "":
            return v
    return ""


def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--lat",type=float,required=True); p.add_argument("--lon",type=float,required=True)
 p.add_argument("--radius-km",type=float,default=5,choices=[0.1,0.5,1,2,5,10])
 p.add_argument("--max-records",type=int,default=2000); p.add_argument("--accept-nbn-terms",action="store_true",help="Confirm you have read NBN Atlas terms and will review every record licence before reuse.")
 p.add_argument("--scientific-name",action="append",default=[],help="Restrict to an exact scientific name (repeatable); e.g. --scientific-name 'Turdus merula'")
 p.add_argument("--source-id",default="nbn_atlas_nearby_occurrence_api",help="sources.json id this download belongs to")
 p.add_argument("--data-dir",default=None,help="Persistent data root for normalized/ and raw/ (default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
 p.add_argument("--timeout",type=float,default=float(os.getenv("FIELDPROOF_NBN_TIMEOUT_SECONDS","45")),help="HTTP timeout seconds")
 args=p.parse_args()
 data_dir=resolve_data_dir(args.data_dir)
 OUT=data_dir/"normalized"/("nbn_atlas_occurrences.csv" if args.source_id=="nbn_atlas_nearby_occurrence_api" else f"{args.source_id}_occurrences.csv")
 if not (-90<=args.lat<=90 and -180<=args.lon<=180): p.error("Coordinates are outside valid latitude/longitude ranges")
 if not args.accept_nbn_terms: p.error("Read NBN Atlas download/licence terms, then pass --accept-nbn-terms")
 if args.scientific_name:
  q=" OR ".join(f'taxon_name:"{name}"' for name in args.scientific_name)
 else:
  q="*:*"
 all_rows=[]; start=0; page=1000; limit=max(1,min(args.max_records,20000))
 while start<limit:
  n=min(page,limit-start)
  params={"q":q,"fq":"-occurrence_status:\"absent\"","lat":args.lat,"lon":args.lon,"radius":args.radius_km,"pageSize":n,"start":start}
  url=BASE+"?"+urlencode(params)
  req=Request(url,headers={"User-Agent":"FieldProof-ReferenceData-Importer/1.0","Accept":"application/json"})
  with _open(req,timeout=args.timeout) as r: payload=json.loads(r.read().decode("utf-8"))
  rows=payload.get("occurrences") or payload.get("records") or payload.get("results") or []
  if not isinstance(rows,list): raise RuntimeError("Unexpected NBN response structure; inspect raw API response")
  for item in rows:
   # NBN fields vary among data providers. Preserve the full object as JSON.
   sci=item.get("scientificName") or item.get("taxon_name") or item.get("scientific_name") or ""
   rid=item.get("uuid") or item.get("occurrenceID") or item.get("id") or ""
   licence=item.get("license") or item.get("licence") or item.get("rights") or ""
   all_rows.append({
    "record_id":f"NBN:{rid or len(all_rows)+1}","source_id":args.source_id,"source_record_id":rid,
    "source_provider":item.get("dataProviderName") or item.get("data_provider") or "NBN Atlas contributing data provider",
    "dataset_title":item.get("dataResourceName") or item.get("datasetName") or "NBN Atlas occurrence search",
    "record_kind":"occurrence","taxon_group":item.get("class") or item.get("taxon_group") or "unclassified",
    "scientific_name":sci,"common_name":item.get("vernacularName") or item.get("common_name") or "",
    "event_date":item.get("eventDate") or item.get("event_date") or item.get("year") or "",
    "occurrence_status":item.get("occurrenceStatus") or item.get("occurrence_status") or "present_record_unless_source_says_otherwise",
    "basis_of_record":item.get("basisOfRecord") or item.get("basis_of_record") or "",
    "verification_status":item.get("identificationVerificationStatus") or item.get("verification_status") or "not_supplied",
    "latitude":_first(item.get("decimalLatitude"),item.get("latitude")),
    "longitude":_first(item.get("decimalLongitude"),item.get("longitude")),
    "coordinate_uncertainty_m":_first(item.get("coordinateUncertaintyInMeters"),item.get("coordinate_uncertainty")),
    "licence":licence,"licence_url":item.get("licenseUrl") or item.get("licence_url") or "",
    "attribution":item.get("rightsHolder") or item.get("attribution") or "Check source dataset attribution",
    "dataset_url":item.get("dataResourceUid") or item.get("dataset_url") or "https://records.nbnatlas.org/",
    "record_url":item.get("url") or "","retrieved_at":datetime.now(timezone.utc).date().isoformat(),
    "raw_properties_json":json.dumps(item,ensure_ascii=False,separators=(",",":")),"not_project_survey_evidence":True
   })
  total=payload.get("totalRecords") or payload.get("total_records")
  if not rows or len(rows)<n or (total is not None and start+len(rows)>=int(total)): break
  start+=len(rows)
  time.sleep(0.25)
 OUT.parent.mkdir(parents=True,exist_ok=True)
 with OUT.open("w",newline="",encoding="utf-8") as f:
  w=csv.DictWriter(f,fieldnames=COLS);w.writeheader();w.writerows(all_rows)
 rawout=data_dir/"raw"/args.source_id;rawout.mkdir(parents=True,exist_ok=True)
 (rawout/"response_records.json").write_text(json.dumps(all_rows,indent=2,ensure_ascii=False),encoding="utf-8")
 print(f"Saved {len(all_rows)} NBN Atlas records to {OUT}")
 print("Review record-level licences, providers, precision and verification status before reuse.")
 return 0
if __name__=="__main__": raise SystemExit(main())

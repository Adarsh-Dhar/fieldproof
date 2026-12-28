#!/usr/bin/env python3
"""Flatten downloaded source files into FieldProof's external-reference schema.

Original files are never altered. Output is a reference-data layer, NOT the
project observations.csv file: external records must not be mistaken for
first-hand project survey observations.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, math, os, re, subprocess, sys, zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

def resolve_data_dir(cli_value=None):
    """Mutable data root: --data-dir > FIELDPROOF_REFERENCE_DATA_DIR > pack dir."""
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()

RAW = HERE / "raw"
OUT = HERE / "normalized"
FIELDS = [
"record_id","source_id","source_record_id","source_provider","dataset_title","record_kind",
"taxon_group","scientific_name","common_name","taxon_rank","event_date","event_date_start","event_date_end",
"occurrence_status","basis_of_record","verification_status","quantity","quantity_type","activity_index","sampling_effort",
"latitude","longitude","easting","northing","coordinate_uncertainty_m","spatial_reference","geometry_semantics","geometry_json",
"licence","licence_url","attribution","dataset_url","record_url","source_file","source_row","raw_properties_json","retrieved_at","data_limitations","not_project_survey_evidence","is_preview_record"
]

ALIASES = {
 "id":["record_id","occurrenceid","occurrence_id","sample_id","site_id","survey_id","id","uuid","recordid"],
 "scientific_name":["scientificname","scientific_name","taxon_name","taxonname","species","species_name","taxon"],
 "common_name":["vernacularname","common_name","commonname","species_common_name"],
 "date":["eventdate","event_date","survey_date","sample_date","date","startdate","start_date"],
 "lat":["decimallatitude","decimal_latitude","latitude","lat"],
 "lon":["decimallongitude","decimal_longitude","longitude","lon","long"],
 "easting":["easting","eastings","x","x_coordinate","site_easting","grid_easting"],
 "northing":["northing","northings","y","y_coordinate","site_northing","grid_northing"],
 "quantity":["organismquantity","quantity","count","individuals","number","abundance","total_count"],
 "basis":["basisofrecord","basis_of_record","record_type","survey_method","method"],
 "status":["occurrencestatus","occurrence_status","presence","result","species_status"],
 "uncertainty":["coordinateuncertaintyinmeters","coordinate_uncertainty_m","coordinate_uncertainty","accuracy_m","uncertainty_m"]
}

def norm_key(k): return re.sub(r"[^a-z0-9]", "", str(k).lower())

def pick(row, key):
    by = {norm_key(k):v for k,v in row.items()}
    for alias in ALIASES.get(key,[]):
        if norm_key(alias) in by and by[norm_key(alias)] not in (None, ""):
            return by[norm_key(alias)]
    return ""

def maybe_float(v):
    try:
        if v in (None, ""): return ""
        value = float(str(v).replace(",", ""))
        if not math.isfinite(value): return ""
        return value
    except Exception: return ""

def transform_xy(easting,northing,crs):
    if easting=="" or northing=="": return "", ""
    if crs in ("EPSG:27700","27700","OSGB 1936 / British National Grid"):
        try:
            from pyproj import Transformer
            tr=Transformer.from_crs("EPSG:27700","EPSG:4326",always_xy=True)
            lon,lat=tr.transform(float(easting),float(northing))
            return lat,lon
        except Exception:
            return "",""
    return "",""

def source_meta(src):
    return {
      "source_id":src["id"],"source_provider":src["provider"],"dataset_title":src["title"],
      "licence":src.get("license",""),"licence_url":src.get("license_url",""),"attribution":src.get("attribution",""),
      "dataset_url":src.get("landing_url",""),"retrieved_at":datetime.now(timezone.utc).date().isoformat(),
      "data_limitations":"; ".join(src.get("caveats",[])),"not_project_survey_evidence":True
    }

def make_row(src, raw, source_file, source_row, record_kind=None, geometry=None):
    meta=source_meta(src)
    sci=pick(raw,"scientific_name")
    common=pick(raw,"common_name")
    eid=pick(raw,"id") or f"{Path(source_file).name}:{source_row}"
    date=pick(raw,"date")
    e=maybe_float(pick(raw,"easting")); n=maybe_float(pick(raw,"northing"))
    lat=maybe_float(pick(raw,"lat")); lon=maybe_float(pick(raw,"lon"))
    if (lat=="" or lon=="") and e!="" and n!="":
        lat,lon=transform_xy(e,n,src.get("source_crs",""))
    quantity=maybe_float(pick(raw,"quantity"))
    out={k:"" for k in FIELDS}
    out.update(meta)
    # record_id must be URL-path safe: source_file can contain '/'.
    safe_sf=re.sub(r"[^A-Za-z0-9_.!:-]","_",str(source_file))
    out.update({
      "record_id":f"{src['id']}:{eid}:{safe_sf}:{source_row}","source_record_id":eid,
      "record_kind":record_kind or ("occurrence" if sci else "unknown"),
      "taxon_group":";".join(src.get("organism_groups",[])),"scientific_name":sci,"common_name":common,
      "event_date":date,"occurrence_status":pick(raw,"status"),"basis_of_record":pick(raw,"basis"),
      "verification_status":"not_supplied_by_adapter","quantity":quantity,"latitude":lat,"longitude":lon,
      "easting":e,"northing":n,"coordinate_uncertainty_m":maybe_float(pick(raw,"uncertainty")),
      "spatial_reference":src.get("source_crs",""),
      "geometry_semantics":"source_geometry_or_source_coordinates; inspect dataset metadata",
      "geometry_json":json.dumps(geometry,ensure_ascii=False,separators=(",",":")) if geometry is not None else "",
      "source_file":str(source_file),"source_row":source_row,
      "raw_properties_json":json.dumps(raw,ensure_ascii=False,separators=(",",":")),
      "is_preview_record":False
    })
    return out

def read_delimited_rows(path, delimiter=None):
    # UTF-8 BOM and tab-delimited Darwin Core Archive files are common.
    with path.open("r",encoding="utf-8-sig",errors="replace",newline="") as f:
        sample=f.read(8192); f.seek(0)
        if delimiter:
            reader=csv.DictReader(f, delimiter=delimiter)
        else:
            try: dialect=csv.Sniffer().sniff(sample,delimiters=",;\t|")
            except Exception: dialect=csv.excel
            reader=csv.DictReader(f,dialect=dialect)
        yield from reader


def read_csv_rows(path):
    yield from read_delimited_rows(path)


def iter_excel_rows(path, filename=""):
    """Yield worksheet rows; supports XLSX via optional openpyxl and XLS via xlrd."""
    suffix = Path(filename or path).suffix.lower()
    if suffix == ".xlsx":
        try:
            from openpyxl import load_workbook
            import io
            source = path if isinstance(path, (str, Path)) else io.BytesIO(path)
            wb = load_workbook(source, read_only=True, data_only=True)
            for ws in wb.worksheets:
                values = ws.iter_rows(values_only=True)
                headers = next(values, None)
                if not headers:
                    continue
                names = [str(v).strip() if v is not None else "" for v in headers]
                for row in values:
                    if not any(v is not None for v in row):
                        continue
                    yield {names[i]: (row[i] if i < len(row) else None) for i in range(len(names)) if names[i]}
            wb.close()
        except ImportError:
            print("WARN: skipping XLSX; install optional dependency openpyxl (see requirements-optional.txt)")
        except Exception as exc:
            print(f"WARN: could not parse XLSX {filename or path}: {exc}")
    elif suffix == ".xls":
        try:
            import xlrd
            book = xlrd.open_workbook(file_contents=path.read_bytes() if isinstance(path, Path) else path)
            for sheet in book.sheets():
                if sheet.nrows < 1:
                    continue
                names = [str(v).strip() for v in sheet.row_values(0)]
                for row_idx in range(1, sheet.nrows):
                    vals = sheet.row_values(row_idx)
                    if not any(v not in (None, "") for v in vals):
                        continue
                    yield {names[i]: vals[i] for i in range(min(len(names),len(vals))) if names[i]}
        except ImportError:
            print("WARN: skipping XLS; install optional dependency xlrd (see requirements-optional.txt)")
        except Exception as exc:
            print(f"WARN: could not parse XLS {filename or path}: {exc}")


def iter_source_files(src):
    source_dir=RAW/src["id"]
    if not source_dir.exists(): return
    for path in source_dir.rglob("*"):
        if path.is_file() and path.suffix.lower()==".csv":
            for i,row in enumerate(read_csv_rows(path),start=2):
                yield path,row,i,None
        elif path.is_file() and path.suffix.lower()==".geojson":
            try:
                obj=json.loads(path.read_text(encoding="utf-8"))
                features=obj.get("features",[]) if isinstance(obj,dict) else []
                for i,feature in enumerate(features,start=1):
                    yield path,(feature.get("properties") or {}),i,feature.get("geometry")
            except Exception as exc:
                print(f"WARN: could not parse {path}: {exc}")
        elif path.is_file() and path.suffix.lower() in (".xlsx", ".xls"):
            for i,row in enumerate(iter_excel_rows(path,path.name),start=2):
                yield path,row,i,None
        elif path.is_file() and path.suffix.lower()==".zip":
            try:
                with zipfile.ZipFile(path) as z:
                    for member in z.namelist():
                        low=member.lower()
                        if low.endswith(".csv"):
                            with z.open(member) as rawf:
                                import io
                                tf=io.TextIOWrapper(rawf,encoding="utf-8-sig",errors="replace",newline="")
                                sample=tf.read(8192); tf.seek(0)
                                try: dialect=csv.Sniffer().sniff(sample,delimiters=",;\t|")
                                except Exception: dialect=csv.excel
                                for i,row in enumerate(csv.DictReader(tf,dialect=dialect),start=2):
                                    yield f"{path.name}!{member}",row,i,None
                        elif low.endswith("occurrence.txt"):
                            with z.open(member) as rawf:
                                import io
                                tf=io.TextIOWrapper(rawf,encoding="utf-8-sig",errors="replace",newline="")
                                for i,row in enumerate(csv.DictReader(tf,delimiter="\t"),start=2):
                                    yield f"{path.name}!{member}",row,i,None
                        elif low.endswith(".xlsx") or low.endswith(".xls"):
                            for i,row in enumerate(iter_excel_rows(z.read(member),member),start=2):
                                yield f"{path.name}!{member}",row,i,None
                        elif low.endswith(".geojson") or low.endswith(".json"):
                            try:
                                obj=json.loads(z.read(member).decode("utf-8-sig"))
                                if isinstance(obj,dict) and obj.get("type")=="FeatureCollection":
                                    for i,feature in enumerate(obj.get("features",[]),start=1):
                                        yield f"{path.name}!{member}",(feature.get("properties") or {}),i,feature.get("geometry")
                            except Exception as exc:
                                print(f"WARN: {path}!{member}: {exc}")
            except zipfile.BadZipFile:
                print(f"WARN: invalid ZIP archive: {path}")

def reservoir_sample(items,k):
    """Uniform random sample of up to k items (reservoir sampling, fixed seed).

    Returns (sample, total_seen) so callers can report how many source rows
    were considered versus kept."""
    import random
    rng=random.Random(42)
    res=[]; n=0
    for it in items:
        n+=1
        if len(res)<k:
            res.append(it)
        else:
            j=rng.randrange(n)
            if j<k: res[j]=it
    return res,n


def iter_nbn_adapter_rows(src):
    """Read the optional location-bounded NBN adapter CSV into the common schema."""
    path=OUT/"nbn_atlas_occurrences.csv"
    if not path.exists():
        return
    meta=source_meta(src)
    with path.open("r",encoding="utf-8-sig",newline="") as f:
        for i,row in enumerate(csv.DictReader(f),start=2):
            out={k:"" for k in FIELDS}
            out.update(meta)
            for key in ("record_id","source_id","source_record_id","source_provider","dataset_title","record_kind","taxon_group","scientific_name","common_name","event_date","occurrence_status","basis_of_record","verification_status","latitude","longitude","coordinate_uncertainty_m","licence","licence_url","attribution","dataset_url","record_url","retrieved_at","raw_properties_json","not_project_survey_evidence"):
                if row.get(key) not in (None, ""):
                    out[key]=row[key]
            out["is_preview_record"]=False
            out["source_file"]="normalized/nbn_atlas_occurrences.csv"
            out["source_row"]=i
            out["data_limitations"]="Location-bounded NBN Atlas API search; review individual record and dataset licences, source verification, precision and provider caveats. Not project survey evidence."
            yield out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",action="append",default=[],help="Only normalize these source ids; repeatable.")
    p.add_argument("--max-rows-per-source",type=int,default=None,
                   help="Cap normalised rows per source via uniform random sampling "
                        "(default: FIELDPROOF_MAX_ROWS_PER_SOURCE env or unlimited). "
                        "Use when publisher archives are too large for the target store.")
    p.add_argument("--data-dir",default=None,
                   help="Persistent data root for raw/, normalized/, reports/ "
                        "(default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
    args=p.parse_args()
    global RAW,OUT
    data_dir=resolve_data_dir(args.data_dir)
    RAW=data_dir/"raw"; OUT=data_dir/"normalized"
    max_rows=args.max_rows_per_source
    if max_rows is None:
        env=os.getenv("FIELDPROOF_MAX_ROWS_PER_SOURCE")
        max_rows=int(env) if env else None
    if max_rows is not None and max_rows<1: p.error("--max-rows-per-source must be >= 1")
    registry=json.loads((HERE/"sources.json").read_text(encoding="utf-8"))["sources"]
    selected=[s for s in registry if not args.source or s["id"] in args.source]
    OUT.mkdir(parents=True,exist_ok=True)
    (data_dir/"reports").mkdir(parents=True,exist_ok=True)
    outpath=OUT/"reference_records.csv"
    total=0; per_source={}
    preview_path=OUT/"reference_records_preview.csv"
    preview_rows=[]
    if preview_path.exists():
        with preview_path.open("r",encoding="utf-8-sig",newline="") as pf:
            preview_rows=list(csv.DictReader(pf))
    with outpath.open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS,extrasaction="ignore"); writer.writeheader()
        for src in selected:
            source_dir=RAW/src["id"]
            has_manual_files=source_dir.exists() and any(p.is_file() for p in source_dir.rglob("*"))
            if src.get("normalizer") in ("manual_request","manual_import") and not has_manual_files:
                per_source[src["id"]]={"rows":0,"status":"manual_or_controlled_access"}
                continue
            count=0; seen=None
            if src.get("normalizer")=="nbn_occurrence_api":
                for normalized_row in iter_nbn_adapter_rows(src) or []:
                    writer.writerow(normalized_row)
                    count+=1; total+=1
            else:
                if max_rows is not None:
                    sampled,seen=reservoir_sample(iter_source_files(src),max_rows)
                    stream=iter(sampled)
                else:
                    stream=iter_source_files(src)
                for path,row,i,geometry in stream:
                    kind="survey_metric" if src["id"]=="national_woodland_bat_survey_2021_2024" else None
                    if isinstance(path,Path):
                        try:
                            source_file=str(path.relative_to(data_dir))
                        except ValueError:
                            source_file=str(path)
                    else:
                        source_file=str(path)
                    writer.writerow(make_row(src,row,source_file,i,kind,geometry))
                    count+=1; total+=1
            if count:
                entry={"rows":count,"status":"downloaded_source_rows"}
                if seen is not None:
                    entry["source_rows_seen"]=seen
                    entry["rows_capped"]=seen>count
                per_source[src["id"]]=entry
            else:
                fallback=[r for r in preview_rows if r.get("source_id")==src["id"]]
                for r in fallback:
                    out={k:r.get(k,"") for k in FIELDS}
                    out["not_project_survey_evidence"]="true"
                    out["is_preview_record"]="true"
                    writer.writerow(out)
                    count+=1; total+=1
                per_source[src["id"]]={"rows":count,"status":"official_preview_only" if count else "no_local_data"}
    enrich_note="source-specific enrichment not run"
    enrich_script=HERE/"enrich_normalized.py"
    if enrich_script.exists() and total:
        proc=subprocess.run([sys.executable,str(enrich_script),"--data-dir",str(data_dir)],capture_output=True,text=True)
        if proc.returncode==0:
            enrich_note="source-specific field enrichment applied (taxon-key joins, source CRS columns, sample joins, 1km grid centroids)"
        else:
            enrich_note=f"source-specific enrichment failed: {proc.stderr.strip()[:200]}"
            print(f"WARN: enrichment failed: {proc.stderr.strip()[:300]}",file=sys.stderr)
    report={"created_at":datetime.now(timezone.utc).isoformat(),"output":str(outpath.relative_to(data_dir)),"rows":total,"rows_by_source":per_source,"enrichment":enrich_note,"notes":["This is a best-effort common-field mapping; original source files and raw_properties_json must be retained.","A blank verification_status means the source file did not map a verification field; it must not be interpreted as verified.","This file contains external reference data, not project-collected survey evidence.","is_preview_record=true means the row was extracted only from a limited public preview, not the complete dataset.","Source-specific joins, units, sampling protocols and CRS definitions must be checked before scientific analysis."]}
    (data_dir/"reports"/"normalization_report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
    return 0
if __name__=="__main__": raise SystemExit(main())

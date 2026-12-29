"""SYNTHETIC evidence packs for the three prototype modules."""
import json

from fieldproof import config

LAT, LON = 52.0, -1.5
BOUNDARY = {"type": "FeatureCollection", "features": [{
    "type": "Feature", "properties": {}, "geometry": {
        "type": "Polygon", "coordinates": [[
            [LON - .01, LAT - .01], [LON + .01, LAT - .01],
            [LON + .01, LAT + .01], [LON - .01, LAT + .01],
            [LON - .01, LAT - .01]]]}}]}

PACKS = {
    "gcn": ("GCN_EDNA", "No great crested newts were detected during the eDNA sampling.", {
        "ponds.csv": "pond_id,lat,lon\n1,52.0,-1.5\n",
        "survey_visits.csv": "visit_id,pond_id,visit_date,surveyor,protocol_version\n"
                             "V1,1,2026-05-10,A Person,v1\n",
        "edna_samples.csv": "sample_id,pond_id,visit_id,sample_date,sampler,chain_of_custody_reference\n"
                            "1,1,V1,2026-05-10,A Person,COC-1\n",
        "lab_results.csv": "result_id,sample_id,analysis_date,reported_result,laboratory,report_reference,control_result\n"
                           "R1,1,2026-05-20,negative,Lab,LR-1,pass\n"}),
    "reptile": ("REPTILE_PA", "No reptiles were recorded during the visits.", {
        "refuges.csv": "refuge_id,refuge_type,lat,lon,deployed_at\nF1,felt,52.0,-1.5,2026-04-01\n",
        "survey_visits.csv": "visit_id,visit_date,surveyor,method,conditions\n"
                             "V1,2026-05-10,A Person,refuges,dry\n",
        "refuge_checks.csv": "check_id,refuge_id,visit_id,checked_at,species\n"
                             "C1,F1,V1,2026-05-10T09:00,\n",
        "habitats.geojson": json.dumps(BOUNDARY)}),
    "bird": ("BREEDING_BIRD", "A blackbird was recorded on the site.", {
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\nV1,2026-05-10,A Person,transect\n",
        "bird_observations.csv": "observation_id,visit_id,species_scientific_name,count,count_type,datetime,lat,lon\n"
                                 "B1,V1,Turdus merula,1,individuals,2026-05-10T06:00,52.0,-1.5\n",
        "transects.geojson": json.dumps(BOUNDARY)}),
}

REPORT = ("# Survey report\n\n{claim}\n\nSurvey limitations: none noted. "
          "Surveyor competence and licence are on file. "
          "Breeding code source: not used.\n")


def make(name, claim=None, **overrides):
    survey_type, default_claim, files = PACKS[name]
    d = config.PROJECTS / name
    d.mkdir(parents=True)
    (d / "project.json").write_text(json.dumps({
        "name": name, "lat": LAT, "lon": LON, "jurisdiction": "England",
        "survey_type": survey_type, "timezone": "Europe/London",
        "as_of": "2026-12-01"}))
    (d / "report.md").write_text(REPORT.format(claim=claim or default_claim))
    (d / "boundary.geojson").write_text(json.dumps(BOUNDARY))
    files = {**files, **{k.replace("__", "."): v for k, v in overrides.items()}}
    for filename, content in files.items():
        if content is not None:
            (d / filename).write_text(content)
    return name

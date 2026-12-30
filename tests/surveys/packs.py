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
    "badger": ("BADGER_SETT", "Badger field signs were recorded at the sett.", {
        "setts.csv": "sett_id,sett_type,lat,lon,established_at\n"
                     "S1,main,52.0,-1.5,2026-01-01\n",
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\n"
                             "V1,2026-05-10,A Person,sett check\n",
        "sett_checks.csv": "check_id,sett_id,visit_id,checked_at,observer,sign_type\n"
                           "C1,S1,V1,2026-05-10T09:00,A Person,spoil heap\n"}),
    "dormouse": ("DORMOUSE_NT", "No dormice were recorded during the tube checks.", {
        "nest_boxes.csv": "box_id,box_type,lat,lon,installed_at\n"
                          "B1,standard,52.0,-1.5,2026-04-01\n",
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\n"
                             "V1,2026-05-10,A Person,tube check\n",
        "tube_checks.csv": "check_id,box_id,visit_id,checked_at,observer,result,species\n"
                           "C1,B1,V1,2026-05-10T09:00,A Person,no sign,\n"}),
    "otter": ("OTTER_SURVEY", "Otter signs were recorded along the reach.", {
        "reaches.csv": "reach_id,watercourse,lat,lon\nR1,River Test,52.0,-1.5\n",
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\n"
                             "V1,2026-05-10,A Person,sign survey\n",
        "field_signs.csv": "sign_id,reach_id,visit_id,observed_at,observer,sign_type\n"
                           "G1,R1,V1,2026-05-10,A Person,spraint\n"}),
    "vole": ("WATER_VOLE", "Water vole signs were recorded on the reach.", {
        "reaches.csv": "reach_id,watercourse,lat,lon\nR1,River Test,52.0,-1.5\n",
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\n"
                             "V1,2026-05-10,A Person,sign survey\n",
        "vole_observations.csv": "observation_id,reach_id,visit_id,observed_at,observer,sign_type\n"
                                 "O1,R1,V1,2026-05-10,A Person,latrine\n"}),
    "butterfly": ("BUTTERFLY_TRANSECT", "Butterflies were recorded along the transect.", {
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\n"
                             "V1,2026-05-10,A Person,transect\n",
        "butterfly_counts.csv": "count_id,visit_id,species,count,datetime,count_type,observer,method\n"
                                "T1,V1,Maniola jurtina,3,2026-05-10T10:00,individuals,A Person,transect\n",
        "transects.geojson": json.dumps(BOUNDARY)}),
    "pollinator": ("POLLINATOR_SURVEY", "Pollinators were recorded on the flowers.", {
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\n"
                             "V1,2026-05-10,A Person,count\n",
        "pollinator_observations.csv": "observation_id,visit_id,species,count,datetime,count_type,substrate,observer\n"
                                       "P1,V1,Bombus terrestris,5,2026-05-10T11:00,individuals,Crataegus monogyna,A Person\n"}),
    "fish": ("FRESHWATER_FISH", "Brown trout were recorded in the waterbody.", {
        "waterbodies.csv": "waterbody_id,waterbody_type,lat,lon\nW1,pond,52.0,-1.5\n",
        "survey_visits.csv": "visit_id,visit_date,surveyor,method\n"
                             "V1,2026-05-10,A Person,electric fishing\n",
        "fish_records.csv": "record_id,waterbody_id,visit_id,sampled_at,observer,method,species,count\n"
                            "F1,W1,V1,2026-05-10,A Person,electric fishing,Salmo trutta,2\n"}),
    "macro": ("MACROINVERTEBRATE", "Macroinvertebrates were identified from the samples.", {
        "reaches.csv": "reach_id,lat,lon\nR1,52.0,-1.5\n",
        "survey_visits.csv": "visit_id,reach_id,visit_date,surveyor,method\n"
                             "V1,R1,2026-05-10,A Person,kick sample\n",
        "samples.csv": "sample_id,reach_id,visit_id,sampled_at,sampler,method\n"
                       "S1,R1,V1,2026-05-10,A Person,kick sample\n",
        "identifications.csv": "record_id,sample_id,taxon,count,analysed_at,analyst,reference\n"
                               "I1,S1,Baetis rhodani,12,2026-05-20,A Analyst,LAB-1\n"}),
}

REPORT = ("# Survey report\n\n{claim}\n\nSurvey limitations: none noted. "
          "Surveyor competence and licence are on file. "
          "Breeding code source: not used. Field sign type: recorded. "
          "Nut searches: not used. Transect route: completed. Weather and "
          "conditions: recorded. Flowers and substrates: surveyed. Survey "
          "effort: recorded. Taxonomic resolution: recorded. Tube checks: "
          "completed. Reach sampling: completed.\n")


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

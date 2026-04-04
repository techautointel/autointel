# Data Findings

## Dataset: Atviri_TP_parko_duomenys.csv

- **Source:** Lithuanian Open Data Portal — Registered road vehicles (data.gov.lt/datasets/1211)
- **Location:** `src/data/Atviri_TP_parko_duomenys.csv`
- **Size:** ~1 GB
- **Records:** 2,404,158
- **Format:** CSV, quoted fields, comma-separated
- **Metadata:** `src/data/Metaduomenys-v_41 - Metadata_TP_parko_duomenys.csv`

### Privacy Note

When `VALD_TIPAS = "Fizinis"` (private owner) and `MARKE+KOMERCINIS_PAV+SAVIVALDYBE` combination is unique (only 1 vehicle), fields are replaced with **"Nuasmeninta"** (anonymized) to protect personal data. This affects: MARKE, KOMERCINIS_PAV, TIPAS, VARIANTAS, VERSIJA, ES_TIPO_PATVIRTINIMO_NR, and several other identification fields.

### Schema

| # | Field | Description (EN) | Unit | Reg. Cert. | Example |
|---|-------|-----------------|------|------------|---------|
| 1 | MARKE | Make (trade name of manufacturer) | | D.1 | VOLKSWAGEN. VW |
| 2 | KOMERCINIS_PAV | Commercial name | | D.3 | PASSAT |
| 3 | GAMINTOJO_PAV | Name of manufacturer | | | MERCEDES-BENZ AG |
| 4 | GAMINTOJO_PAV_BAZ | Name of manufacturer of the base vehicle | | | |
| 5 | TIPAS | Type | | D.2 | 3C |
| 6 | VARIANTAS | Variant | | D.2 | ACCRLBX0 |
| 7 | VERSIJA | Version | | D.2 | FD6FD6D9002SV7MMVR263 |
| 8 | ES_TIPO_PATVIRTINIMO_NR | EU type approval number | | K | e1*2001/116*0307*43 |
| 9 | NAC_TIPO_PATVIRTINIMO_NR | National type approval number | | | |
| 10 | INDIVIDUAL_PATVIRTINIMO_NR | Individual approval number | | | |
| 11 | INTERPOLIACIJA | Interpolation family identifier | | | IP-2019_2610-WDB-1 |
| 12 | UZBAIGTUMO_PAKOPA | Vehicle completion stage | | | Komplektinė |
| 13 | VAIRAS_DESINEJE | Right-hand drive (Y/empty) | | | N |
| 14 | KATEGORIJA_PILNAI | Category + class + body code + special purpose code | | J+(J.1) | M1------ |
| 15 | KATEGORIJA_KLASE | Vehicle category | | J | M1 |
| 16 | KEB_KODAS | Code for bodywork | | (J.1) | AA-, AC-, AF-, DC- |
| 17 | KEB_PAVADINIMAS | Bodywork description (Lithuanian) | | | Sedanas, Universalas, Daugiatikslis |
| 18 | SPEC_KODAS | Special purpose code | | (J.1) | -- |
| 19 | SPEC_PAVADINIMAS | Special purpose description (Lithuanian) | | | |
| 20 | KEB_KODAS_ES | Code for bodywork (EU) | | (J.2) | AC |
| 21 | NUOSAVA_MASE | Mass of vehicle in running order | kg | G | 1541 |
| 22 | NUOSAVA_MASE_BAZ | Technically permissible max laden mass of base vehicle | kg | | |
| 23 | MAKS_MASE | Technically permissible maximum laden mass | kg | F.1 | 2130 |
| 24 | MAKS_MASE_F2 | Max permissible laden mass in service in registration state | kg | F.2 | |
| 25 | MAKS_MASE_F5 | Max laden mass on semi-trailer axle | kg | (F.5) | |
| 26 | BANDOMOJI_MASE | Test mass | kg | | |
| 27 | DARBINIS_TURIS | Engine capacity | cm³ | P.1 | 1968 |
| 28 | GALIA | Maximum net power | kW | P.2 | 110 |
| 29 | SUKIU_SK | Rated engine speed | min⁻¹ | P.4 | 4200 |
| 30 | GALIA_ELEKTR | Maximum continuous electric motor rated power | kW | P.2 | |
| 31 | DEGALAI | Fuel type or power source | | P.3 | Dyzelinas, Benzinas, -- |
| 32 | DEGALU_REZIMAS | Fuel mode | | | M, N |
| 33 | ELEKTRINE_TP | Pure electric vehicle (Y/N/empty) | | | N |
| 34 | HIBRIDINES_TP_KATEGORIJA | Class of hybrid (electric) vehicle | | | |
| 35 | PAVARU_DEZES_TIPAS | Gearbox type | | | NTST, ATMTCT |
| 36 | CO2_KIEKIS | CO₂ emissions combined (NEDC) | g/km | V.7 | 119 |
| 37 | CO2_KIEKIS_WLTP | CO₂ emissions combined (WLTP) | g/km | V.7 | 220 |
| 38 | EKO_NAUJOVES_KODAS | General code of eco-innovations | | | |
| 39 | CO2_SUMAZEJIMAS_NEDC | Total CO₂ savings due to eco-innovations (NEDC) | g/km | | |
| 40 | CO2_SUMAZEJIMAS_WLTP | Total CO₂ savings due to eco-innovations (WLTP) | g/km | | 1.1 |
| 41 | ELEKTR_ENERG_SANAUD_NEDC | Electric energy consumption (NEDC) | Wh/km | | |
| 42 | ELEKTR_ENERG_SANAUD_WLTP_E | Electric energy consumption (WLTP, electric) | Wh/km | | |
| 43 | ELEKTR_ENERG_SANAUD_WLTP_H | Electric energy consumption (WLTP, hybrid) | Wh/km | | |
| 44 | ELEKTRINE_RIDA_NEDC | Electric range (NEDC) | km | | |
| 45 | ELEKTRINE_RIDA_WLTP_E | Electric range (WLTP, electric) | km | | |
| 46 | ELEKTRINE_RIDA_WLTP_H | Electric range (WLTP, hybrid) | km | | |
| 47 | TERSALU_LYGIS | Exhaust emission level | | V.9 | EURO6 AP |
| 48 | TERSALU_NORM_AKTO_NR | Emission regulation reference number | | V.9 | 715/2007*2018/1832AP |
| 49 | RATU_BAZE | Wheelbase | mm | | 2995 |
| 50 | TV_PLOTIS1 | Front axle track | mm | | 1685 |
| 51 | TV_PLOTIS2 | Rear axle track | mm | | 1732 |
| 52 | SPALVA | Colour | | R | PILKA |
| 53 | GALIOS_MASES_SANT | Power-to-mass ratio (motorcycles only) | | Q | |
| 54 | MAKS_GREITIS | Maximum speed | km/h | T | 216 |
| 55 | SEDIMU_VIETU_SK | Number of seating positions (incl. driver) | | S.1 | 5 |
| 56 | STOVIMU_VIETU_SK | Number of standing places | | S.2 | |
| 57 | GAMYBOS_METAI | Production year | | | 2023 |
| 58 | MODELIO_METAI | Model year | | (B.2) | |
| 59 | RIDA | Mileage (recorded during registration) | km | | 212436 |
| 60 | PIRM_REG_DATA | Date of first registration | | B | 2016-01-18 |
| 61 | PIRM_REG_DATA_LT | Date of first registration in Lithuania | | (B.1) | 2024-11-18 |
| 62 | GALIOJIMO_LAIK | Expiry date of registration | | H | |
| 63 | PASKUTINES_REG_DATA | Date of last operation | | | 2024-11-18 |
| 64 | DAE_STATUSAS | Status of participation in public traffic (T=allowed, N=prohibited) | | | T |
| 65 | KILMES_SALIS | Foreign country code (basis of registration docs) | | | DEU |
| 66 | VALD_TIPAS | Holder type (Fizinis=natural, Juridinis=legal) | | | Fizinis |
| 67 | VALD_GIM_DAT_INT | Holder (natural person) date of birth interval | | | 1980-1984 |
| 68 | SAVIVALDYBE | Municipality (by holder's registration address) | | | VILNIAUS M. SAV. |
| 69 | APSKRITIS | County (by holder's registration address) | | | VIL |

### Sample Record

A 2016 VW Passat wagon, 2.0L diesel 110kW, grey, 212k km, imported from Germany, registered in Vilnius by a private owner (born 1980–1984), currently active.

```
"VOLKSWAGEN. VW","PASSAT","","","3C","ACCRLBX0","FD6FD6D9002SV7MMVR263",
"e1*2001/116*0307*43","","","","","N","M1------","M1","---","Universalas",
"--","","AC","1541","","2130","","","","1968","110","","","--","N","N","",
"NTST","119","","","","","","","","","","","","","","","","PILKA","","216",
"5","","","","212436","2016-01-18","2024-11-18","","2024-11-18","T","DEU",
"Fizinis","1980-1984","VILNIAUS M. SAV.","VIL"
```

### Analytics Potential

Key dimensions for feature development:

| Analysis | Fields Used |
|----------|-------------|
| Fleet composition by region | MARKE, KOMERCINIS_PAV, SAVIVALDYBE, APSKRITIS |
| Vehicle age & wear prediction | GAMYBOS_METAI, RIDA, PIRM_REG_DATA |
| Fuel type / EV adoption trends | DEGALAI, ELEKTRINE_TP, HIBRIDINES_TP_KATEGORIJA |
| Corporate vs private fleet analysis | VALD_TIPAS |
| Import origin patterns | KILMES_SALIS |
| Active vs deregistered vehicles | DAE_STATUSAS |
| Body type / segment analysis | KEB_PAVADINIMAS, KATEGORIJA_KLASE |
| Emission standards distribution | TERSALU_LYGIS, CO2_KIEKIS, CO2_KIEKIS_WLTP |
| Owner demographics | VALD_GIM_DAT_INT, SAVIVALDYBE |

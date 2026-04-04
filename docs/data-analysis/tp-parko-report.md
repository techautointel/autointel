# CSV data analysis — `Atviri_TP_parko_duomenys.csv`
- Data file: `../src/data/Atviri_TP_parko_duomenys.csv`
- Metadata file: `../src/data/Metaduomenys-v_41 - Metadata_TP_parko_duomenys.csv`
- Rows scanned: **2,404,151**
- Columns in header: **69**
- Metadata column entries: **69**

## Metadata ↔ data header mismatch
- In data file but not in metadata: `INDIVIDUAL_PATVIRTINIMO_NR, DARBINIS_TURIS, GALIOJIMO_LAIK`
- In metadata but not in data file: `INVIDUAL_PATVIRTINIMO_NR, DARB_TURIS, GALIOJIMO_LAIKAS`

## Schema bucketing
- Lookup-table candidates (string ≤ 50 distinct): **13**
- Integer columns: **24**
- Float columns: **6**
- Date columns: **4**
- High-cardinality string columns: **22**
- Always-empty columns: **0**

## Per-column detail
| Column | Type | Null % | Distinct | Min | Max | EN description |
|---|---|---:|---:|---:|---:|---|
| `MARKE` | str | 0.0% | >500 | — | — | Make (trade name of the manufacturer) (when VALD_TIPAS - "Fizinis (Legal)" and M |
| `KOMERCINIS_PAV` | str | 0.0% | >500 | — | — | Commercial name (when VALD_TIPAS - "Fizinis (Legal)" and MARKE+KOMERCINIS_PAV+SA |
| `GAMINTOJO_PAV` | str | 84.9% | >500 | — | — | Name of manufacturer |
| `GAMINTOJO_PAV_BAZ` | str | 99.6% | 142 | — | — | Name of the manufacturer of the base vehicle |
| `TIPAS` | str | 34.7% | >500 | — | — | Type (when VALD_TIPAS - "Fizinis (Legal)" and MARKE+KOMERCINIS_PAV+SAVIVALDYBE=1 |
| `VARIANTAS` | str | 43.0% | >500 | — | — | Variant (when VALD_TIPAS - "Fizinis (Legal)" and MARKE+KOMERCINIS_PAV+SAVIVALDYB |
| `VERSIJA` | str | 43.9% | >500 | — | — | Version (when VALD_TIPAS - "Fizinis (Legal)" and MARKE+KOMERCINIS_PAV+SAVIVALDYB |
| `ES_TIPO_PATVIRTINIMO_NR` | str | 39.1% | >500 | — | — | EU type approval number (when MARKE+KOMERCINIS_PAV+SAVIVALDYBEKATEGORIJA_KLASE ( |
| `NAC_TIPO_PATVIRTINIMO_NR` | str | 93.1% | >500 | — | — | National type approval, including extension number (when VALD_TIPAS - "Fizinis ( |
| `INDIVIDUAL_PATVIRTINIMO_NR` | str | 99.8% | >500 | — | — | — |
| `INTERPOLIACIJA` | str | 93.2% | >500 | — | — | Interpolation family’s identifier (when VALD_TIPAS - "Fizinis (Legal)" and MARKE |
| `UZBAIGTUMO_PAKOPA` | str | 85.2% | 3 | — | — | Vehicle completion stage |
| `VAIRAS_DESINEJE` | str | 0.4% | 4 | — | — | The vehicle is designed for left-hand traffic and / or has a right-hand drive |
| `KATEGORIJA_PILNAI` | str | 0.0% | >500 | — | — | Vehicle category and code for bodywork |
| `KATEGORIJA_KLASE` | str | 0.0% | 18 | — | — | Vehicle category |
| `KEB_KODAS` | str | 0.0% | 125 | — | — | Code for bodywork |
| `KEB_PAVADINIMAS` | str | 18.6% | 87 | — | — | Code for bodywork (description in Lithuanian) |
| `SPEC_KODAS` | str | 0.0% | 39 | — | — | Code for bodywork |
| `SPEC_PAVADINIMAS` | str | 94.8% | 52 | — | — | Code for bodywork (description in Lithuanian) |
| `KEB_KODAS_ES` | str | 56.0% | >500 | — | — | Code for bodywork (EU) |
| `NUOSAVA_MASE` | int | 5.3% | >500 | -1575 kg | 2.03522e+07 kg | Mass of the vehicle in running order |
| `NUOSAVA_MASE_BAZ` | int | 100.0% | 287 | 0 kg | 9777 kg | Technically permissible maximum laden mass of the base vehicle |
| `MAKS_MASE` | int | 1.3% | >500 | 2 kg | 2.99429e+07 kg | Technically permissible maximum laden mass |
| `MAKS_MASE_F2` | int | 98.4% | >500 | 2 kg | 58000 kg | The maximum permissible laden mass of the vehicle in service in the State of reg |
| `MAKS_MASE_F5` | int | 97.4% | 255 | 118 kg | 257000 kg | The technically permissible maximum laden mass on the axle of the semi-trailer |
| `BANDOMOJI_MASE` | int | 97.4% | 255 | 118 kg | 257000 kg | Test mass |
| `DARBINIS_TURIS` | int | 13.3% | >500 | 1.7 | 4.63567e+06 | — |
| `GALIA` | int | 13.1% | >500 | 0.05 kW | 5.05201e+06 kW | Maximum net power |
| `SUKIU_SK` | int | 90.5% | 198 | 1.25 min-1 | 15000 min-1 | Rated engine speed |
| `GALIA_ELEKTR` | float | 97.0% | 213 | 1 kW | 7000 kW | Maximum continuous electric motor rated power |
| `DEGALAI` | str | 0.0% | 16 | — | — | Fuel type or power source |
| `DEGALU_REZIMAS` | str | 70.0% | 6 | — | — | Fuel mode |
| `ELEKTRINE_TP` | str | 59.5% | 2 | — | — | Pure electric vehicle |
| `HIBRIDINES_TP_KATEGORIJA` | str | 94.6% | 7 | — | — | Class of hybrid (electric) vehicle |
| `PAVARU_DEZES_TIPAS` | str | 65.2% | 8 | — | — | Gearbox type |
| `CO2_KIEKIS` | int | 52.6% | >500 | 1 g/km | 2836 g/km | CO₂ emissions (combined) |
| `CO2_KIEKIS_WLTP` | int | 91.6% | 392 | 0 g/km | 487 g/km | CO₂ emissions WLTP (combined) |
| `EKO_NAUJOVES_KODAS` | str | 95.9% | >500 | — | — | General code of the eco-innovations |
| `CO2_SUMAZEJIMAS_NEDC` | float | 100.0% | 47 | 0.6 g/km | 99 g/km | Total CO₂ emissions NEDC savings due to the eco-innovations |
| `CO2_SUMAZEJIMAS_WLTP` | float | 96.4% | 230 | 0 g/km | 206 g/km | Total CO₂ emissions WLTP savings due to the eco-innovations |
| `ELEKTR_ENERG_SANAUD_NEDC` | int | 99.9% | 164 | 15 Wh/km | 2870 Wh/km | Electric energy consumption (NEDC value) |
| `ELEKTR_ENERG_SANAUD_WLTP_E` | float | 99.5% | >500 | 15 Wh/km | 1867 Wh/km | Electric energy consumption (WLTP value - electric) |
| `ELEKTR_ENERG_SANAUD_WLTP_H` | int | 99.7% | 376 | 10 Wh/km | 395 Wh/km | Electric energy consumption (WLTP value - hybrid) |
| `ELEKTRINE_RIDA_NEDC` | int | 100.0% | 108 | 29 km | 55874 km | Electric range (NEDC value) |
| `ELEKTRINE_RIDA_WLTP_E` | float | 99.5% | >500 | 15 km | 1867 km | Electric range (WLTP value - electric) |
| `ELEKTRINE_RIDA_WLTP_H` | int | 99.7% | 376 | 10 km | 395 km | Electric range (WLTP value - hybrid) |
| `TERSALU_LYGIS` | str | 90.1% | 71 | — | — | Exhaust emission level |
| `TERSALU_NORM_AKTO_NR` | str | 90.3% | >500 | — | — | Number of the regulatory act of the exhaust emission level |
| `RATU_BAZE` | int | 81.8% | >500 | 2 mm | 332789 mm | Wheelbase |
| `TV_PLOTIS1` | int | 88.6% | >500 | 2 mm | 17347 mm | Front axle track |
| `TV_PLOTIS2` | int | 88.8% | >500 | 3 mm | 21736 mm | Rear axle track |
| `SPALVA` | str | 0.0% | 169 | — | — | Colour |
| `GALIOS_MASES_SANT` | float | 96.6% | >500 | 0 | 8.142 | Power-to-mass ratio (for motorcycles only) |
| `MAKS_GREITIS` | int | 57.0% | 323 | 10 km/h | 9915 km/h | Maximum speed |
| `SEDIMU_VIETU_SK` | int | 12.2% | 112 | 1 | 51896 | Number of seating positions (including the driver) |
| `STOVIMU_VIETU_SK` | int | 99.9% | 109 | 0 | 27000 | Number of standing places |
| `GAMYBOS_METAI` | int | 94.8% | 103 | 0 | 2025 | Production year |
| `MODELIO_METAI` | int | 94.1% | 115 | 0 | 6074 | Model year |
| `RIDA` | int | 84.8% | >500 | 0 km | 9.81538e+07 km | Mileage (recorded during vehicle registration) |
| `PIRM_REG_DATA` | date | 9.0% | >500 | 1886-06-30 | 2025-12-27 | Date of first registration |
| `PIRM_REG_DATA_LT` | date | 3.0% | >500 | 1951-08-08 | 2025-12-27 | Date of first registration in Lithuania |
| `GALIOJIMO_LAIK` | date | 97.9% | >500 | 2022-01-17 | 2070-10-28 | — |
| `PASKUTINES_REG_DATA` | date | 0.0% | >500 | 1980-01-07 | 2025-12-28 | Date of last operation |
| `DAE_STATUSAS` | str | 0.0% | 2 | — | — | Status of participation in public traffic (T - Allowed / N - Prohibited) |
| `KILMES_SALIS` | str | 33.1% | 94 | — | — | Foreign country code on the basis of registration documents vehicle registered i |
| `VALD_TIPAS` | str | 0.0% | 2 | — | — | Holder type (Fizinis - Natural / Juridinis - Legal) |
| `VALD_GIM_DAT_INT` | str | 21.0% | 23 | — | — | Holder (Natural person) date of birth interval |
| `SAVIVALDYBE` | str | 0.4% | 66 | — | — | Municipality (according to the holder's registration address) |
| `APSKRITIS` | str | 0.4% | 15 | — | — | County (according to the holder's registration address) |

## Lookup-table candidates (top values)
- **`APSKRITIS`** (15 distinct) — `VIL` (684,666), `KAU` (485,847), `KLA` (271,365), `ŠIA` (218,982), `PAN` (179,131), `MAR` (128,843), `ALY` (118,728), `TEL` (111,027), `UTE` (106,999), `TAU` (87,882)
- **`DAE_STATUSAS`** (2 distinct) — `T` (1,809,629), `N` (594,522)
- **`DEGALAI`** (16 distinct) — `--` (1,477,031), `Dyzelinas` (631,176), `Benzinas` (223,383), `Benzinas / Dujos` (51,949), `Benzinas / Elektra` (13,584), `Elektra` (2,964), `Benzinas / Suskystintos_dujos` (1,488), `Dyzelinas / Elektra` (920), `Benzinas / Elektra / Dujos` (856), `Gamtinės_dujos` (284)
- **`DEGALU_REZIMAS`** (6 distinct) — `N` (432,134), `M` (285,576), `B` (2,390), `F` (1,165), `D` (141), `0` (128)
- **`ELEKTRINE_TP`** (2 distinct) — `N` (944,360), `Y` (28,139)
- **`HIBRIDINES_TP_KATEGORIJA`** (7 distinct) — `NOVC-HEV` (92,052), `OVC-HEV` (20,965), `UNK` (15,654), `NOVC-FCHV` (101), `OVC-FCHV` (94), `H` (1), `H (Y)` (1)
- **`KATEGORIJA_KLASE`** (18 distinct) — `M1` (1,831,270), `O1` (154,087), `N3` (98,353), `N1` (83,109), `O4` (79,197), `L3` (75,198), `O2` (25,878), `L1` (24,031), `N2` (14,895), `M3` (5,163)
- **`PAVARU_DEZES_TIPAS`** (8 distinct) — `NTST` (630,609), `ATMTCT` (120,467), `MCHNCT` (48,197), `CVT` (36,769), `F` (475), `O` (52), `G` (6), `W` (1)
- **`SPEC_KODAS`** (39 distinct) — `--` (2,369,906), `3-` (5,280), `SE` (4,362), `1-` (3,467), `SG` (3,046), `SA` (2,797), `2-` (2,442), `P-` (1,295), `SZ` (1,225), `SI` (1,090)
- **`UZBAIGTUMO_PAKOPA`** (3 distinct) — `Komplektinė` (341,401), `Sukomplektuota` (14,790), `Nekomplektinė` (85)
- **`VAIRAS_DESINEJE`** (4 distinct) — `N` (2,371,772), `R` (19,739), `B` (2,167), `L` (33)
- **`VALD_GIM_DAT_INT`** (23 distinct) — `1970-1974` (220,670), `1975-1979` (212,187), `1985-1989` (211,273), `1980-1984` (209,258), `1965-1969` (205,132), `1960-1964` (187,550), `1990-1994` (171,365), `1955-1959` (136,772), `1995-1999` (109,826), `1950-1954` (79,867)
- **`VALD_TIPAS`** (2 distinct) — `Fizinis` (1,900,096), `Juridinis` (504,055)

## Sample values
- `MARKE`: `VOLKSWAGEN. VW`, `RENAULT`, `TOYOTA`, `MERCEDES-BENZ`, `FIAT`
- `KOMERCINIS_PAV`: `PASSAT`, `SCENIC`, `AVENSIS`, `GLE 400 D 4MATIC`, `DUCATO`
- `GAMINTOJO_PAV`: `MERCEDES-BENZ AG`, `MAN TRUCK & BUS SE`, `SKODA AUTO AS`, `VOLKSWAGEN AG`, `VOLVO CAR CORPORATION`
- `GAMINTOJO_PAV_BAZ`: `DAIMLER TRUCK AG`, `MAN TRUCK & BUS SE`, `MERCEDES-BENZ AG`, `RENAULT SAS`, `TOYOTA MOTOR EUROPE NV/SA`
- `TIPAS`: `3C`, `H1GLE`, `X01M0N0CAB`, `1J`, `L.2018.858.001`
- `VARIANTAS`: `ACCRLBX0`, `B223T1`, `06K04ZBBAAAZ5AA`, `BKD AC`, `19T`
- `VERSIJA`: `FD6FD6D9002SV7MMVR263`, `CZAAE5EB`, `G0ACC`, `FM6FM62Q0040GGP`, `6`
- `ES_TIPO_PATVIRTINIMO_NR`: `e1*2001/116*0307*43`, `e1*2007/46*1885*16`, `e1*98/14*0071*18`, `e1*2018/858*00073*02`, `e13*2001/116*0156`
- `NAC_TIPO_PATVIRTINIMO_NR`: `LT*500*M1*00386*08`, `LT*257*M1G*00069*07`, `LT*534*M1*01994*07`, `LT*565*M1*01318*00`, `LT*130*M1*00078*01`
- `INDIVIDUAL_PATVIRTINIMO_NR`: `e36*NIV18/858*A03800`, `e36*NIV18/858*A01513`, `e36*NIV18/858*A01681`, `e36*NIV18/858*A00243`, `e36*NIV18/858*A00817`
- `INTERPOLIACIJA`: `IP-2019_2610-WDB-1`, `IP-MQB37WZ_A0_0589-TMB-1`, `IP-VN54TZZ_A0_0652-WVN-1`, `IP-2021_256H5D-YV1-1`, `IP-MQB37AS_A0_1188-WVW`
- `UZBAIGTUMO_PAKOPA`: `Komplektinė`, `Sukomplektuota`, `Nekomplektinė`
- `VAIRAS_DESINEJE`: `N`, `R`, `B`, `L`
- `KATEGORIJA_PILNAI`: `M1------`, `M1-AF---`, `M1-AA---`, `M1G-----`, `M1-AF-SA`
- `KATEGORIJA_KLASE`: `M1`, `O2`, `N3`, `N1`, `O1`
- `KEB_KODAS`: `---`, `AF-`, `AA-`, `DC-`, `AC-`
- `KEB_PAVADINIMAS`: `Universalas`, `Daugiatikslis`, `Sedanas`, `Centrinės ašies`, `Puspriekabės vilkikas`
- `SPEC_KODAS`: `--`, `SA`, `SE`, `1-`, `3-`
- `SPEC_PAVADINIMAS`: `Platforma`, `Tentinis kėbulas`, `Į sąrašą neįtraukti kėbulai`, `Automobilvežis`, `Izoterminis kėbulas`
- `KEB_KODAS_ES`: `AC`, `BC`, `AA`, `BB`, `AF`
- `NUOSAVA_MASE`: `1541`, `1540`, `1530`, `2280`, `2325`
- `NUOSAVA_MASE_BAZ`: `1543`, `1282`, `2069`, `2000`, `2172`
- `MAKS_MASE`: `2130`, `1990`, `1970`, `3100`, `860`
- `MAKS_MASE_F2`: `23500`, `1940`, `18000`, `26000`, `2105`
- `MAKS_MASE_F5`: `27000`, `24000`, `14900`, `18000`, `20000`
- `BANDOMOJI_MASE`: `27000`, `24000`, `14900`, `18000`, `20000`
- `DARBINIS_TURIS`: `1968`, `1998`, `2231`, `2925`, `2500`
- `GALIA`: `110`, `102`, `130`, `243`, `70`
- `SUKIU_SK`: `4200`, `1800`, `223`, `3800`, `3000`
- `GALIA_ELEKTR`: `107`, `13.5`, `15.6`, `51`, `53`
- `DEGALAI`: `--`, `Dyzelinas`, `Benzinas`, `Benzinas / Dujos`, `Benzinas / Elektra`
- `DEGALU_REZIMAS`: `N`, `M`, `F`, `B`, `D`
- `ELEKTRINE_TP`: `N`, `Y`
- `HIBRIDINES_TP_KATEGORIJA`: `OVC-HEV`, `NOVC-HEV`, `UNK`, `NOVC-FCHV`, `OVC-FCHV`
- `PAVARU_DEZES_TIPAS`: `NTST`, `ATMTCT`, `MCHNCT`, `CVT`, `O`
- `CO2_KIEKIS`: `119`, `175`, `221`, `162`, `159`
- `CO2_KIEKIS_WLTP`: `220`, `173`, `139`, `116`, `31`
- `EKO_NAUJOVES_KODAS`: `171`, `e8 29 37`, `e13 28`, `e2 32 37`, `e2 37`
- `CO2_SUMAZEJIMAS_NEDC`: `2.5`, `95`, `70`, `1.9`, `1`
- `CO2_SUMAZEJIMAS_WLTP`: `1.1`, `1.74`, `0.8`, `1.87`, `0.95`
- `ELEKTR_ENERG_SANAUD_NEDC`: `140`, `159`, `135`, `133`, `119`
- `ELEKTR_ENERG_SANAUD_WLTP_E`: `164`, `185`, `168`, `191`, `209`
- `ELEKTR_ENERG_SANAUD_WLTP_H`: `214`, `170`, `141`, `271`, `152`
- `ELEKTRINE_RIDA_NEDC`: `345`, `43`, `65`, `50`, `66`
- `ELEKTRINE_RIDA_WLTP_E`: `164`, `185`, `168`, `191`, `209`
- `ELEKTRINE_RIDA_WLTP_H`: `214`, `170`, `141`, `271`, `152`
- `TERSALU_LYGIS`: `EURO6 AP`, `EURO6 E`, `EURO6 `, `EURO6 EB`, `EURO6 AG`
- `TERSALU_NORM_AKTO_NR`: `715/2007*2018/1832AP`, `595/2009 2019/1939 E`, `715/2007*2023/443EB`, `715/2007/EC - 2018/1832/EU(AP)`, `715/2007*2017/1347AG`
- `RATU_BAZE`: `2995`, `3900`, `2836`, `2786`, `2669`
- `TV_PLOTIS1`: `1685`, `1535`, `1773`, `1673`, `1584`
- `TV_PLOTIS2`: `1732`, `1531`, `1788`, `1675`, `1575`
- `SPALVA`: `PILKA`, `ŽALIA JUODA`, `GELTONA`, `BALTA ŽALIA`, `ŽALIA`
- `GALIOS_MASES_SANT`: `0.01`, `0.057`, `0.078`, `0.071`, `0.358`
- `MAKS_GREITIS`: `216`, `245`, `180`, `85`, `177`
- `SEDIMU_VIETU_SK`: `5`, `6`, `2`, `7`, `3`
- `STOVIMU_VIETU_SK`: `27`, `109`, `53`, `34`, `61`
- `GAMYBOS_METAI`: `1990`, `2005`, `1991`, `1998`, `1989`
- `MODELIO_METAI`: `2023`, `2017`, `2011`, `1991`, `1999`
- `RIDA`: `212436`, `258900`, `8`, `357438`, `253344`
- `PIRM_REG_DATA`: `2016-01-18`, `2001-02-02`, `2006-01-27`, `2022-05-18`, `1992-06-25`
- `PIRM_REG_DATA_LT`: `2024-11-18`, `2009-05-20`, `2012-04-23`, `2022-05-18`, `2014-06-10`
- `GALIOJIMO_LAIK`: `2027-12-31`, `2026-03-04`, `2026-09-30`, `2026-08-16`, `2026-01-03`
- `PASKUTINES_REG_DATA`: `2024-11-18`, `2025-11-14`, `2015-07-25`, `2022-09-30`, `2018-07-10`
- `DAE_STATUSAS`: `T`, `N`
- `KILMES_SALIS`: `DEU`, `SWE`, `NLD`, `ITA`, `FRA`
- `VALD_TIPAS`: `Fizinis`, `Juridinis`
- `VALD_GIM_DAT_INT`: `1980-1984`, `1995-1999`, `1960-1964`, `1965-1969`, `1970-1974`
- `SAVIVALDYBE`: `VILNIAUS M. SAV.`, `ANYKŠČIŲ R. SAV.`, `KAUNO M. SAV.`, `KLAIPĖDOS M. SAV.`, `TELŠIŲ R. SAV.`
- `APSKRITIS`: `VIL`, `UTE`, `KAU`, `KLA`, `TEL`

## Quarterly snapshot comparison
- Rows scanned (a): 200,000
- Rows scanned (b): 200,000
- Row delta: **+0**
- Schema unchanged between snapshots.

### Cardinality drift (≥ 5 distinct values changed)
| Column | Distinct (a) | Distinct (b) |
|---|---:|---:|
| `GAMINTOJO_PAV` | 82 | 43 |
| `GAMINTOJO_PAV_BAZ` | 10 | 2 |
| `INDIVIDUAL_PATVIRTINIMO_NR` | 13 | 8 |
| `INTERPOLIACIJA` | 249 | 6 |
| `KATEGORIJA_PILNAI` | 414 | 26 |
| `KEB_KODAS` | 100 | 1 |
| `KEB_PAVADINIMAS` | 63 | 15 |
| `SPEC_KODAS` | 29 | 1 |
| `SPEC_PAVADINIMAS` | 25 | 19 |
| `KEB_KODAS_ES` | 76 | 52 |
| `MAKS_MASE_F2` | 29 | 12 |
| `SUKIU_SK` | 37 | 0 |
| `GALIA_ELEKTR` | 41 | 0 |
| `CO2_KIEKIS` | 288 | 260 |
| `CO2_KIEKIS_WLTP` | 132 | 0 |
| `EKO_NAUJOVES_KODAS` | 92 | 0 |
| `CO2_SUMAZEJIMAS_WLTP` | 76 | 0 |
| `ELEKTR_ENERG_SANAUD_WLTP_E` | 14 | 0 |
| `ELEKTR_ENERG_SANAUD_WLTP_H` | 11 | 0 |
| `ELEKTRINE_RIDA_WLTP_E` | 14 | 0 |
| `ELEKTRINE_RIDA_WLTP_H` | 11 | 0 |
| `TERSALU_LYGIS` | 19 | 0 |
| `TERSALU_NORM_AKTO_NR` | 77 | 0 |
| `RATU_BAZE` | 297 | 174 |
| `TV_PLOTIS1` | 185 | 134 |
| `TV_PLOTIS2` | 185 | 138 |
| `MAKS_GREITIS` | 135 | 70 |
| `STOVIMU_VIETU_SK` | 21 | 14 |
| `MODELIO_METAI` | 83 | 71 |

# Allodium

*A briefing on the ground.*

Allodium is an old word for land held in your own right, free of a lord. This site gives you a briefing on the ground you click: who holds it, what it is, and what the public record says about it.

## Why

You can see a satellite photo of almost anywhere and still not know who holds the ground, how cold the winter is, or whether a road is really there. Those answers live in separate public files, and the files do not publish the same things. Some name an owner. Some name a parcel and withhold the owner's name. Some publish nothing you can query.

Allodium queries the files that will answer for that exact point, and it repeats what they return. If a file does not answer, the page says so.

The project started from a different idea: scan the world for hidden cabins. That would have produced a map of other people's private places, and it was the wrong thing to build. The useful question was about the ground itself. Click a lot, a ridge, or a reserve, and read the public record.

## What you can do

- Click anywhere on the zoomable world map.
- Search an address. This only moves the map. There is no search by a person's name.
- Read the ten sections for the point you clicked.
- Compare a town lot with a forest, or see which governments name an owner and which ones leave the name out.
- Check a point before you trust a listing, a video, or a pin someone else dropped.

Allodium does not tell you that you can buy the land, build on it, or take the water.

## What a click returns

Ten sections. Each names its source. If a service does not answer, that section says so, and the rest still arrives.

- Who holds it: the owner, the owner type, or the parcel, depending on what the public file carries, and the values on the roll when the file has them.
- What kind of land it is: the United States public-land inventory, with the manager and the protection class.
- Indigenous land: whether a tribal or legislative inventory names the ground.
- Ground cover: what one 10 m satellite pixel from 2023 shows.
- Flood: the FEMA zone, from a copy made about October 2022 (United States only).
- Soil: clay, sand, silt, and pH in the top 5 cm, from a soil model.
- Winter: January temperatures from 2015 through 2024 and the frost-free season, on a weather grid of about ten kilometers.
- Water: the nearest mapped waterway and spring.
- Power: the nearest mapped power line.
- Getting there: the nearest mapped road, plus the elevation and the slope.

## Where the holder is connected

Montana, North Carolina, New York, Connecticut, Massachusetts, Wisconsin, Vermont, Florida, Ohio, Arkansas, Texas, and Tennessee name an owner when the file has one. Wisconsin says so when a county withholds the name. Vermont says so when a parcel is not matched to the town grand list. The Tennessee state file leaves out nine counties, among them Davidson, Shelby, Knox, and Hamilton. Minnesota names an owner only in the 60 of 87 counties that publish open parcel data, and a click elsewhere in the state finds no parcel.

Ohio, Utah, and Texas compile county files, and a county file can be years old. The page shows the date or the tax year when the file gives one.

In Alaska, Anchorage names the owner. Archived extracts name the owner for Fairbanks North Star, Juneau, and Skagway.

California, Idaho, Washington, Wyoming, Maryland, Virginia, Indiana, and the Sitka archive identify a parcel and leave the name out. The New Jersey file has an owner field, but it was blank at every point tested, so the page says the name is blank. The North Slope archive gives an owner type, such as Federal, and does not name a person.

Utah gives an owner type, such as Private or State, and no name. The type is not from the county roll. UGRC fills it from the statewide land-ownership map at the center of each parcel, and that map tracks federal, state trust, and tribal land and counts city, county, and other government land outside the public-lands inventory as private. So the State Capitol parcel is marked Private. North Dakota gives a parcel and, where a county fills it, an ownership class.

British Columbia gives an owner type: Crown, private, or unclassified. The search covers a box larger than the province, including a strip of Alberta and part of the Alaska panhandle, so a click there can miss. Saskatchewan gives a parcel id and a legal land description, and does not name the owner. New Brunswick, Nova Scotia, and Prince Edward Island give a PID and do not name the owner. The New Brunswick search box also covers part of Maine and Quebec, so a click there can miss.

The statewide Alaska file now requires a token, so it is not used. Colorado publishes a statewide parcel service, but it did not answer from the connection used to build this version. Oregon's statewide tax lots are a display map that does not answer a query. The other states are absent because no free statewide service answered a point.

## What this version does not claim

- A stream is not drinking water and not a water right. No water sample is attached to the click, so no water quality is shown.
- A national forest is not a vacant lot.
- A missing road is not proof that you cannot get there.
- The weather grid is about ten kilometers, so a valley and the ridge above it can share one number.
- Owner mailing addresses are not shown.
- A value on the roll is the assessor's figure, not a sale price. Each value keeps the name the file gives it, such as just value, assessed value, or market value, and those are not the same thing.
- A 10 m pixel does not say what you may build there.
- The flood copy is from about October 2022 and leaves out much of ordinary zone X and open water. An empty result is not a promise of dry ground.
- A soil model is not a hole dug on the spot.
- An indigenous-land polygon is an inventory, not a title. An empty result does not mean the land has no indigenous interest.
- Quebec publishes a name, but that service refused the connection, so it is not used.
- An archived Alaska extract is not the live roll.
- A Saskatchewan parcel number is not a title, and neither is a PID from New Brunswick, Nova Scotia, or Prince Edward Island.
- An owner type is not an owner. The Utah type comes from a land-ownership map, not the county roll, and it counts city, county, and other government land outside the public-lands inventory as private.
- A statewide file is a set of county files. Some counties are missing, and some are years old.
- A tax roll can lag a sale. It shows who was assessed, not the result of a title search.

## Run it

Windows:

```
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8766
```

macOS and Linux:

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8766
```

Then open http://127.0.0.1:8766. Port 8765 is often already taken, which is why this project uses 8766.

## Tests

The tests cover the check that decides whether an owner of record is a government holder. They need pytest, which is not in `requirements.txt` because the site does not use it:

```
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest
```

## License

The code is released under the MIT license. See `LICENSE`. The license does not cover the records, the imagery, or the map data that a click fetches. Those stay with their sources.

## Sources

- Montana cadastral parcels: https://gisservice.mt.gov/ArcGIS/rest/services/msdi_cadastral_map_v1/MapServer/1/query
- California statewide parcels: https://bz1uwWPKUInZBK94.svcs5.arcgis.com/bz1uwWPKUInZBK94/arcgis/rest/services/CA_Statewide_Parcels_Public_view/FeatureServer/0
- Idaho public parcels: https://services1.arcgis.com/CNPdEkvnGl65jCX8/arcgis/rest/services/Public_Idaho_Parcels_/FeatureServer/7
- Washington parcels: https://services.arcgis.com/jsIt88o09Q0r1j8h/arcgis/rest/services/Current_Parcels/FeatureServer/0
- Wyoming parcels: https://services3.arcgis.com/r0iJ85SKZ4zAzz3P/arcgis/rest/services/Wyoming_Parcels_for_2026/FeatureServer/0
- North Carolina parcels: https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/MapServer/1
- Virginia parcels: https://vginmaps.vdem.virginia.gov/arcgis/rest/services/VA_Base_Layers/VA_Parcels/FeatureServer/0
- Maryland parcel boundaries: https://mdgeodata.md.gov/imap/rest/services/PlanningCadastre/MD_ParcelBoundaries/MapServer/0
- New York tax parcels: https://services6.arcgis.com/EbVsqZ18sv1kVJ3k/arcgis/rest/services/NYS_Tax_Parcels_Public/FeatureServer/1
- Connecticut parcels and CAMA: https://services3.arcgis.com/3FL1kr7L4LvwA2Kb/arcgis/rest/services/Connecticut_CAMA_and_Parcel_Layer/FeatureServer/0
- Massachusetts property tax parcels: https://services1.arcgis.com/hGdibHYSPO59RG1h/arcgis/rest/services/Massachusetts_Property_Tax_Parcels/FeatureServer/0
- Wisconsin statewide parcels: https://services3.arcgis.com/n6uYoouQZW75n5WI/arcgis/rest/services/Wisconsin_Statewide_Parcels_DB/FeatureServer/0
- Anchorage property information: https://services2.arcgis.com/Ce3DhLRthdwbHlfF/ArcGIS/rest/services/PropertyInformation_Hosted/FeatureServer/0
- Alaska DNR, Fairbanks North Star borough parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/9
- Alaska DNR, Juneau parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/3
- Alaska DNR, North Slope borough parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/8
- Alaska DNR, Skagway parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/11
- Alaska DNR, Sitka parcels, archive: https://arcgis.dnr.alaska.gov/arcgis/rest/services/OpenData/Administrative_BoroughParcels/FeatureServer/10
- ParcelMap BC, public parcel polygons: https://delivery.maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_cadastre/MapServer/1
- Information Services Corporation surface parcels, via SaskGIS: https://geis.tsask.ca/arcgis/rest/services/GEIS/MapServer/3
- UGRC Utah statewide parcels, owner type and no name: https://services1.arcgis.com/99lidPhWCzftIe9K/arcgis/rest/services/UtahStatewideParcels/FeatureServer/0
- VCGI Vermont standardized parcels with the grand list, owner name: https://services1.arcgis.com/BkFxaEFNwHqX3tAw/arcgis/rest/services/FS_VCGI_OPENDATA_Cadastral_VTPARCELS_poly_standardized_parcels_SP_v1/FeatureServer/0
- NJGIN parcels with MOD-IV attributes, owner field blank where tested: https://maps.nj.gov/arcgis/rest/services/Framework/Cadastral/MapServer/0
- Florida Department of Revenue statewide cadastral, via the Florida Geographic Information Office, owner name: https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/Florida_Statewide_Cadastral/FeatureServer/0
- Ohio Department of Natural Resources statewide parcels, owner name: https://gis.ohiodnr.gov/arcgis/rest/services/OIT_Services/odnr_landbase/MapServer/4
- NDGISHub North Dakota statewide parcels, no name, sometimes an ownership class: https://services1.arcgis.com/GOcSXpzwBHyk2nog/arcgis/rest/services/NDGISHUB_Parcels/FeatureServer/0
- MnGeo Minnesota parcels from opt-in open data counties, owner name where a county publishes it: https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_mngeo/plan_parcels_open/FeatureServer/0
- IndianaMap parcel boundaries, no name: https://gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0
- Tennessee property boundaries, public use, owner name in 86 of 95 counties: https://services1.arcgis.com/YuVBSS7Y1of2Qud1/arcgis/rest/services/Tennessee_Property_Boundaries_Public_Use/FeatureServer/0
- Arkansas GIS Office parcel polygons, owner name: https://gis.arkansas.gov/arcgis/rest/services/FEATURESERVICES/Planning_Cadastre/FeatureServer/6
- TxGIO StratMap land parcels, owner name, read with identify because the layer does not allow a query: https://feature.geographic.texas.gov/arcgis/rest/services/Parcels/stratmap_land_parcels_48_most_recent/MapServer/0
- GeoNB, Service New Brunswick parcels, PID and no name: https://geonb.snb.ca/arcgis/rest/services/GeoNB_SNB_Parcels/MapServer/0
- Service Nova Scotia, Nova Scotia Property Records Database map, PID and no name: https://nsgiwa2.novascotia.ca/arcgis/rest/services/PLAN/PLAN_NSPRD_WM84/MapServer/0
- Government of Prince Edward Island property parcels, PID and no name: https://gis.princeedwardisland.ca/server/rest/services/property_parcels/FeatureServer/0
- Esri, Impact Observatory, and Microsoft Sentinel-2 10 m land cover: https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/identify
- Esri copy of FEMA flood zones, reduced set: https://services.arcgis.com/P3ePLMYs2RVChkJx/ArcGIS/rest/services/USA_Flood_Hazard_Reduced_Set_gdb/FeatureServer/0/query
- ISRIC SoilGrids 2.0: https://rest.isric.org/soilgrids/v2.0/properties/query
- Bureau of Indian Affairs land areas, hosted copy: https://services3.arcgis.com/OYP7N6mAJJCyH6hd/ArcGIS/rest/services/BIA_AIAN_LAR_Layers/FeatureServer/0/query
- Natural Resources Canada, Aboriginal Lands of Canada legislative boundaries: https://proxyinternet.nrcan.gc.ca/arcgis/rest/services/CLSS-SATC/CLSS_Administrative_Boundaries/MapServer/0/query
- Esri geometry service, used to reproject a point when a parcel service asks for it: https://utility.arcgisonline.com/arcgis/rest/services/Geometry/GeometryServer/project
- USGS PAD-US 4.1 fee layer: https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query
- Open-Meteo archive (ERA5): https://archive-api.open-meteo.com/v1/archive
- Overpass, OpenStreetMap: https://overpass.kumi.systems/api/interpreter, https://overpass.openstreetmap.fr/api/interpreter, and https://overpass-api.de/api/interpreter
- USGS 3DEP point elevation: https://epqs.nationalmap.gov/v1/json
- Open-Meteo elevation (Copernicus 90 m): https://api.open-meteo.com/v1/elevation
- Natural Earth borders: https://d2ad6b4ur7yvpq.cloudfront.net/naturalearth-3.3.0/
- Nominatim address search: https://nominatim.openstreetmap.org/search
- Imagery: Esri World Imagery, https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}
